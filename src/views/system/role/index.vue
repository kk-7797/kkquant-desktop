<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="角色管理" />

    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="角色名称">
        <el-input v-model="queryParams.roleName" placeholder="请输入" clearable style="width:140px" :aria-label="'角色名称'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="权限字符">
        <el-input v-model="queryParams.roleKey" placeholder="请输入" clearable style="width:140px" :aria-label="'权限字符'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" :aria-label="'状态'">
          <el-option label="正常" value="0" />
          <el-option label="停用" value="1" />
        </el-select>
      </el-form-item>
    </SearchArea>

    <!-- 表格（含操作栏 + 骨架屏） -->
    <StateBlock v-if="loadError" type="error" :title="`角色列表加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @selection-change="handleSelectionChange"
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:role:add']" type="primary" :icon="Plus" @click="handleAdd">新增</el-button>
        <el-button v-permission="['system:role:export']" :icon="Download" @click="handleExport">导出</el-button>
        <el-button v-permission="['system:role:delete']" type="danger" :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">批量删除</el-button>
      </template>

        <el-table-column type="selection" width="45" align="center" />
        <el-table-column label="角色ID" prop="roleId" width="90" align="center" />
        <el-table-column label="角色名称" prop="roleName" width="160" />
        <el-table-column label="权限字符" prop="roleKey" width="200" show-overflow-tooltip />
        <el-table-column label="排序" prop="roleSort" width="80" align="center" />
        <el-table-column label="数据范围" width="130" align="center">
          <template #default="{ row }">
            {{ dataScopeMap[row.dataScope] || row.dataScope }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-switch
              v-model="row.status"
              active-value="0"
              inactive-value="1"
              v-permission="['system:role:update']"
              aria-label="切换角色状态"
              @change="handleStatusChange(row)"
            />
            <span v-if="!hasPermission('system:role:update')">
              <el-tag :type="row.status === '0' ? 'success' : 'danger'" size="small">
                {{ row.status === '0' ? '正常' : '停用' }}
              </el-tag>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" prop="createTime" width="170" />
        <el-table-column label="操作" width="280" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="['system:role:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
            <el-button v-permission="['system:role:add']" link type="success" @click="handleCopy(row)">复制</el-button>
            <el-button v-permission="['system:role:update']" link type="warning" @click="handleAssignMenu(row)">分配菜单</el-button>
            <el-button v-permission="['system:role:update']" link type="danger" @click="handleDelete(row)">删除</el-button>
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
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="600px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="角色名称" prop="roleName">
          <el-input v-model="form.roleName" placeholder="请输入角色名称" :aria-label="'角色名称'" />
        </el-form-item>
        <el-form-item label="权限字符" prop="roleKey">
          <el-input v-model="form.roleKey" placeholder="请输入权限字符" :aria-label="'权限字符'" />
        </el-form-item>
        <el-form-item label="显示顺序" prop="roleSort">
          <el-input-number v-model="form.roleSort" :min="0" :max="999" />
        </el-form-item>
        <el-form-item label="数据范围" prop="dataScope">
          <el-select v-model="form.dataScope" style="width: 100%" :aria-label="'数据范围'">
            <el-option value="1" label="全部数据权限" />
            <el-option value="2" label="本部门数据权限" />
            <el-option value="3" label="本部门及以下数据权限" />
            <el-option value="4" label="仅本人数据权限" />
            <el-option value="5" label="自定义数据权限" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-radio-group v-model="form.status">
            <el-radio value="0">正常</el-radio>
            <el-radio value="1">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" placeholder="请输入备注" :aria-label="'备注'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>

    <!-- 分配菜单对话框 -->
    <el-dialog v-model="menuDialogVisible" title="分配菜单权限" width="480px" append-to-body>
      <div class="menu-assign-toolbar">
        <el-input
          v-model="menuFilterText"
          placeholder="搜索菜单..."
          clearable
          size="default"
          :prefix-icon="Search"
          class="menu-assign-search"
          :aria-label="'搜索菜单'"
        />
        <el-button-group>
          <el-button
            size="default"
            :type="menuTreeExpand ? 'primary' : 'default'"
            :icon="Plus"
            @click="handleExpandAll"
          >全部展开</el-button>
          <el-button
            size="default"
            :type="!menuTreeExpand ? 'primary' : 'default'"
            :icon="Minus"
            @click="handleCollapseAll"
          >全部收缩</el-button>
        </el-button-group>
      </div>
      <div class="menu-tree-wrap">
        <el-tree
          ref="menuTreeRef"
          :data="menuTreeData"
          :props="{ label: 'menuName', children: 'children' }"
          node-key="menuId"
          :filter-node-method="filterMenuNode"
          show-checkbox
        />
      </div>
      <template #footer>
        <el-button @click="menuDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleMenuSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, nextTick, watch } from 'vue'
import { Search, Refresh, Plus, Download, Delete, Minus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import { usePermissionStore } from '@/stores/permission'
import { getRoleList, addRole, updateRole, deleteRole, changeRoleStatus, assignRoleMenu, getRoleAuthMenu, exportRole, copyRole, type SysRole, type RoleQuery } from '@/api/modules/role'
import { getMenuTree } from '@/api/modules/menu'
import { downloadBlob } from '@/utils/download'
import StateBlock from '@/components/common/StateBlock.vue'

const permStore = usePermissionStore()
const hasPermission = (perm: string) => permStore.hasPermission(perm)

const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysRole[]>([])
const total = ref(0)
const selectedIds = ref<number[]>([])

const dataScopeMap: Record<string, string> = {
  '1': '全部', '2': '本部门', '3': '本部门及以下', '4': '仅本人', '5': '自定义'
}

const queryParams = reactive<RoleQuery>({
  pageNum: 1, pageSize: 20,
  roleName: undefined, roleKey: undefined, status: undefined
})

// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({
  roleId: undefined, roleName: '', roleKey: '',
  roleSort: 0, dataScope: '5', status: '0', remark: ''
})

