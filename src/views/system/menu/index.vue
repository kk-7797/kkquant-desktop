<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="菜单管理" />

    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="菜单名称">
        <el-input
          v-model="queryParams.menuName"
          placeholder="请输入"
          clearable
          style="width: 180px"
          :aria-label="'菜单名称'"
          @keyup.enter="handleQuery"
        />
      </el-form-item>
      <el-form-item label="可见">
        <el-select v-model="queryParams.visible" placeholder="全部" clearable style="width: 120px" :aria-label="'可见'">
          <el-option label="显示" value="0" />
          <el-option label="隐藏" value="1" />
        </el-select>
      </el-form-item>
    </SearchArea>

    <!-- 表格（树形 + 操作栏） -->
    <StateBlock v-if="loadError" type="error" :title="`菜单列表加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :key="tableKey"
      :data="tableData"
      :loading="loading"
      stripe
      border
      row-key="menuId"
      :tree-props="{ children: 'children', hasChildren: 'hasChildren' }"
      :default-expand-all="isExpandAll"
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:menu:add']" type="primary" :icon="Plus" @click="handleAdd(null)">
          新增菜单
        </el-button>
        <el-button :icon="Sort" @click="toggleExpandAll">{{ isExpandAll ? '折叠' : '展开' }}</el-button>
      </template>

      <el-table-column label="菜单名称" prop="menuName" min-width="200" />
      <el-table-column label="图标" prop="icon" width="100" align="center">
        <template #default="{ row }">
          <span v-if="row.icon">{{ row.icon }}</span>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="排序" prop="orderNum" width="80" align="center" />
      <el-table-column label="权限标识" prop="perms" width="180" show-overflow-tooltip />
      <el-table-column label="组件路径" prop="component" width="180" show-overflow-tooltip />
      <el-table-column label="类型" prop="menuType" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="menuTypeMap[row.menuType]?.type || 'info'" size="small">
            {{ menuTypeMap[row.menuType]?.text || row.menuType }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="可见" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="row.visible === '0' ? 'success' : 'info'" size="small">
            {{ row.visible === '0' ? '显示' : '隐藏' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-permission="['system:menu:add']" link type="primary" @click="handleAdd(row)">新增子菜单</el-button>
          <el-button v-permission="['system:menu:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
          <el-button v-permission="['system:menu:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>
    </template>

    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="640px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="上级菜单" prop="parentId">
          <el-tree-select
            v-model="form.parentId"
            :data="menuTreeData"
            :props="{ label: 'menuName', children: 'children' }"
            value-key="menuId"
            check-strictly
            placeholder="选择上级菜单"
            clearable
            style="width: 100%"
            :aria-label="'上级菜单'"
          />
        </el-form-item>
        <el-form-item label="菜单类型" prop="menuType">
          <el-radio-group v-model="form.menuType">
            <el-radio value="M">目录</el-radio>
            <el-radio value="C">菜单</el-radio>
            <el-radio value="F">按钮</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="菜单名称" prop="menuName">
          <el-input v-model="form.menuName" placeholder="请输入菜单名称" :aria-label="'菜单名称'" />
        </el-form-item>
        <el-form-item label="显示顺序" prop="orderNum">
          <el-input-number v-model="form.orderNum" :min="0" :max="999" />
        </el-form-item>
        <el-form-item v-if="form.menuType !== 'F'" label="路由地址" prop="path">
          <el-input v-model="form.path" placeholder="请输入路由地址" :aria-label="'路由地址'" />
        </el-form-item>
        <el-form-item v-if="form.menuType === 'C'" label="组件路径" prop="component">
          <el-input v-model="form.component" placeholder="请输入组件路径" :aria-label="'组件路径'" />
        </el-form-item>
        <el-form-item label="权限标识" prop="perms">
          <el-input v-model="form.perms" placeholder="请输入权限标识" :aria-label="'权限标识'" />
        </el-form-item>
        <el-form-item v-if="form.menuType !== 'F'" label="图标" prop="icon">
          <el-input v-model="form.icon" placeholder="请输入图标" :aria-label="'图标'" />
        </el-form-item>
        <el-form-item label="是否显示" prop="visible">
          <el-radio-group v-model="form.visible">
            <el-radio value="0">显示</el-radio>
            <el-radio value="1">隐藏</el-radio>
          </el-radio-group>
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
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { Plus, Sort } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  getMenuList,
  getMenuTree,
  addMenu,
  updateMenu,
  deleteMenu,
  type SysMenu
} from '@/api/modules/menu'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'SysMenuIndex' })

