<template>
  <div class="im-risk-page">
    <TitleArea title="风控策略" subtitle="管理 IM 风控规则、查看触发记录，并对违规用户封禁/解封" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>风控规则</span>
          <el-button size="small" type="primary" :icon="Plus" @click="openAdd">新增规则</el-button>
        </div>
      </template>
      <StateBlock v-if="ruleError" type="error" :title="`风控规则加载失败：${ruleError}`">
        <el-button type="primary" @click="loadRules">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="rules" :loading="loading" stripe @refresh="loadRules">
        <el-table-column prop="ruleId" label="ID" width="80" />
        <el-table-column prop="ruleName" label="规则名称" min-width="140" />
        <el-table-column prop="ruleType" label="类型" width="100">
          <template #default="{ row }">
            <el-tag size="small">{{ ruleTypeText(row.ruleType) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="targetAction" label="目标动作" width="130" />
        <el-table-column prop="condition" label="触发条件" min-width="160" show-overflow-tooltip />
        <el-table-column prop="action" label="处置动作" width="110">
          <template #default="{ row }">{{ actionText(row.action) }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">{{ row.status === 1 ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="170" />
        <el-table-column label="操作" width="200" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link :type="row.status === 1 ? 'warning' : 'success'" size="small" @click="toggle(row)">
              {{ row.status === 1 ? '停用' : '启用' }}
            </el-button>
            <el-popconfirm title="确认删除该风控规则？历史触发记录会保留" @confirm="remove(row)">
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="ruleQuery.pageNum" v-model:page-size="ruleQuery.pageSize" :total="ruleTotal" @change="loadRules" />
      </template>
    </el-card>

    <el-row :gutter="16" style="margin-top: 16px">
      <el-col :span="14">
        <el-card shadow="never">
          <template #header><span>触发记录</span></template>
          <StateBlock v-if="triggerError" type="error" :title="`触发记录加载失败：${triggerError}`">
            <el-button type="primary" @click="loadTriggers">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="triggers" :loading="triggerLoading" stripe height="320" @refresh="loadTriggers">
            <el-table-column prop="triggerId" label="ID" width="80" />
            <el-table-column prop="userId" label="用户ID" width="100" />
            <el-table-column prop="ruleId" label="规则ID" width="90" />
            <el-table-column prop="detail" label="详情" min-width="180" show-overflow-tooltip />
            <el-table-column prop="triggerTime" label="触发时间" width="170" />
          </DataTable>
          <pagination-bar v-model:current-page="triggerQuery.pageNum" v-model:page-size="triggerQuery.pageSize" :total="triggerTotal" @change="loadTriggers" />
          </template>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card shadow="never">
          <template #header><span>用户封禁 / 解封</span></template>
          <el-form label-width="80px">
            <el-form-item label="用户ID">
              <el-input v-model="banForm.userId" placeholder="输入用户ID" />
            </el-form-item>
            <el-form-item label="封禁时长">
              <el-input v-model="banForm.duration" placeholder="秒，默认0=永久" />
            </el-form-item>
            <el-form-item>
              <el-button type="danger" @click="doBan">封禁</el-button>
              <el-button @click="doUnban">解封</el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-col>
    </el-row>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑规则' : '新增规则'" width="520px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="规则名称" required>
          <el-input v-model="form.ruleName" />
        </el-form-item>
        <el-form-item label="规则类型">
          <el-select v-model="form.ruleType" style="width: 100%">
            <el-option label="频率限制" :value="1" />
            <el-option label="关键词" :value="2" />
            <el-option label="行为异常" :value="3" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标动作">
          <el-select v-model="form.targetAction" placeholder="请选择目标动作" clearable>
            <el-option v-for="opt in targetActionOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="触发条件">
          <el-input v-model="form.condition" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="处置动作">
          <el-select v-model="form.action" style="width: 100%">
            <el-option label="警告" :value="1" />
            <el-option label="禁言" :value="2" />
            <el-option label="踢出" :value="3" />
            <el-option label="封禁" :value="4" />
          </el-select>
        </el-form-item>
        <el-form-item label="持续时长">
          <el-input v-model="form.actionDuration" placeholder="秒（禁言/踢出时有效）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  listRiskRules, addRiskRule, updateRiskRule, toggleRiskRule, deleteRiskRule,
  listRiskTriggers, banUserIm, unbanUserIm
} from '@/api/modules/im'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'ImRisk' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const targetActionOptions = [
  { label: '发消息', value: 'send_message' },
  { label: '创建群', value: 'create_group' },
  { label: '加群', value: 'join_group' },
  { label: '邀请成员', value: 'invite_member' },
  { label: '发文件', value: 'send_file' }
]

const loading = ref(false)
const ruleError = ref('')
const rules = ref<any[]>([])
const ruleTotal = ref(0)
const ruleQuery = reactive({ pageNum: 1, pageSize: 15 })

const triggerLoading = ref(false)
const triggerError = ref('')
const triggers = ref<any[]>([])
const triggerTotal = ref(0)
const triggerQuery = reactive({ pageNum: 1, pageSize: 10 })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ ruleName: '', ruleType: 1, targetAction: '', condition: '', action: 1, actionDuration: undefined })

