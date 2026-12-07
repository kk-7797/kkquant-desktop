<template>
  <div class="packages-page">
    <TitleArea title="pip 包管理" subtitle="当前用户 venv 内 Python 包的安装 / 卸载 / 历史（异步任务轮询）" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>已安装包</span>
          <div>
            <el-button size="small" type="primary" @click="openInstall">安装</el-button>
            <el-button size="small" @click="load">刷新</el-button>
          </div>
        </div>
      </template>

      <DataTable :data="installed" :loading="loading" stripe @refresh="load">
        <el-table-column v-for="col in pkgCols" :key="col" :prop="col" :label="col" min-width="140" show-overflow-tooltip />
        <el-table-column label="操作" width="120" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="danger" size="small" @click="uninstall(row)">卸载</el-button>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>

    <el-card shadow="never" style="margin-top: 16px">
      <template #header><span>安装 / 卸载历史</span></template>
      <DataTable :data="history" :loading="histLoading" stripe @refresh="loadHistory">
        <el-table-column v-for="col in histCols" :key="col" :prop="col" :label="col" min-width="140" show-overflow-tooltip />
      </DataTable>
    </el-card>

    <el-dialog v-model="dialogVisible" title="安装 pip 包" width="520px">
      <el-form label-width="90px">
        <el-form-item label="包名(逗号分隔)">
          <el-input v-model="pkgInput" placeholder="numpy, pandas, ta-lib" />
        </el-form-item>
      </el-form>
      <div style="margin-bottom: 12px">
        <div style="font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); margin-bottom: 6px">推荐白名单</div>
        <el-tag v-for="w in whitelist" :key="w" size="small" class="rec" @click="addPkg(w)">{{ w }}</el-tag>
        <el-divider v-if="blacklist.length" />
        <div v-if="blacklist.length" style="font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); margin: 6px 0">禁用黑名单</div>
        <el-tag v-for="b in blacklist" :key="b" size="small" type="danger" class="rec">{{ b }}</el-tag>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="install">安装</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listInstalledPackages, uninstallPackages, installPackages, packageHistory, packageWhitelist, packageBlacklist } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'QuantPackages' })

const loading = ref(false)
const installed = ref<any[]>([])
const histLoading = ref(false)
const history = ref<any[]>([])
const whitelist = ref<string[]>([])
const blacklist = ref<string[]>([])

const dialogVisible = ref(false)
const saving = ref(false)
const pkgInput = ref('')

const pkgCols = ref<string[]>([])
const histCols = ref<string[]>([])

function cols(rows: any[]) { return rows.length ? Object.keys(rows[0]) : [] }

async function load() {
  loading.value = true
  try { const r = await listInstalledPackages(); installed.value = (r as any)?.data?.data || []; pkgCols.value = cols(installed.value) } finally { loading.value = false }
}
async function loadHistory() {
  histLoading.value = true
  try { const r = await packageHistory(); history.value = (r as any)?.data?.data || []; histCols.value = cols(history.value) } finally { histLoading.value = false }
}
async function loadMeta() {
  try { const r = await packageWhitelist(); whitelist.value = (r as any)?.data?.data || [] } catch { /* ignore */ }
  try { const r = await packageBlacklist(); blacklist.value = (r as any)?.data?.data || [] } catch { /* ignore */ }
}
function openInstall() { dialogVisible.value = true }
function addPkg(p: string) { pkgInput.value = pkgInput.value ? pkgInput.value + ',' + p : p }
async function install() {
  const list = pkgInput.value.split(',').map(s => s.trim()).filter(Boolean)
  if (!list.length) { ElMessage.warning('请输入包名'); return }
  saving.value = true
  try { await installPackages(list); ElMessage.success('已创建安装任务'); dialogVisible.value = false; pkgInput.value = ''; loadHistory() } finally { saving.value = false }
}
async function uninstall(row: any) {
  const name = row.packageName || row.name
  if (!name) return
  try { await uninstallPackages([name]); ElMessage.success('已创建卸载任务'); loadHistory() } catch { /* ignore */ }
}
onMounted(() => { load(); loadHistory(); loadMeta() })
</script>

<style scoped>
.packages-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.rec { margin: 0 6px 6px 0; cursor: pointer; }
</style>