const menuTypeMap: Record<string, { text: string; type: any }> = {
  M: { text: '目录', type: 'primary' },
  C: { text: '菜单', type: 'success' },
  F: { text: '按钮', type: 'warning' }
}

const loading = ref(false)
const loadError = ref('')
const allMenuList = ref<SysMenu[]>([])
const tableData = ref<SysMenu[]>([])
const menuTreeData = ref<any[]>([])
const isExpandAll = ref(false)
const tableKey = ref(Math.random())

const queryParams = reactive<{ menuName?: string; visible?: string }>({
  menuName: undefined,
  visible: undefined
})

// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({
  menuId: undefined,
  parentId: 0,
  menuName: '',
  orderNum: 0,
  path: '',
  component: '',
  menuType: 'M',
  perms: '',
  icon: '',
  visible: '0',
  status: '0',
  remark: ''
})

const rules: FormRules = {
  menuName: [{ required: true, message: '请输入菜单名称', trigger: 'blur' }],
  orderNum: [{ required: true, message: '请输入显示顺序', trigger: 'blur' }]
}

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getMenuList()
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取菜单列表失败')
    allMenuList.value = res.data.data || []
    applyFilter()
  } catch (e: unknown) {
    allMenuList.value = []
    tableData.value = []
    loadError.value = errText(e, '获取菜单列表失败')
  } finally {
    loading.value = false
  }
}

function applyFilter() {
  const { menuName, visible } = queryParams
  if (!menuName && !visible) {
    tableData.value = allMenuList.value
    return
  }
  tableData.value = filterTree(allMenuList.value, menuName, visible)
}

function filterTree(nodes: SysMenu[], name?: string, visible?: string): SysMenu[] {
  const result: SysMenu[] = []
  for (const node of nodes) {
    const children = node.children ? filterTree(node.children, name, visible) : []
    const matchName = !name || node.menuName.includes(name)
    const matchVisible = !visible || node.visible === visible
    if ((matchName && matchVisible) || children.length > 0) {
      result.push({ ...node, children })
    }
  }
  return result
}

function handleQuery() {
  applyFilter()
}

function resetQuery() {
  Object.assign(queryParams, { menuName: undefined, visible: undefined })
  applyFilter()
}

function toggleExpandAll() {
  isExpandAll.value = !isExpandAll.value
  tableKey.value = Math.random()
}

function resetForm() {
  Object.assign(form, {
    menuId: undefined,
    parentId: 0,
    menuName: '',
    orderNum: 0,
    path: '',
    component: '',
    menuType: 'M',
    perms: '',
    icon: '',
    visible: '0',
    status: '0',
    remark: ''
  })
}

async function loadMenuTree() {
  try {
    const res = await getMenuTree()
    if (res.data?.code === 200) {
      menuTreeData.value = [{ menuId: 0, menuName: '主类目', children: res.data.data || [] }]
    }
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '获取菜单树失败')
  }
}

function handleAdd(parent: any) {
  resetForm()
  if (parent) {
    form.parentId = parent.menuId
  }
  dialogTitle.value = '新增菜单'
  loadMenuTree()
  dialogVisible.value = true
}

function handleEdit(row: any) {
  resetForm()
  Object.assign(form, row)
  dialogTitle.value = '编辑菜单'
  loadMenuTree()
  dialogVisible.value = true
}

async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.menuId) {
      await updateMenu(form)
    } else {
      await addMenu(form)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '保存失败')
  }
}

async function handleDelete(row: any) {
  if (row.children?.length) {
    ElMessage.warning('请先删除子菜单')
    return
  }
  try {
    await ElMessageBox.confirm(`确认删除菜单「${row.menuName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteMenu(row.menuId!)
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

loadData()
</script>

<style scoped>
.page-container {
  padding: 20px;
}
</style>
