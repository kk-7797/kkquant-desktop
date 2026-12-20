<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="通知公告" />
    <!-- 搜索栏 -->
    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
        <el-form-item label="公告标题">
          <el-input v-model="queryParams.noticeTitle" placeholder="请输入" clearable style="width:160px" :aria-label="'公告标题'" @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item label="公告类型">
          <el-select v-model="queryParams.noticeType" placeholder="全部" clearable style="width:120px" :aria-label="'公告类型'">
            <el-option v-for="d in noticeTypeDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" :aria-label="'状态'">
            <el-option v-for="d in noticeStatusDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
          </el-select>
        </el-form-item>
      </SearchArea>
    <!-- 操作栏 -->
    <!-- 表格（含操作栏 + 骨架屏） -->
    <el-alert v-if="dictError" type="warning" :closable="false" show-icon :title="`公告字典读取失败（类型/状态/推送方式显示原始编码）：${dictError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadDicts">重试</el-button>
    </el-alert>
    <StateBlock v-if="loadError" type="error" :title="`公告列表加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:notice:add']" type="primary" :icon="Plus" @click="handleAdd">新增公告</el-button>
      </template>
        <el-table-column label="公告标题" prop="noticeTitle" min-width="200" show-overflow-tooltip />
        <el-table-column label="类型" width="80" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ getDictLabel(noticeTypeDict, row.noticeType) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="推送方式" width="100" align="center">
          <template #default="{ row }">
            {{ getPushWayText(row.pushWay) }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)" size="small">
              {{ getDictLabel(noticeStatusDict, row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="置顶" width="70" align="center">
          <template #default="{ row }">
            <el-switch :model-value="row.isTop === '1'" aria-label="切换置顶" @change="handleToggleTop(row)" />
          </template>
        </el-table-column>
        <el-table-column label="发布时间" prop="publishTime" width="170" />
        <el-table-column label="创建时间" prop="createTime" width="170" />
        <el-table-column label="操作" width="240" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="['system:notice:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
            <el-button v-if="row.status === '0'" v-permission="['system:notice:publish']" link type="success" @click="handlePublish(row)">发布</el-button>
            <el-button v-if="row.status === '1'" v-permission="['system:notice:revoke']" link type="warning" @click="handleRevoke(row)">撤回</el-button>
            <el-button link type="primary" @click="handleDetail(row)">详情</el-button>
            <el-button v-permission="['system:notice:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
              </DataTable>
    <pagination-bar
        v-model:current-page="queryParams.pageNum"
        v-model:page-size="queryParams.pageSize"
        :total="total"
        @change="loadData"
      />
    </template>
    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="formVisible" :title="formTitle" width="700px" append-to-body>
      <el-alert v-if="optionsError" type="warning" :closable="false" show-icon :title="`角色/部门选项读取失败：${optionsError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="loadOptions">重试</el-button>
      </el-alert>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="公告标题" prop="noticeTitle">
          <el-input v-model="form.noticeTitle" placeholder="请输入公告标题" maxlength="100" show-word-limit :aria-label="'公告标题'" />
        </el-form-item>
        <el-form-item label="公告类型" prop="noticeType">
          <el-radio-group v-model="form.noticeType">
            <el-radio v-for="d in noticeTypeDict" :key="d.dictValue" :value="d.dictValue">{{ d.dictLabel }}</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="推送方式" prop="pushWay">
          <el-radio-group v-model="form.pushWay" @change="onPushWayChange">
            <el-radio v-for="d in pushWayDict" :key="d.dictValue" :value="d.dictValue">{{ d.dictLabel }}</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.pushWay === 'R'" label="目标角色" prop="targetRoleIds">
          <el-select v-model="form.targetRoleIds" multiple filterable placeholder="请选择角色" style="width:100%" :aria-label="'目标角色'">
            <el-option v-for="r in roleOptions" :key="r.roleId" :label="r.roleName" :value="r.roleId" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="form.pushWay === 'D'" label="目标部门" prop="targetDeptIds">
          <el-select v-model="form.targetDeptIds" multiple filterable placeholder="请选择部门" style="width:100%" :aria-label="'目标部门'">
            <el-option v-for="d in deptOptions" :key="d.deptId" :label="d.deptName" :value="d.deptId" />
          </el-select>
        </el-form-item>
        <el-form-item label="发布方式">
          <el-radio-group v-model="form.publishWay">
            <el-radio value="0">立即发布</el-radio>
            <el-radio value="1">定时发布</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.publishWay === '1'" label="发布时间" prop="publishTime">
          <el-date-picker v-model="form.publishTime" type="datetime" placeholder="选择发布时间" value-format="YYYY-MM-DD HH:mm:ss" style="width:100%" :aria-label="'发布时间'" />
        </el-form-item>
        <el-form-item label="失效时间">
          <el-date-picker v-model="form.expireTime" type="datetime" placeholder="选择失效时间(可选)" value-format="YYYY-MM-DD HH:mm:ss" style="width:100%" :aria-label="'失效时间'" />
        </el-form-item>
        <el-form-item label="置顶">
          <el-switch v-model="form.isTop" active-value="1" inactive-value="0" aria-label="置顶" />
        </el-form-item>
        <el-form-item label="公告内容" prop="noticeContent">
          <el-input v-model="form.noticeContent" type="textarea" :rows="8" placeholder="请输入公告内容" :aria-label="'公告内容'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
    <!-- 详情对话框 -->
    <el-dialog v-model="detailVisible" title="公告详情" width="700px" append-to-body>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="标题">{{ detailData.noticeTitle }}</el-descriptions-item>
        <el-descriptions-item label="类型">{{ getDictLabel(noticeTypeDict, detailData.noticeType) }}</el-descriptions-item>
        <el-descriptions-item label="推送方式">{{ getPushWayText(detailData.pushWay) }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ getDictLabel(noticeStatusDict, detailData.status) }}</el-descriptions-item>
        <el-descriptions-item label="发布时间">{{ detailData.publishTime }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ detailData.createTime }}</el-descriptions-item>
        <el-descriptions-item label="内容" :span="2">
          <div v-html="sanitizeRichText(detailData.noticeContent)" class="notice-content"></div>
        </el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>
</template>
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import { sanitizeRichText } from '@/utils/sanitize'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  getNoticeList, getNotice, addNotice, updateNotice, deleteNotice,
  publishNotice, revokeNotice, toggleNoticeTop,
  type SysNotice, type NoticeQuery
} from '@/api/modules/notice'
import { getDictDataByType } from '@/api/modules/dict'
import { getRoleList } from '@/api/modules/role'
import { getDeptList } from '@/api/modules/dept'
import StateBlock from '@/components/common/StateBlock.vue'
const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysNotice[]>([])
const total = ref(0)
const queryParams = reactive<NoticeQuery>({ pageNum: 1, pageSize: 20 })
const noticeTypeDict = ref<any[]>([])
const noticeStatusDict = ref<any[]>([])
const pushWayDict = ref<any[]>([])
const roleOptions = ref<any[]>([])
const deptOptions = ref<any[]>([])
const dictError = ref('')
const optionsError = ref('')
const formVisible = ref(false)
const formTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({
  noticeId: undefined, noticeTitle: '', noticeType: '1', noticeContent: '',
  pushWay: 'A', targetRoleIds: [], targetDeptIds: [],
  isTop: '0', publishWay: '0', publishTime: '', expireTime: '', version: 0
})
const rules: FormRules = {
  noticeTitle: [{ required: true, message: '请输入公告标题', trigger: 'blur' }],
  noticeType: [{ required: true, message: '请选择公告类型', trigger: 'change' }],
  noticeContent: [{ required: true, message: '请输入公告内容', trigger: 'blur' }],
  pushWay: [{ required: true, message: '请选择推送方式', trigger: 'change' }]
}
const detailVisible = ref(false)
const detailData = ref<any>({})
async function loadDicts() {
  dictError.value = ''
  try {
    const [typeRes, statusRes, pushRes] = await Promise.all([
      getDictDataByType('sys_notice_type'),
      getDictDataByType('sys_notice_status'),
      getDictDataByType('sys_notice_push_way')
    ])
    noticeTypeDict.value = typeRes.data?.data || []
    noticeStatusDict.value = statusRes.data?.data || []
    pushWayDict.value = pushRes.data?.data || []
  } catch (e: unknown) {
    noticeTypeDict.value = []
    noticeStatusDict.value = []
    pushWayDict.value = []
    dictError.value = errText(e, '获取字典失败')
  }
}
async function loadOptions() {
  optionsError.value = ''
  try {
    const [roleRes, deptRes] = await Promise.all([
      getRoleList({ pageNum: 1, pageSize: 999 }),
      getDeptList({})
    ])
    roleOptions.value = roleRes.data?.data?.records || []
    deptOptions.value = deptRes.data?.data || []
  } catch (e: unknown) {
    roleOptions.value = []
    deptOptions.value = []
    optionsError.value = errText(e, '获取角色/部门失败')
  }
}
function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getNoticeList(queryParams)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取公告列表失败')
    tableData.value = res.data.data?.records || []
    total.value = res.data.data?.total || 0
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取公告列表失败')
  }
  finally { loading.value = false }
}
function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() { Object.assign(queryParams, { pageNum: 1, pageSize: 20, noticeTitle: '', noticeType: '', status: '' }); loadData() }
function handleAdd() {
  formTitle.value = '新增公告'
  Object.assign(form, { noticeId: undefined, noticeTitle: '', noticeType: '1', noticeContent: '', pushWay: 'A', targetRoleIds: [], targetDeptIds: [], isTop: '0', publishWay: '0', publishTime: '', expireTime: '', version: 0 })
  formVisible.value = true
}
async function handleEdit(row: any) {
  formTitle.value = '编辑公告'
  try {
    const res = await getNotice(row.noticeId!)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取公告详情失败')
    const d = res.data.data
    Object.assign(form, { noticeId: d.noticeId, noticeTitle: d.noticeTitle, noticeType: d.noticeType, noticeContent: d.noticeContent, pushWay: d.pushWay, targetRoleIds: d.targetRoleIds || [], targetDeptIds: d.targetDeptIds || [], isTop: d.isTop, publishWay: d.publishWay || '0', publishTime: d.publishTime, expireTime: d.expireTime, version: d.version })
    formVisible.value = true
  } catch (e: unknown) {
    ElMessage.error(errText(e, '获取公告详情失败'))
  }
}
function onPushWayChange() {
  if (form.pushWay === 'A') { form.targetRoleIds = []; form.targetDeptIds = [] }
}
async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.noticeId) { await updateNotice(form) } else { await addNotice(form) }
    ElMessage.success('保存成功')
    formVisible.value = false
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}
async function handlePublish(row: any) {
  try {
    await ElMessageBox.confirm(`确认发布公告「${row.noticeTitle}」吗？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await publishNotice(row.noticeId!)
    ElMessage.success('发布成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '发布失败'))
  }
}
async function handleRevoke(row: any) {
  try {
    await ElMessageBox.confirm(`确认撤回公告「${row.noticeTitle}」吗？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await revokeNotice(row.noticeId!)
    ElMessage.success('撤回成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '撤回失败'))
  }
}
async function handleToggleTop(row: any) {
  try {
    await toggleNoticeTop(row.noticeId!)
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '操作失败') }
}
async function handleDetail(row: any) {
  try {
    const res = await getNotice(row.noticeId!)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取公告详情失败')
    detailData.value = res.data.data
    detailVisible.value = true
  } catch (e: unknown) {
    ElMessage.error(errText(e, '获取公告详情失败'))
  }
}
async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除公告「${row.noticeTitle}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteNotice(String(row.noticeId), row.status === '1')
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}
function getDictLabel(dict: any[], value: string) {
  return dict.find(d => d.dictValue === value)?.dictLabel || value
}
function getStatusType(status: string) {
  return ({ '0': 'info', '1': 'success', '2': 'warning' } as any)[status] || 'info'
}
function getPushWayText(way: string) {
  return { A: '全员', R: '按角色', D: '按部门' }[way] || way
}
onMounted(() => {
  loadDicts()
  loadOptions()
  loadData()
})
</script>
<style scoped>
.notice-content { max-height: 400px; overflow-y: auto; }
</style>