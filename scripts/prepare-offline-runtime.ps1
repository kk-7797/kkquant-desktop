<#
.purpose
  填充 kk-desktop 生产打包所需的「随包 Python + 离线 wheel 缓存」。

  仓库里 src-tauri/resources/python/<ver>/ 与 src-tauri/resources/wheels/ 均为
  「开发态空占位」（只放 README），二进制不入库；发布/CI 阶段必须先跑本脚本，
  否则安装包内置的运行时目录是空的，用户首启会命中
  「随包 wheels 缺失或为空」并在离线机器上直接失败。

.usage
  pwsh -File scripts/prepare-offline-runtime.ps1
  pwsh -File scripts/prepare-offline-runtime.ps1 -PythonVersion 3.11.9 -Extra backtest,parquet,ai,risk -Force

.what
  1) 取得完整的 CPython（含 venv / pip）：默认从 NuGet 官方包 python.<ver>.nupkg 解压，
     也可用 -PythonSource 指定本机已有的同版本目录（含 python.exe）。
  2) 用该解释器为本机平台构建 quant-desk[extra] 及其全部依赖的 wheel，写入
     src-tauri/resources/wheels/。
  3) 用 -ExtraPackages 指定的额外包（逗号分隔，如 akshare,backtrader）构建 wheel 写入
     src-tauri/resources/wheels-extra/，供客户端「额外依赖 → 随包离线」安装（不联网）。
  4) 收集 VC++ 运行库（MSVCP140.dll 等）到 src-tauri/resources/vc-runtime/。
  5) 自检：python.exe 可 import venv/ensurepip；wheels 目录 .whl 数量 > 0。

.note
  离线安装由 Rust 侧 runtime.rs 执行：
    <bundled python> -m venv %APPDATA%/KK/runtime/venv
    venv\Scripts\python.exe -m pip install --no-index --find-links resources/wheels "quant-desk[backtest,parquet,ai,risk]"
  -Extra 必须与 runtime.rs 里的安装命令一致：用户装完客户端后所有功能（回测、
  Parquet 数据集、AI 训练、风险预警）都不再联网。漏掉哪个 extra，干净机器上
  首次启动的离线安装就会失败并退回联网安装。
  因此这里产出的 wheel 必须是「目标平台 + 目标解释器版本」的原生 wheel。
