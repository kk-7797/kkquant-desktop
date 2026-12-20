<template>
  <div class="page-container">
    <TitleArea title="设备配对" :loading="loading" show-refresh @refresh="loadData" />

    <el-alert type="info" :closable="false" show-icon class="mb-16">
      配对码有效期 5 分钟，超时自动失效。在
      <strong>同花顺客户端（Windows guling-trader）</strong>显示验证码后，点击下方
      <strong>确认配对</strong> 即可完成设备绑定，设备随后出现在「中继概览 / 设备管理」中。
      <br />
      macOS 用户通过远端 relay 对接 Windows 同花顺客户端，无需本地 sidecar。
    </el-alert>

    <el-card shadow="never" class="section-card">
      <StateBlock v-if="loadError" type="error" :title="`配对码列表加载失败：${loadError}`">
        <el-button type="primary" @click="loadData">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="codes" :loading="loading" stripe @refresh="loadData">
        <template #empty>
          <el-empty description="当前无待确认的配对码" />
        </template>
        <el-table-column label="配对码" width="160" align="center">
          <template #default="{ row }">
            <span class="code-display">{{ row.provisioningCode || row.code || row.activationCode }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="tenantId" label="租户" width="120" align="center" show-overflow-tooltip />
        <el-table-column prop="userId" label="用户ID" width="100" align="center" />
        <el-table-column prop="deviceId" label="设备ID" min-width="220" show-overflow-tooltip />
        <el-table-column label="剩余有效期" width="140" align="center">
          <template #default="{ row }">
            <el-tag :type="timeLeft(row.provisioningExp || row.expiresAt || row.expireAt) < 60 ? 'danger' : 'success'" size="small">
              {{ timeLeft(row.provisioningExp || row.expiresAt || row.expireAt) }} 秒
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="180" align="center">
          <template #default="{ row }">
            {{ formatTime(row.createdAt || row.createTime) }}
          </template>
        </el-table-column>
        <el-table-column label="过期时间" width="180" align="center">
          <template #default="{ row }">
            {{ formatTime(row.provisioningExp || row.expiresAt || row.expireAt) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="'relay:codes:add'" type="primary" link @click="handleConfirm(row.provisioningCode || row.code || row.activationCode)">确认配对</el-button>
            <el-popconfirm
              :teleported="true"
              :popper-options="{ strategy: 'fixed' }"
              placement="top"
              title="确定撤销此配对码？"
              @confirm="handleRevoke(row.provisioningCode || row.code || row.activationCode)"
            >
              <template #reference>
                <el-button v-permission="'relay:codes:remove'" type="warning" link>撤销</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { userRelayApi } from '@/api/modules/user-relay'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { usePolling } from '@/composables/core/usePolling'

/**
 * /pending-codes 单条记录。中继侧新旧字段命名并存（驼峰 / 下划线、code / provisioningCode），
 * 因此字段全部按可选处理；时间字段后端可能给秒级时间戳或 "yyyy-MM-dd HH:mm:ss" 字符串。
 */
interface PendingCodeRow {
  provisioningCode?: string
  code?: string
  activationCode?: string
  tenantId?: string | number
  userId?: string | number
  deviceId?: string
  provisioningExp?: number | string
  expiresAt?: number | string
  expireAt?: number | string
  expires_at?: number | string
  provisioning_exp?: number | string
  createdAt?: number | string
  createTime?: number | string
}

/** confirmPendingCode 的响应体（只用到这两个字段）。 */
interface ConfirmResult {
  wsPushed?: boolean
  deviceId?: string
}

/** catch 到的是 unknown，统一在这里安全提取错误信息。 */
function errorMessage(e: unknown, fallback: string): string {
  const err = e as {
    response?: { data?: { msg?: string; detail?: string } }
    message?: string
  } | null
  return err?.response?.data?.msg || err?.response?.data?.detail || err?.message || fallback
}

const codes = ref<PendingCodeRow[]>([])
const loading = ref(false)
const loadError = ref('')

/**
 * 统一时间解析（秒）。
 *
 * 后端 @JsonFormat 输出的是 "yyyy-MM-dd HH:mm:ss"（空格分隔），这不是合法 ISO：
 * Chrome 能兜底解析，Safari / Firefox 的 Date.parse 直接返回 NaN，整行会被
 * 过滤掉 —— 表现就是「接口有数据但页面永远空」。这里补 'T' 后再解析。
 */
function toTimestamp(ts?: number | string | null): number {
  if (ts === null || ts === undefined || ts === '') return 0
  if (typeof ts === 'number') return ts > 1e12 ? ts / 1000 : ts
  const raw = String(ts).trim()
  const normalized = raw.includes('T') ? raw : raw.replace(' ', 'T')
  let parsed = Date.parse(normalized)
  if (Number.isNaN(parsed)) {
    parsed = Date.parse(raw.replace(/-/g, '/'))
  }
  return Number.isNaN(parsed) ? 0 : parsed / 1000
}

function formatTime(ts?: number | string | null) {
  const sec = toTimestamp(ts)
  return sec ? new Date(sec * 1000).toLocaleString('zh-CN') : '-'
}

function timeLeft(expiresAt: number | string | null | undefined) {
  const ts = toTimestamp(expiresAt)
  if (!ts) return 0
  return Math.max(0, Math.round(ts - Date.now() / 1000))
}

async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res: unknown = await userRelayApi.listPendingCodes()
    const payload = (res ?? {}) as Record<string, unknown>
    const rawList = Array.isArray(res)
      ? res
      : (payload.pendingCodes ?? payload.pending_codes ?? payload.list ?? [])
    const list = rawList as PendingCodeRow[]
    // 本页只处理设备端发起配对后中继生成的 6 位配对码；8 位激活码（initProvision 生成）
    // 由设备激活流程消费，管理面确认会被 relay /api/v1/pair 拒绝（422）。
    const rows = list
      .filter((c) => /^\d{6}$/.test(String(c.provisioningCode ?? c.code ?? '')))
      .filter(
        (c) => timeLeft(c.provisioningExp ?? c.expiresAt ?? c.expireAt ?? c.expires_at ?? c.provisioning_exp) > 0
      )
    codes.value = rows
    if (import.meta.env.DEV && list?.length && !rows.length) {
      console.warn('[PendingCodes] 有数据但全部被判为过期，检查时间字段：', list[0])
    }
  } catch (e: unknown) {
    codes.value = []
    loadError.value = errorMessage(e, '配对码列表加载失败')
  } finally {
    loading.value = false
  }
}

async function handleRevoke(code: string) {
  try {
    await userRelayApi.revokePendingCode(code)
    ElMessage.success('配对码已撤销')
    await loadData()
  } catch (e: unknown) {
    ElMessage.error(errorMessage(e, '撤销失败'))
  }
}

async function handleConfirm(code: string) {
  try {
    const res = (await userRelayApi.confirmPendingCode(code)) as ConfirmResult | null
    if (res?.wsPushed === false) {
      ElMessage.warning('已绑定，但 Trader 的 WS 连接不在本实例，token 未下发')
    } else {
      ElMessage.success(`设备 ${res?.deviceId ?? ''} 配对成功`)
    }
  } catch (e: unknown) {
    ElMessage.error(errorMessage(e, '配对失败'))
  }
  await loadData()
}

usePolling(loadData, { intervalMs: 10_000 })
</script>

<style scoped lang="scss">
.mb-16 {
  margin-bottom: 16px;
}

.section-card {
  border-radius: var(--kk-radius-sm);
}

.code-display {
  font-family: 'Courier New', monospace;
  font-size: var(--kk-font-size-xl);
  letter-spacing: 4px;
  color: var(--el-color-primary);
  font-weight: 600;
}
</style>
