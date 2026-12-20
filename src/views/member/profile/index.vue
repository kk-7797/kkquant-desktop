<template>
  <div class="member-page">
    <TitleArea title="会员管理" subtitle="小程序会员（跨租户共享）资料、状态与积分管理" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head"><span>会员列表</span></div>
      </template>

      <div class="filters">
        <el-input v-model="query.nickname" placeholder="昵称" clearable style="width:160px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:130px">
          <el-option label="正常" value="active" />
          <el-option label="冻结" value="frozen" />
          <el-option label="过期" value="expired" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <el-alert v-if="levelsError" type="warning" :closable="false" show-icon :title="`会员等级读取失败（列表等级显示原始ID）：${levelsError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="loadLevels">重试</el-button>
      </el-alert>
      <StateBlock v-if="loadError" type="error" :title="`会员列表加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column label="昵称" min-width="150">
          <template #default="{ row }">
            <div class="nick">
              <el-avatar :size="26" :src="row.avatar">{{ (row.nickname || '?').slice(0, 1) }}</el-avatar>
              <span>{{ row.nickname }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="等级" width="110">
          <template #default="{ row }">{{ levelName(row.levelId) }}</template>
        </el-table-column>
        <el-table-column prop="points" label="积分" width="90" />
        <el-table-column prop="totalSpend" label="消费额" width="110" />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" width="100" />
        <el-table-column prop="expireTime" label="到期时间" width="160" />
        <el-table-column prop="createTime" label="注册时间" width="160" />
        <el-table-column label="操作" width="260" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link :type="row.status === 'frozen' ? 'success' : 'warning'" size="small" @click="toggleFreeze(row)">
              {{ row.status === 'frozen' ? '解冻' : '冻结' }}
            </el-button>
            <el-button link type="success" size="small" @click="adjustPoints(row)">积分</el-button>
            <el-popconfirm title="确认删除该会员？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
        <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" title="编辑会员" width="520px">
      <el-alert v-if="levelsError" type="warning" :closable="false" show-icon :title="`会员等级读取失败：${levelsError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="loadLevels">重试</el-button>
      </el-alert>
      <el-form :model="form" label-width="90px">
        <el-form-item label="昵称"><el-input v-model="form.nickname" /></el-form-item>
        <el-form-item label="会员等级">
          <el-select v-model="form.levelId" style="width:100%" placeholder="未设置">
            <el-option v-for="l in levels" :key="l.levelId" :label="l.levelName" :value="l.levelId" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width:100%">
            <el-option label="正常" value="active" />
            <el-option label="冻结" value="frozen" />
            <el-option label="过期" value="expired" />
          </el-select>
        </el-form-item>
        <el-form-item label="积分"><el-input-number v-model="form.points" :min="0" /></el-form-item>
        <el-form-item label="来源">
          <el-select v-model="form.source" placeholder="请选择来源" clearable>
            <el-option v-for="opt in memberSourceOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="生日"><el-input v-model="form.birthday" placeholder="yyyy-MM-dd" /></el-form-item>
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
import { Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import {
  getMemberPage, updateMember, changeMemberStatus, adjustMemberPoints, deleteMember, getMemberLevels
} from '@/api/modules/member'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'MemberProfile' })

const memberSourceOptions = [
  { label: '网页', value: 'web' },
  { label: 'APP', value: 'app' },
  { label: '后台导入', value: 'admin' },
  { label: '批量导入', value: 'import' },
  { label: '小程序', value: 'mini' }
]

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, nickname: '', status: '' })
const levels = ref<any[]>([])
const levelsError = ref('')

const dialogVisible = ref(false)
const saving = ref(false)
const form = reactive<any>({ id: undefined, nickname: '', levelId: undefined, status: 'active', points: 0, source: '', birthday: '' })

function statusType(s: string) { return s === 'active' ? 'success' : s === 'frozen' ? 'danger' : 'info' }
function statusText(s: string) { return s === 'active' ? '正常' : s === 'frozen' ? '冻结' : s === 'expired' ? '过期' : s }
function levelName(id: number) { const l = levels.value.find(x => x.levelId === id); return l ? l.levelName : id || '-' }

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getMemberPage({ pageNum: query.pageNum, pageSize: query.pageSize, nickname: query.nickname || undefined, status: query.status || undefined })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '会员列表加载失败')
  } finally { loading.value = false }
}
function reset() { query.nickname = ''; query.status = ''; load() }
async function loadLevels() {
  levelsError.value = ''
  try {
    const res = await getMemberLevels()
    levels.value = (res as any)?.data?.data || []
  } catch (e: any) {
    levels.value = []
    levelsError.value = errText(e, '读取失败')
  }
}
function openEdit(row: any) { Object.assign(form, { ...row, points: row.points || 0 }); dialogVisible.value = true }
async function save() {
  if (!form.nickname) { ElMessage.warning('请输入昵称'); return }
  saving.value = true
  try { await updateMember(form); ElMessage.success('已保存'); dialogVisible.value = false; await load() } catch (e) { ElMessage.error(errText(e, '保存失败')) } finally { saving.value = false }
}
async function toggleFreeze(row: any) {
  const next = row.status === 'frozen' ? 'active' : 'frozen'
  try { await changeMemberStatus(row.id, next); ElMessage.success('已更新'); await load() } catch (e) { ElMessage.error(errText(e, '状态更新失败')) }
}
async function adjustPoints(row: any) {
  let value: string
  try {
    const r = await ElMessageBox.prompt('请输入积分调整值（正加负减）', '调整积分', { inputPattern: /^-?\d+$/, inputErrorMessage: '请输入整数' })
    value = r.value
  } catch {
    return
  }
  try { await adjustMemberPoints(row.id, Number(value)); ElMessage.success('积分已调整'); await load() } catch (e) { ElMessage.error(errText(e, '积分调整失败')) }
}
async function remove(row: any) { try { await deleteMember(row.id); ElMessage.success('已删除'); await load() } catch (e) { ElMessage.error(errText(e, '删除失败')) } }

onMounted(() => { loadLevels(); load() })
</script>

<style scoped>
.member-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.nick { display: flex; align-items: center; gap: 8px; }
</style>
