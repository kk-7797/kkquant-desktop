/**
 * 本机运行环境引导设置 + 受控 pip 的契约测试。
 *
 * 守的是三条口径：
 *  1. Rust 侧命令已注册、且只收包名/来源，不收命令行；
 *  2. pip 包名校验拒绝 shell 元字符与 -i 选项（供应链入口）；
 *  3. 前端两个入口（单机首页 / 设置页）都挂了引导对话框。
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const ROOT = process.cwd()
const read = (rel: string) => readFileSync(join(ROOT, rel), 'utf8')

const runtimeRs = () => read('src-tauri/src/runtime.rs')
const libRs = () => read('src-tauri/src/lib.rs')

describe('Rust 命令已注册', () => {
  it('环境选择与依赖管理命令全部在 generate_handler 里', () => {
    const lib = libRs()
    for (const cmd of [
      'get_python_choice',
      'probe_python_interpreter',
      'set_python_choice',
      'install_local_runtime',
      'list_installed_packages',
      'list_bundled_wheels',
      'pip_install_packages',
      'pip_uninstall_package'
    ]) {
      expect(lib, `缺少命令注册：${cmd}`).toContain(`runtime::${cmd}`)
    }
  })
})

describe('受控 pip：供应链入口禁命令行', () => {
  it('pip_install_packages 只收 names + source，不收 command/cmd 参数', () => {
    const rs = runtimeRs()
    const fn = rs.slice(rs.indexOf('pub fn pip_install_packages'), rs.indexOf('pub fn pip_uninstall_package'))
    expect(fn).toContain('names: Vec<String>')
    expect(fn).toContain('source: String')
    expect(fn).not.toMatch(/\b(command|cmd)\s*:\s*String/)
    // 走 args 数组，不经 shell
    expect(fn).toContain('cmd.args(["-m", "pip", "install"])')
  })

  it('镜像地址只从环境变量读，前端传的 source 只能选 bundled/online', () => {
    const rs = runtimeRs()
    expect(rs).toContain('KK_RUNTIME_PIP_INDEX')
    expect(rs).toContain('source != "bundled" && source != "online"')
  })

  it('离线来源同时搜 wheels/ 与 wheels-extra/（常用包已在 wheels/）', () => {
    const rs = runtimeRs()
    const fn = rs.slice(rs.indexOf('pub fn pip_install_packages'), rs.indexOf('pub fn pip_uninstall_package'))
    expect(fn).toContain('resources.join("wheels")')
    expect(fn).toContain('resources.join("wheels-extra")')
    expect(fn).toContain('cmd.arg("--no-index")')
    // 不应再有"只查 wheels-extra 一个目录"的旧逻辑
    expect(fn).toContain('let wheel_dirs = [')
  })

  it('包名校验拒绝 shell 元字符与选项', () => {
    const rs = runtimeRs()
    const guard = rs.slice(rs.indexOf('fn validate_pkg_name'), rs.indexOf('#[tauri::command]\npub fn get_local_ai_token'))
    for (const bad of ['starts_with(\'-\')', "contains('/')", "contains(';')", "contains('&')", "contains('|')", "contains('$')", "contains('`')"]) {
      expect(guard, `包名校验缺少：${bad}`).toContain(bad)
    }
  })

  it('venv 指纹：换解释器后重建，避免"选了新 Python 却没生效"', () => {
    const rs = runtimeRs()
    expect(rs).toContain('venv_base_fingerprint')
    expect(rs).toContain('基础解释器已变化')
  })

  it('custom 模式只作 venv base，不直接用用户解释器（env 钩子语义不变）', () => {
    const rs = runtimeRs()
    const resolve = rs.slice(rs.indexOf('fn resolve_python('), rs.indexOf('/// 解释器里能不能 import'))
    expect(resolve).toContain('KK_RUNTIME_PYTHON')
    expect(resolve).toContain('choice.mode == "custom"')
    // 用户选的 Python 作为建 venv 的基础解释器，不是免 venv 直接用
    expect(resolve.indexOf('KK_RUNTIME_PYTHON')).toBeLessThan(resolve.indexOf('choice.mode == "custom"'))
  })
})

describe('前端入口与 API', () => {
  it('local.ts 暴露全部环境/依赖 API（实现在 local/runtime.ts，经 re-export 暴露）', () => {
    const api = read('src/api/modules/local/runtime.ts')
    for (const fn of [
      'getPythonChoice', 'probePythonInterpreter', 'setPythonChoice',
      'installLocalRuntime', 'listInstalledPackages', 'listBundledWheels', 'pipInstallPackages', 'pipUninstallPackage'
    ]) {
      expect(api, `缺少 API：${fn}`).toContain(`export async function ${fn}`)
    }
  })

  it('单机首页与设置页都挂了 EnvironmentSetupDialog', () => {
    for (const path of ['src/views/StandaloneHome.vue', 'src/views/agent/Settings.vue']) {
      const vue = read(path)
      expect(vue, `${path} 未引入对话框`).toContain('EnvironmentSetupDialog')
    }
  })

  it('向导组件监听 runtime:setup-progress 进度事件', () => {
    const vue = read('src/components/business/EnvironmentSetupDialog.vue')
    expect(vue).toContain("listen<string>('runtime:setup-progress'")
  })

  it('前后端命令参数名匹配（Tauri 2 默认 camelCase：Rust custom_path ↔ JS customPath）', () => {
    const api = read('src/api/modules/local/runtime.ts')
    const rs = runtimeRs()
    expect(api).toContain("invoke('set_python_choice', { mode, customPath")
    expect(rs).toContain('custom_path: Option<String>')
    // Tauri 2.6.x 宏默认 argument_case=Camel，会把 custom_path 暴露为 customPath；
    // 不要"修正"成 snake_case 的 JS key，否则反而匹配不上。
  })

  it('预设离线可用性以随包扫描为准，且非随包依赖自动切在线', () => {
    const vue = read('src/components/business/EnvironmentSetupDialog.vue')
    expect(vue).toContain('listBundledWheels')
    expect(vue).toContain('presetOffline')
    expect(vue).toContain("pkgSource.value = 'online'")
    // 不应在前端硬编码"ta-lib 随包可装"这种错误清单
    const rs = runtimeRs()
    expect(rs).toContain('pub fn list_bundled_wheels')
    expect(rs).not.toContain('已含 backtrader/numpy/pandas/ta-lib')
  })
})

describe('向导交互竞态防护（bug 修复回归）', () => {
  const dialog = () => read('src/components/business/EnvironmentSetupDialog.vue')

  it('安装/检测进行中禁止 X 与 ESC 关闭，且关闭统一走拦截入口', () => {
    const vue = dialog()
    expect(vue).toContain(':show-close="!loading"')
    expect(vue).toContain(':close-on-press-escape="!loading"')
    expect(vue).toContain('@update:model-value="onVisibleChange"')
    // 拦截函数必须在 loading 时拒绝关闭
    expect(vue).toMatch(/function onVisibleChange\(next: boolean\)[\s\S]{0,120}if \(!next && loading\.value\) return/)
  })

  it('Python 探测带请求序号与路径校验，防止 stale 结果覆盖', () => {
    const vue = dialog()
    expect(vue).toContain('let probeSeq = 0')
    expect(vue).toContain('const seq = ++probeSeq')
    expect(vue).toContain('if (seq !== probeSeq) return')
    expect(vue).toContain('const probedPath = ref')
    // 放行条件必须校验 probe 结果对应当前输入路径（script 内带 .value，模板内自动解包）
    expect(vue).toContain('probedPath.value === path')
    expect(vue).toContain('probedPath === customPath.trim()')
  })

  it('检测失败（choice 为 null）不得静默进入选择步骤', () => {
    const vue = dialog()
    expect(vue).toContain('if (!choice) {')
    expect(vue).toContain('无法读取本机运行环境状态')
  })

  it('自检按钮有并发保护，进度监听在卸载时释放', () => {
    const vue = dialog()
    expect(vue).toContain('if (diagLoading.value) return')
    expect(vue).toContain(':loading="diagLoading"')
    expect(vue).toContain('if (disposed) return')
    expect(vue).toContain('if (disposed) { fn(); return }')
  })

  it('单机首页探活的两个请求失败都会置引擎为未连接', () => {
    const vue = read('src/views/StandaloneHome.vue')
    // loadLocalSources 里两次 catch 都要设 engineOk=false，避免"已连接绿标 + 红字"并存
    const fn = vue.slice(vue.indexOf('async function loadLocalSources'), vue.indexOf('async function doGenerate'))
    expect(fn.match(/engineOk\.value = false/g)?.length).toBeGreaterThanOrEqual(2)
  })
})