#>
[CmdletBinding()]
param(
  [string]$PythonVersion = '3.11.9',
  [string]$PythonSource = '',
  [string]$ProjectDir = '',
  [string]$Extra = 'backtest,parquet,ai,risk',
  [string]$ExtraPackages = '',
  [switch]$Force
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$here = Split-Path -Parent $PSScriptRoot
if (-not $ProjectDir) {
  # S3 / B3：客户端产物只含 public 源码，先由 stage_client_src.py 暂存到资源目录
  $ProjectDir = Join-Path $here 'src-tauri\resources\client\quant-desk'
}
if (-not (Test-Path -LiteralPath (Join-Path $ProjectDir 'pyproject.toml'))) {
  # 首次打包时暂存目录还不存在：这里自动跑一次（脚本只用标准库）
  $stageScript = Join-Path $here 'quant-desk\scripts\stage_client_src.py'
  $stagePython = Join-Path $here 'quant-desk\.venv\Scripts\python.exe'
  if (-not (Test-Path -LiteralPath $stagePython)) { $stagePython = 'python' }
  & $stagePython $stageScript
  if ($LASTEXITCODE -ne 0) {
    throw "客户端源码暂存失败：请手动运行 python quant-desk/scripts/stage_client_src.py"
  }
}
if (-not (Test-Path -LiteralPath (Join-Path $ProjectDir 'pyproject.toml'))) {
  throw "客户端源码暂存目录不存在：$ProjectDir（先运行 python quant-desk/scripts/stage_client_src.py）"
}
foreach ($private in @('strategy', 'risk', 'backtest', 'advice', 'runner', 'training',
                       'memory', 'ai', 'agent', 'monitor', 'trust', 'kkcore')) {
  if (Test-Path -LiteralPath (Join-Path $ProjectDir "src\quant_desk\$private")) {
    throw "源码目录仍含私有模块 $private：客户端 wheel 只能从暂存目录构建（$ProjectDir）"
  }
}
$resources = Join-Path $here 'src-tauri\resources'
$pyDir = Join-Path $resources "python\$PythonVersion"
$wheelDir = Join-Path $resources 'wheels'
$extraWheelDir = Join-Path $resources 'wheels-extra'
$pyExe = Join-Path $pyDir 'python.exe'

Write-Host "[1/4] 目标目录" -ForegroundColor Cyan
Write-Host "      python: $pyDir"
Write-Host "      wheels: $wheelDir"
Write-Host "      源工程: $ProjectDir"

# ---------- 1. 取得完整解释器 ----------
$needFetch = $true
if (Test-Path -LiteralPath $pyExe) {
  if ($PythonSource) { Write-Host "      已存在随包解释器，但指定了 -PythonSource，重新填充" }
  elseif (-not $Force) { $needFetch = $false; Write-Host "      已存在 python.exe，跳过下载（-Force 可强制覆盖）" -ForegroundColor Green }
}

if ($needFetch) {
  if ($PythonSource) {
    if (-not (Test-Path -LiteralPath (Join-Path $PythonSource 'python.exe'))) {
      throw "-PythonSource 下没有 python.exe：$PythonSource"
    }
    $srcRoot = $PythonSource
    Write-Host "      使用本机解释器目录：$srcRoot"
  }
  else {
    $cache = Join-Path $env:TEMP "kk-py-$PythonVersion"
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    $pkg = Join-Path $cache "python.$PythonVersion.nupkg"
    if (-not (Test-Path -LiteralPath $pkg) -or $Force) {
      $url = "https://globalcdn.nuget.org/packages/python.$PythonVersion.nupkg"
      Write-Host "      下载 $url"
      & curl.exe -sSL -o $pkg $url | Out-Null
      if ($LASTEXITCODE -ne 0) { throw "下载 CPython $PythonVersion 失败：curl exit $LASTEXITCODE" }
    }
    $unzip = Join-Path $cache 'unzip'
    Remove-Item -LiteralPath $unzip -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive -LiteralPath $pkg -DestinationPath $unzip -Force
    $srcRoot = Join-Path $unzip 'tools'
    if (-not (Test-Path -LiteralPath (Join-Path $srcRoot 'python.exe'))) {
      throw "解压后未找到 python.exe（包结构异常）：$srcRoot"
    }
    Write-Host "      解压完成：$srcRoot"
  }

  New-Item -ItemType Directory -Force -Path $pyDir | Out-Null
  $rootFiles = @('python.exe', 'pythonw.exe', 'python3.dll', "python$($PythonVersion.Split('.')[1]).dll",
    'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt')
  foreach ($f in $rootFiles) {
    $p = Join-Path $srcRoot $f
    if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $pyDir -Force }
  }
  foreach ($d in @('DLLs', 'Lib', 'include', 'libs', 'Tools')) {
    $p = Join-Path $srcRoot $d
    if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $pyDir -Recurse -Force }
  }
  Write-Host "      解释器已写入 $pyDir" -ForegroundColor Green
}

# ---------- 2. 自检解释器可用性 ----------
Write-Host "[2/4] 自检随包解释器" -ForegroundColor Cyan
$ver = & $pyExe -c "import sys, venv, ensurepip; print(sys.version.split()[0])"
if ($LASTEXITCODE -ne 0) { throw "随包解释器不可用（无法 import venv/ensurepip）：$pyExe" }
Write-Host "      python.exe 可用，版本 $ver" -ForegroundColor Green
if ($ver -ne $PythonVersion) { Write-Warning "版本与目录名不一致：目录 $PythonVersion，实际 $ver" }

# ---------- 3. 构建离线 wheel ----------
Write-Host "[3/4] 构建 quant-desk wheel 及依赖" -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $wheelDir | Out-Null
$spec = $ProjectDir
if ($Extra) { $spec = "$ProjectDir[$Extra]" }
& $pyExe -m pip wheel $spec -w $wheelDir --no-cache-dir --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "pip wheel 失败，exit $LASTEXITCODE" }

