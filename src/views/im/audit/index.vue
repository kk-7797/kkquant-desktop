<template>
  <div class="im-audit-page">
    <TitleArea title="消息审核" subtitle="敏感词维护、待审消息人工处置与审核留痕" />

    <el-tabs v-model="active">
      <!-- 敏感词 -->
      <el-tab-pane label="敏感词管理" name="words">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>敏感词库</span>
              <el-button size="small" type="primary" :icon="Plus" @click="openAddWord">新增敏感词</el-button>
            </div>
          </template>
          <StateBlock v-if="wordError" type="error" :title="`敏感词加载失败：${wordError}`">
            <el-button type="primary" @click="loadWords">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="words" :loading="wordLoading" stripe @refresh="loadWords">
            <el-table-column prop="wordId" label="ID" width="80" />
            <el-table-column prop="word" label="敏感词" width="160" />
            <el-table-column prop="category" label="分类" width="130" />
            <el-table-column prop="level" label="级别" width="90">
              <template #default="{ row }">
                <el-tag :type="row.level >= 3 ? 'danger' : row.level === 2 ? 'warning' : 'info'" size="small">{{ row.level }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="replaceTo" label="替换词" width="120" />
            <el-table-column prop="status" label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">{{ row.status === 1 ? '启用' : '停用' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="createTime" label="创建时间" width="170" />
            <el-table-column label="操作" width="140" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openEditWord(row)">编辑</el-button>
                <el-popconfirm title="确认删除该敏感词？" @confirm="delWord(row)">
                  <template #reference><el-button link type="danger" size="small">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="wordQuery.pageNum" v-model:page-size="wordQuery.pageSize" :total="wordTotal" @change="loadWords" />
          </template>
        </el-card>
      </el-tab-pane>

      <!-- 待审队列 -->
      <el-tab-pane label="待审核消息" name="queue">
        <el-card shadow="never">
          <template #header><span>待人工审核队列</span></template>
          <StateBlock v-if="queueError" type="error" :title="`待审队列加载失败：${queueError}`">
            <el-button type="primary" @click="loadQueue">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="queue" :loading="queueLoading" stripe @refresh="loadQueue">
            <el-table-column prop="msgId" label="ID" width="90" />
            <el-table-column prop="conversationId" label="会话ID" width="100" />
            <el-table-column prop="senderId" label="发送者" width="100" />
            <el-table-column prop="content" label="消息内容" min-width="200" show-overflow-tooltip />
            <el-table-column prop="auditStatus" label="审核状态" width="100">
              <template #default="{ row }">
                <el-tag :type="row.auditStatus === 0 ? 'warning' : row.auditStatus === 1 ? 'success' : 'danger'" size="small">
                  {{ row.auditStatus === 0 ? '待审' : row.auditStatus === 1 ? '通过' : '驳回' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="sendTime" label="发送时间" width="170" />
            <el-table-column label="操作" width="160" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="success" size="small" @click="passMsg(row)">通过</el-button>
                <el-popconfirm title="确认驳回该消息？" @confirm="rejectMsg(row)">
                  <template #reference><el-button link type="danger" size="small">驳回</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="queueQuery.pageNum" v-model:page-size="queueQuery.pageSize" :total="queueTotal" @change="loadQueue" />
          </template>
        </el-card>
      </el-tab-pane>

      <!-- 审核日志 -->
      <el-tab-pane label="审核日志" name="log">
        <el-card shadow="never">
          <template #header><span>审核操作留痕</span></template>
          <StateBlock v-if="logError" type="error" :title="`审核日志加载失败：${logError}`">
            <el-button type="primary" @click="loadLogs">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="logs" :loading="logLoading" stripe @refresh="loadLogs">
            <el-table-column prop="id" label="ID" width="90" />
            <el-table-column prop="senderId" label="发送者" width="100" />
            <el-table-column prop="msgId" label="消息ID" width="100" />
            <el-table-column prop="action" label="处置" width="100" />
            <el-table-column prop="operatorId" label="审核人" width="100" />
            <el-table-column prop="remark" label="备注" min-width="160" show-overflow-tooltip />
            <el-table-column prop="createTime" label="时间" width="170" />
          </DataTable>
          <pagination-bar v-model:current-page="logQuery.pageNum" v-model:page-size="logQuery.pageSize" :total="logTotal" @change="loadLogs" />
          </template>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="wordDialog" :title="wordEditing ? '编辑敏感词' : '新增敏感词'" width="480px">
      <el-form :model="wordForm" label-width="90px">
        <el-form-item label="敏感词" required>
          <el-input v-model="wordForm.word" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="wordForm.category" placeholder="请选择分类" clearable>
            <el-option v-for="opt in wordCategoryOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="级别">
          <el-input-number v-model="wordForm.level" :min="1" :max="5" />
        </el-form-item>
        <el-form-item label="替换词">
          <el-input v-model="wordForm.replaceTo" placeholder="命中后替换为（可空）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="wordDialog = false">取消</el-button>
        <el-button type="primary" :loading="wordSaving" @click="saveWord">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  listSensitiveWords, addSensitiveWord, updateSensitiveWord, deleteSensitiveWord,
  listAuditQueue, passMessage, rejectMessage, listAuditLog
} from '@/api/modules/im'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'ImAudit' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const wordCategoryOptions = [
  { label: '政治', value: '政治' },
  { label: '辱骂', value: '辱骂' },
  { label: '广告', value: '广告' },
  { label: '暴力', value: '暴力' },
  { label: '诈骗', value: '诈骗' },
  { label: '其他', value: '其他' }
]

const active = ref('words')

const wordLoading = ref(false)
const wordError = ref('')
const words = ref<any[]>([])
const wordTotal = ref(0)
const wordQuery = reactive({ pageNum: 1, pageSize: 15 })
const wordDialog = ref(false)
const wordEditing = ref(false)
const wordSaving = ref(false)
const wordForm = reactive<any>({ wordId: undefined, word: '', category: '', level: 1, replaceTo: '' })

const queueLoading = ref(false)
const queueError = ref('')
const queue = ref<any[]>([])
const queueTotal = ref(0)
const queueQuery = reactive({ pageNum: 1, pageSize: 15 })

const logLoading = ref(false)
const logError = ref('')
const logs = ref<any[]>([])
const logTotal = ref(0)
const logQuery = reactive({ pageNum: 1, pageSize: 15 })

async function loadWords() {
  wordLoading.value = true
  wordError.value = ''
  try {
    const res = await listSensitiveWords({ pageNum: wordQuery.pageNum, pageSize: wordQuery.pageSize })
    const data = (res as any)?.data?.data
    words.value = data?.records || []
    wordTotal.value = data?.total ?? words.value.length
  } catch (e) {
    words.value = []
    wordTotal.value = 0
    wordError.value = errText(e, '敏感词加载失败')
  } finally { wordLoading.value = false }
}
async function loadQueue() {
  queueLoading.value = true
  queueError.value = ''
  try {
    const res = await listAuditQueue({ pageNum: queueQuery.pageNum, pageSize: queueQuery.pageSize })
    const data = (res as any)?.data?.data
    queue.value = data?.records || []
    queueTotal.value = data?.total ?? queue.value.length
  } catch (e) {
    queue.value = []
    queueTotal.value = 0
    queueError.value = errText(e, '待审队列加载失败')
  } finally { queueLoading.value = false }
}
async function loadLogs() {
  logLoading.value = true
  logError.value = ''
  try {
    const res = await listAuditLog({ pageNum: logQuery.pageNum, pageSize: logQuery.pageSize })
    const data = (res as any)?.data?.data
    logs.value = data?.records || []
    logTotal.value = data?.total ?? logs.value.length
  } catch (e) {
    logs.value = []
    logTotal.value = 0
    logError.value = errText(e, '审核日志加载失败')
  } finally { logLoading.value = false }
}

function openAddWord() {
  wordEditing.value = false
  Object.assign(wordForm, { wordId: undefined, word: '', category: '', level: 1, replaceTo: '' })
  wordDialog.value = true
}
function openEditWord(row: any) {
  wordEditing.value = true
  Object.assign(wordForm, { ...row })
  wordDialog.value = true
}
async function saveWord() {
  if (!wordForm.word) { ElMessage.warning('请输入敏感词'); return }
  wordSaving.value = true
  try {
    if (wordEditing.value) await updateSensitiveWord(wordForm)
    else await addSensitiveWord(wordForm)
    ElMessage.success('已保存')
    wordDialog.value = false
    await loadWords()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { wordSaving.value = false }
}
async function delWord(row: any) {
  try {
    await deleteSensitiveWord(row.wordId)
    ElMessage.success('已删除')
    await loadWords()
  } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}
async function passMsg(row: any) {
  try {
    await passMessage(row.msgId)
    ElMessage.success('已通过')
    await loadQueue()
  } catch (e) { ElMessage.error(errText(e, '通过失败')) }
}
async function rejectMsg(row: any) {
  try {
    await rejectMessage(row.msgId)
    ElMessage.success('已驳回')
    await loadQueue()
  } catch (e) { ElMessage.error(errText(e, '驳回失败')) }
}
onMounted(() => { loadWords(); loadQueue(); loadLogs() })
</script>

<style scoped>
.im-audit-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
</style>