const rules: FormRules = {
  roleName: [{ required: true, message: '请输入角色名称', trigger: 'blur' }],
  roleKey: [{ required: true, message: '请输入权限字符', trigger: 'blur' }],
  roleSort: [{ required: true, message: '请输入排序', trigger: 'blur' }]
}

// 分配菜单
const menuDialogVisible = ref(false)
const menuTreeRef = ref<any>()
const menuTreeData = ref<any[]>([])
const currentRoleId = ref(0)
const menuFilterText = ref('')
// 弹框内"全部展开/全部收缩"的本地状态，与主界面菜单栏（permissionStore.expandAll）相互独立
const menuTreeExpand = ref(true)

// 搜索过滤：搜索菜单名（不区分大小写）
const filterMenuNode = (value: string, data: Record<string, unknown>) => {
  if (!value) return true
  return String(data?.menuName || '').toLowerCase().includes(value.toLowerCase())
}

watch(menuFilterText, (val) => {
  menuTreeRef.value?.filter?.(val)
})

// 弹框内"全部展开/全部收缩"仅作用于弹框菜单树，不影响主界面菜单栏（二者已解耦）
// 直接改 node.expanded 不触发内部状态（canFocus 等），统一走 Node 的 expand()/collapse()
function applyTreeExpandAll(expand: boolean) {
  const tree = menuTreeRef.value
  if (!tree) return
  // Element Plus 2.x 内部 store 暴露 nodesMap
  const nodes = (tree as any).store?.nodesMap
  if (!nodes) return
  Object.values(nodes).forEach((node: any) => {
    if (!node || node.level === undefined || node.level <= 0) return
    try {
      if (expand && typeof node.expand === 'function') node.expand()
      else if (!expand && typeof node.collapse === 'function') node.collapse()
    } catch { /* ignore */ }
  })
}

function handleExpandAll() {
  menuTreeExpand.value = true
  applyTreeExpandAll(true)
}