const banForm = reactive({ userId: '', duration: '' })

function ruleTypeText(t: number) {
  return { 1: '频率限制', 2: '关键词', 3: '行为异常' }[t] || '其他'
}
function actionText(a: number) {
  return { 1: '警告', 2: '禁言', 3: '踢出', 4: '封禁' }[a] || '—'
}

async function loadRules() {
  loading.value = true
  ruleError.value = ''
  try {
    const res = await listRiskRules({ pageNum: ruleQuery.pageNum, pageSize: ruleQuery.pageSize })
    const data = (res as any)?.data?.data
    rules.value = data?.records || []
    ruleTotal.value = data?.total ?? rules.value.length
  } catch (e) {
    rules.value = []
    ruleTotal.value = 0
    ruleError.value = errText(e, '风控规则加载失败')
  } finally { loading.value = false }
}
async function loadTriggers() {
  triggerLoading.value = true
  triggerError.value = ''
  try {
    const res = await listRiskTriggers({ pageNum: triggerQuery.pageNum, pageSize: triggerQuery.pageSize })
    const data = (res as any)?.data?.data
    triggers.value = data?.records || []
    triggerTotal.value = data?.total ?? triggers.value.length
  } catch (e) {
    triggers.value = []
    triggerTotal.value = 0
    triggerError.value = errText(e, '触发记录加载失败')
  } finally { triggerLoading.value = false }
}
function openAdd() {
  editing.value = false
  Object.assign(form, { ruleId: undefined, ruleName: '', ruleType: 1, targetAction: '', condition: '', action: 1, actionDuration: undefined })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function save() {
  if (!form.ruleName) { ElMessage.warning('请输入规则名称'); return }
  saving.value = true
  try {
    if (editing.value) await updateRiskRule(form)
    else await addRiskRule(form)
    ElMessage.success('已保存')
    dialogVisible.value = false
    await loadRules()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { saving.value = false }
}
async function toggle(row: any) {
  try {
    await toggleRiskRule(row.ruleId, row.status === 1 ? 0 : 1)
    ElMessage.success('已更新')
    await loadRules()
  } catch (e) { ElMessage.error(errText(e, '更新失败')) }
}
async function remove(row: any) {
  if (row.ruleId == null) return
  try {
    await deleteRiskRule(row.ruleId)
    ElMessage.success('已删除')
    await loadRules()
  } catch (e) {
    ElMessage.error('删除失败：' + (e instanceof Error && e.message ? e.message : '未知错误'))
  }
}
async function doBan() {
  if (!banForm.userId) { ElMessage.warning('请输入用户ID'); return }
  try {
    await banUserIm(Number(banForm.userId), banForm.duration ? Number(banForm.duration) : 0)
    ElMessage.success('已封禁')
  } catch (e) { ElMessage.error(errText(e, '封禁失败')) }
}
async function doUnban() {
  if (!banForm.userId) { ElMessage.warning('请输入用户ID'); return }
  try {
    await unbanUserIm(Number(banForm.userId))
    ElMessage.success('已解封')
  } catch (e) { ElMessage.error(errText(e, '解封失败')) }
}
onMounted(() => { loadRules(); loadTriggers() })
</script>

<style scoped>
.im-risk-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
</style>
