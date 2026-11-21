<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText } from '../api'

const activeTab = ref('preference')
const items = ref<any[]>([])
const loading = ref(false)

const tabConfig = [
  { key: 'preference', label: '我记得你什么', desc: '偏好卡片：风险偏好、常用标的、单笔上限、认可的止损规则' },
  { key: 'lesson', label: '我学到什么', desc: '从复盘中自动沉淀的结论（如「震荡市建议胜率低」）' },
  { key: 'incident', label: '事故教训', desc: '历史错误模式与已采取的防范（只读，不可删除）' },
]

async function load() {
  loading.value = true
  try {
    const r = await api.memoryList({ category: activeTab.value })
    items.value = r.items
  } catch (e) {
    ElMessage.error(errText(e))
  } finally {
    loading.value = false
  }
}
load()

function onTab(tab: string) {
  activeTab.value = tab
  load()
}

async function del(id: string) {
  try {
    await ElMessageBox.confirm('确认删除这条记忆？', '删除记忆', { type: 'warning' })
  } catch { return }
  try {
    await api.memoryDelete(id)
    ElMessage.success('已删除')
    load()
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function expire(id: string) {
  try {
    await api.memoryUpdate(id, { expired: true })
    ElMessage.success('已标记过期')
    load()
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function edit(id: string, oldValue: string) {
  try {
    const { value } = await ElMessageBox.prompt('编辑记忆值', '编辑', {
      inputValue: oldValue, confirmButtonText: '保存', cancelButtonText: '取消',
    })
    await api.memoryUpdate(id, { value })
    ElMessage.success('已更新')
    load()
  } catch { /* cancel */ }
}
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">记忆可视化</h3>
        <el-button size="small" @click="load" :loading="loading">刷新</el-button>
      </div>
      <el-tabs :model-value="activeTab" @tab-change="onTab">
        <el-tab-pane v-for="t in tabConfig" :key="t.key" :label="t.label" :name="t.key" />
      </el-tabs>
      <div class="qd-muted">{{ tabConfig.find(t => t.key === activeTab)?.desc }}</div>
    </div>

    <div class="qd-card">
      <div v-if="!items.length" class="qd-muted">暂无记忆</div>
      <div v-for="m in items" :key="m.id" class="mem-card">
        <div class="mem-header">
          <span class="mem-key">{{ m.key }}</span>
          <span v-if="m.expired" class="qd-badge" style="background:#fef3c7;color:#92400e">已过期</span>
        </div>
        <div class="mem-value">{{ m.value }}</div>
        <div class="mem-source qd-muted qd-mono">
          来源：{{ m.source_type }} / {{ m.source }} · {{ m.updated_at }}
        </div>
        <div class="mem-actions" v-if="activeTab !== 'incident'">
          <el-button size="small" @click="edit(m.id, m.value)">编辑</el-button>
          <el-button size="small" @click="expire(m.id)" v-if="!m.expired">标记过期</el-button>
          <el-button size="small" type="danger" @click="del(m.id)">删除</el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mem-card {
  border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 14px;
  margin-bottom: 10px;
}
.mem-header { display: flex; align-items: center; gap: 8px; }
.mem-key { font-weight: 600; font-size: 14px; }
.mem-value { margin: 6px 0; font-size: 13px; color: #1f2937; }
.mem-source { font-size: 11px; }
.mem-actions { margin-top: 8px; display: flex; gap: 8px; }
.qd-badge { padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; }
</style>