# ---------- 3b. 额外依赖 wheel（可选）----------
if ($ExtraPackages) {
  Write-Host "[3b] 构建额外依赖 wheel → wheels-extra" -ForegroundColor Cyan
  New-Item -ItemType Directory -Force -Path $extraWheelDir | Out-Null
  $pkgList = $ExtraPackages -split '[,，]' | ForEach-Object { $_.Trim() } | Where-Object { $_ }
  if (-not $pkgList) { throw "-ExtraPackages 解析后为空，请检查参数" }
  Write-Host "      额外包：$($pkgList -join ', ')"
  & $pyExe -m pip wheel @pkgList -w $extraWheelDir --no-cache-dir --disable-pip-version-check
  if ($LASTEXITCODE -ne 0) { throw "额外依赖 pip wheel 失败，exit $LASTEXITCODE" }
  $extraWhls = @(Get-ChildItem -LiteralPath $extraWheelDir -Filter *.whl -File)
  Write-Host "      wheels-extra 数量：$($extraWhls.Count)" -ForegroundColor Green
}
else {
  Write-Host "[3b] 未指定 -ExtraPackages，跳过 wheels-extra" -ForegroundColor DarkGray
}

# ---------- 3c. VC++ 运行库（torch / lightgbm / onnxruntime 的原生模块需要）----------
# MSVCP140.dll 等文件 Windows 本身不带，随包 Python 和 wheel 里也没有；干净机器上
# import torch 会报 "DLL load failed"。客户端启动引擎时把 vc-runtime/ 放到 PATH 最前面
# （runtime.rs 的 prepend_vc_runtime）。必须用不低于构建各 wheel 时所用的版本。
Write-Host "[3c] 收集 VC++ 运行库 → vc-runtime" -ForegroundColor Cyan
$vcDir = Join-Path $resources 'vc-runtime'
New-Item -ItemType Directory -Force -Path $vcDir | Out-Null
$vcFiles = @(
  'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll', 'msvcp140_atomic_wait.dll',
  'msvcp140_codecvt_ids.dll', 'concrt140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'vcomp140.dll'
)
$sys32 = Join-Path $env:SystemRoot 'System32'
foreach ($f in $vcFiles) {
  $p = Join-Path $sys32 $f
  if (-not (Test-Path -LiteralPath $p)) {
    if ($f -in 'msvcp140.dll', 'vcruntime140.dll') { throw "本机缺少 $f（请先安装 Microsoft Visual C++ Redistributable）" }
    Write-Warning "      本机没有 $f，跳过"
    continue
  }
  Copy-Item -LiteralPath $p -Destination $vcDir -Force
}
Write-Host ("      msvcp140.dll 版本：{0}" -f (Get-Item (Join-Path $vcDir 'msvcp140.dll')).VersionInfo.FileVersion) -ForegroundColor Green

# ---------- 4. 结果核对 ----------
Write-Host "[4/4] 结果核对" -ForegroundColor Cyan
$whls = @(Get-ChildItem -LiteralPath $wheelDir -Filter *.whl -File)
Write-Host "      wheels 数量：$($whls.Count)"
Write-Host "      wheels 体积：$([math]::Round((($whls | Measure-Object Length -Sum).Sum)/1MB,1)) MB"
Write-Host "      vc-runtime 文件数：$(@(Get-ChildItem -LiteralPath (Join-Path $resources 'vc-runtime') -Filter *.dll -File -ErrorAction SilentlyContinue).Count)（torch/lightgbm/onnxruntime 运行所需）"
if ($whls.Count -eq 0) { throw "wheels 目录仍为空，离线安装会失败" }
$names = $whls | Where-Object { $_.Name -match 'quant_desk|fastapi|uvicorn|onnxruntime|numpy|pandas|backtrader' } | ForEach-Object { $_.Name }
$names | ForEach-Object { Write-Host "      - $_" }
Write-Host ""
Write-Host "完成。下一步：" -ForegroundColor Green
Write-Host "  1) 重新构建客户端（tauri-build 会把 resources/ 复制到 target/debug 或 bundle 目录）"
Write-Host "  2) 生产安装包用 'cargo tauri build'，dev 联调用 'cargo build --features custom-protocol'"
Write-Host "  3) 首次启动日志应出现：随包 python (<版本>) 与 [runtime] wheels=N 个 whl"
if ($ExtraPackages) {
  Write-Host "  4) 用户在「环境设置 → 额外依赖 → 随包离线」即可离线安装：$ExtraPackages"
}
