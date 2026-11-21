<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText } from '../api'

const data = ref<any>(null)
const loading = ref(false)
const showCreate = ref(false)
const form = ref({ slot: 1, name: '', broker: '', account_no: '', enabled: true })

async function load() {
  loading.value = true
  try { data.value = await api.accountsManaged() }
  catch (e) { ElMessage.error(errText(e)) }
  finally { loading.value = false }
}

async function create() {
  try {
    await api.accountCreate({ ...form.value })
    ElMessage.success('账户已添加')
    showCreate.value = false
    form.value = { slot: (data.value?.accounts?.length || 0) + 1, name: '', broker: '', account_no: '', enabled: true }
    load()
  } catch (e) { ElMessage.error(errText(e)) }
}

async function toggle(slot: number, enabled: boolean) {
  try {
    await api.accountUpdate(slot, { enabled: !enabled })
    load()
  } catch (e) { ElMessage.error(errText(e)) }
}

async function remove(slot: number) {
  try {
    await ElMessageBox.confirm(`确认删除账户 slot ${slot}？`, '删除', { type: 'warning' })
    await api.accountDelete(slot)
    ElMessage.success('已删除')
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

async function switchAccount(slot: number) {
  try {
    await ElMessageBox.confirm(
      `切换到账户 slot ${slot}？切换前会自动检查在飞委托和待确认建议，非空则拒绝切换。`,
      '安全切换账户', { type: 'warning' })
    const r = await api.accountSwitch(slot)
    ElMessage.success(`已切换到 slot ${slot}`)
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

onMounted(() => {
  form.value.slot = 1
  load()
})
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">多账户管理</h3>
        <el-button size="small" @click="load" :loading="loading">刷新</el-button>
        <el-button size="small" type="primary" @click="showCreate = true">添加账户</el-button>
      </div>
      <div class="qd-muted" style="margin-top:6px">
        当前账户：<strong>{{ data?.current?.name || '未设置' }}</strong>（slot {{ data?.current_slot }}）
        · 切换前自动检查在飞委托与待确认建议，非空则拒绝。
      </div>
      <el-table :data="data?.accounts || []" size="small" style="margin-top:10px">
        <el-table-column prop="slot" label="Slot" width="70" />
        <el-table-column prop="name" label="名称" width="140" />
        <el-table-column prop="broker" label="券商" width="120" />
        <el-table-column prop="account_no" label="账号" width="160" />
        <el-table-column label="启用" width="90">
          <template #default="{ row }">
            <el-switch :model-value="row.enabled" @change="toggle(row.slot, row.enabled)" />
          </template>
        </el-table-column>
        <el-table-column label="当前" width="80">
          <template #default="{ row }">
            <el-tag v-if="data?.current_slot === row.slot" type="success" size="small">当前</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160">
          <template #default="{ row }">
            <el-button v-if="data?.current_slot !== row.slot" size="small" type="primary" @click="switchAccount(row.slot)">切换</el-button>
            <el-button size="small" type="danger" @click="remove(row.slot)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="showCreate" title="添加账户" width="480px">
      <el-form label-width="80px">
        <el-form-item label="Slot">
          <el-input-number v-model="form.slot" :min="1" style="width:100%" />
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="form.name" placeholder="账户别名" />
        </el-form-item>
        <el-form-item label="券商">
          <el-input v-model="form.broker" placeholder="券商名称" />
        </el-form-item>
        <el-form-item label="账号">
          <el-input v-model="form.account_no" placeholder="资金账号" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" @click="create">添加</el-button>
      </template>
    </el-dialog>
  </div>
</template>