function handleCollapseAll() {
  menuTreeExpand.value = false
  applyTreeExpandAll(false)
}

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getRoleList(queryParams)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取角色列表失败')
    tableData.value = res.data.data?.records || []
    total.value = res.data.data?.total || 0
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取角色列表失败')
  }
  finally { loading.value = false }
}

function handleQuery() { queryParams.pageNum = 1; loadData() }

function resetQuery() {
  Object.assign(queryParams, { pageNum: 1, pageSize: 20, roleName: undefined, roleKey: undefined, status: undefined })
  handleQuery()
}

function handleAdd() {
  dialogTitle.value = '新增角色'
  Object.assign(form, { roleId: undefined, roleName: '', roleKey: '', roleSort: 0, dataScope: '5', status: '0', remark: '' })
  dialogVisible.value = true
}

async function handleExport() {
  try {
    const data = await exportRole(queryParams)
    downloadBlob(data.data, '角色列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '导出失败')
  }
}

function handleSelectionChange(rows: SysRole[]) {
  selectedIds.value = rows.map(r => r.roleId!)
}

async function handleBatchDelete() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteRole(selectedIds.value.join(','))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

function handleEdit(row: any) {
  dialogTitle.value = '编辑角色'
  Object.assign(form, { ...row })
  dialogVisible.value = true
}

async function handleCopy(row: any) {
  let value: string
  try {
    const res = await ElMessageBox.prompt('请输入新角色名称', '复制角色', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      inputValue: `${row.roleName}_副本`,
      inputValidator: (val) => !!val?.trim() || '角色名称不能为空'
    })
    value = res.value
  } catch {
    return
  }
  try {
    await copyRole(row.roleId!, value.trim())
    ElMessage.success('复制成功')
    loadData()
  } catch (e: unknown) { ElMessage.error(errText(e, '复制失败')) }
}

async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.roleId) {
      await updateRole(form)
    } else {
      await addRole(form)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}

async function handleStatusChange(row: any) {
  try {
    await changeRoleStatus(row.roleId!, row.status!)
    ElMessage.success('状态修改成功')
  } catch { ElMessage.error('修改失败'); row.status = row.status === '0' ? '1' : '0' }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除角色「${row.roleName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteRole(String(row.roleId))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

async function handleAssignMenu(row: any) {
  currentRoleId.value = row.roleId!
  menuDialogVisible.value = true
  try {
    const [treeResult, authResult] = await Promise.allSettled([getMenuTree(), getRoleAuthMenu(row.roleId!)])
    // 菜单树加载成功 → 填充数据
    if (treeResult.status === 'fulfilled' && treeResult.value.data?.code === 200) {
      menuTreeData.value = treeResult.value.data.data || []
    } else {
      ElMessage.error('加载菜单树失败')
      return
    }
    await nextTick()
    // 每次打开默认全部展开，便于查看/勾选完整菜单（仅作用于弹框树，不影响侧边栏）
    menuTreeExpand.value = true
    applyTreeExpandAll(true)
    // 已选菜单加载成功 → 回显选中（API返回 menuId 数字数组，无需 .map）
    if (authResult.status === 'fulfilled' && authResult.value.data?.code === 200) {
      const checkedKeys: number[] = authResult.value.data.data || []
      menuTreeRef.value?.setCheckedKeys(checkedKeys)
    } else {
      ElMessage.error('加载角色已分配菜单失败')
    }
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '加载菜单数据失败') }
}

async function handleMenuSubmit() {
  const checkedNodes = menuTreeRef.value?.getCheckedNodes(false, true) || []
  const menuIds = checkedNodes.map((n: Record<string, unknown>) => n.menuId)
  try {
    await assignRoleMenu(currentRoleId.value, menuIds)
    ElMessage.success('菜单分配成功')
    menuDialogVisible.value = false
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '分配失败') }
}

loadData()
</script>

<style scoped>
.page-container { padding: 20px; }
.menu-tree-wrap { max-height: 450px; overflow-y: auto; }
.menu-assign-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.menu-assign-search {
  flex: 1;
  min-width: 0;
}
</style>
