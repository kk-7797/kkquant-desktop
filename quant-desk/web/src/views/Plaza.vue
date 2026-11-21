<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText } from '../api'

const items = ref<any[]>([])
const detail = ref<any>(null)
const loading = ref(false)
const filterSource = ref('')
const filterTag = ref('')

const sourceLabel: Record<string, string> = { official: '官方', community: '社区' }

async function load() {
  loading.value = true
  try {
    const params: any = {}
    if (filterSource.value) params.source = filterSource.value
    if (filterTag.value) params.tag = filterTag.value
    const r = await api.plazaList(Object.keys(params).length ? params : undefined)
    items.value = r.items
  } catch (e) { ElMessage.error(errText(e)) }
  finally { loading.value = false }
}

async function showDetail(id: string) {
  try { detail.value = await api.plazaDetail(id) }
  catch (e) { ElMessage.error(errText(e)) }
}

async function importStrategy(id: string) {
  try {
    await ElMessageBox.confirm('导入后会在"我的策略"中生成一份副本（与原作者解耦），确认导入？', '导入策略', { type: 'info' })
    const r = await api.plazaImport(id)
    ElMessage.success(`导入成功，策略 ID：${r.strategy_id}`)
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

onMounted(load)
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">策略广场</h3>
        <el-select v-model="filterSource" placeholder="来源" clearable style="width:120px" @change="load">
          <el-option label="官方" value="official" />
          <el-option label="社区" value="community" />
        </el-select>
        <el-input v-model="filterTag" placeholder="标签过滤" clearable style="width:140px" @change="load" />
        <el-button size="small" @click="load" :loading="loading">刷新</el-button>
      </div>
      <div class="qd-muted" style="margin-top:6px">
        只共享策略代码，不做收益排行。导入即复制，与原作者解耦。
      </div>
      <el-table :data="items" size="small" style="margin-top:10px" @row-click="(r: any) => showDetail(r.id)">
        <el-table-column prop="name" label="名称" width="160" />
        <el-table-column label="来源" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="row.source === 'official' ? 'success' : 'info'">
              {{ sourceLabel[row.source] || row.source }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="author" label="作者" width="100" />
        <el-table-column prop="downloads" label="下载" width="70" />
        <el-table-column label="标签" width="160">
          <template #default="{ row }">
            <el-tag v-for="t in (row.tags || [])" :key="t" size="small" style="margin-right:4px">{{ t }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click.stop="importStrategy(row.id)">导入</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div v-if="detail" class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">{{ detail.name }}</h3>
        <el-tag size="small" :type="detail.source === 'official' ? 'success' : 'info'">
          {{ sourceLabel[detail.source] || detail.source }}
        </el-tag>
        <el-button size="small" type="primary" @click="importStrategy(detail.id)">导入到我的策略</el-button>
      </div>
      <div class="qd-muted" style="margin:8px 0">{{ detail.description }}</div>
      <el-descriptions :column="2" size="small" border>
        <el-descriptions-item label="作者">{{ detail.author }}</el-descriptions-item>
        <el-descriptions-item label="下载量">{{ detail.downloads }}</el-descriptions-item>
        <el-descriptions-item label="解释" :span="2">{{ detail.explanation }}</el-descriptions-item>
      </el-descriptions>
      <div style="margin-top:12px">
        <strong>策略代码：</strong>
        <pre class="qd-mono" style="background:#f9fafb;padding:10px;border-radius:6px;margin-top:6px;max-height:400px;overflow:auto">{{ detail.code }}</pre>
      </div>
    </div>
  </div>
</template>
