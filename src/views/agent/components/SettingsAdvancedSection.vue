<template>
  <el-collapse v-model="advancedOpen" class="st-advanced span-2">
    <el-collapse-item name="advanced">
      <template #title>
        <span class="adv-title">高级设置</span>
        <span class="adv-hint">{{ advancedSectionHint(hasRealLogin()) }}</span>
      </template>

      <div class="adv-body">
        <div class="adv-row">
          <div class="row-main">
            <div class="row-title">
              工具执行模式（MCP）
              <el-tag
                v-if="mcpResult"
                size="small"
                :type="mcpResult.ok ? 'success' : 'danger'"
                class="mcp-tag"
              >
                {{ mcpResult.ok ? '正常' : '连不上' }}
              </el-tag>
            </div>
            <div class="row-desc">
              当前：{{ hasRealLogin() ? '后端（直连网关 REST）' : '本地（内置工具，不出网）' }}
            </div>
            <div v-if="mcpResult" class="row-desc mcp-result" :class="{ 'is-bad': !mcpResult.ok }">
              {{ mcpResult.text }}
            </div>
          </div>
          <div class="row-action">
            <el-button size="small" plain :loading="mcpChecking" @click="testMcp">
              {{ mcpResult && !mcpResult.ok ? '重试' : '测试连接' }}
            </el-button>
          </div>
        </div>

        <template v-if="hasRealLogin()">
          <div class="adv-block">
            <div class="adv-block-head">
              <span>服务端 AI 渠道健康</span>
              <el-button size="small" plain :loading="healthLoading" @click="loadChannels">刷新</el-button>
            </div>
            <div v-if="channelsErr" class="adv-empty">
              <div class="row-main">
                <div class="row-title">{{ channelsErr.title }}</div>
                <div class="row-desc">{{ channelsErr.hint }}</div>
              </div>
              <div class="row-action">
                <el-button size="small" plain :loading="healthLoading" @click="loadChannels">重试</el-button>
              </div>
            </div>
            <ChannelsHealthTable v-else :channels="channels" :testing="testing" @test="runChannelTest" />
          </div>

          <div class="adv-block">
            <div class="adv-block-head">
              <span>Agent 接入令牌</span>
              <el-button size="small" plain :loading="tokensLoading" @click="loadTokens">刷新</el-button>
            </div>
            <p class="muted">
              供外部 Agent / 脚本调用量化工具的 Bearer 令牌，明文只在签发时显示一次。
            </p>
            <div v-if="tokenErr" class="adv-empty">
              <div class="row-main">
                <div class="row-title">{{ tokenErr.title }}</div>
                <div class="row-desc">{{ tokenErr.hint }}</div>
              </div>
              <div class="row-action">
                <el-button size="small" plain :loading="tokensLoading" @click="loadTokens">重试</el-button>
              </div>
            </div>
            <TokenListTable v-if="!tokenErr" :tokens="tokens" @rotate="rotateToken" @revoke="removeToken" />

            <div v-if="!tokenErr" class="token-create">
              <el-input v-model="tokenForm.name" size="small" placeholder="令牌名称，如：桌面客户端" class="tok-name" />
              <el-checkbox-group v-model="tokenForm.scopes" size="small">
                <el-checkbox value="R">只读 R</el-checkbox>
                <el-checkbox value="W">写入 W</el-checkbox>
                <el-checkbox value="B">账单 B</el-checkbox>
              </el-checkbox-group>
              <el-select v-model="tokenForm.days" size="small" class="tok-days">
                <el-option :value="30" label="30 天" />
                <el-option :value="90" label="90 天" />
                <el-option :value="180" label="180 天" />
              </el-select>
              <el-button type="primary" size="small" :loading="creating" @click="submitToken">签发</el-button>
            </div>
          </div>
        </template>

        <div v-else class="adv-login-tip">
          <div class="row-main">
            <div class="row-title">服务端 AI 渠道与接入令牌</div>
            <div class="row-desc">
              这两项属于在线能力：渠道健康、渠道测试、Agent 令牌签发都要连服务端。单机模式下本机的模型与工具照常可以用。
            </div>
          </div>
          <div class="row-action">
            <el-button size="small" type="primary" plain @click="router.push('/login-entry')">
              去登录
            </el-button>
          </div>
        </div>
      </div>
    </el-collapse-item>
    <TokenIssuedDialog :open="createdVisible" :token="created" @update:open="createdVisible = $event" />
  </el-collapse>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getAiChannels, testAiChannel } from '@/api/modules/ai'
import {
  listAgentTokens,
  createAgentToken,
  revokeAgentToken,
  rotateAgentToken,
  type AgentTokenRow,
  type CreatedAgentToken,
} from '@/api/modules/agent-token'
import { unwrapApi } from '@/utils/api-response'
import { mcpClient } from '@/agent/runtime'
import { hasRealLogin } from '@/agent/auth-bridge'
import {
  advancedSectionHint,
  describeCloudLoadError,
  mcpFailureHint,
  mcpSuccessLabel,
  type CloudLoadError,
} from '@/utils/settings-advanced'
import { getBaseURL } from '@/api/base'
import TokenIssuedDialog from './TokenIssuedDialog.vue'
import ChannelsHealthTable, { type ChannelVO } from './ChannelsHealthTable.vue'
import TokenListTable from './TokenListTable.vue'

const router = useRouter()
const advancedOpen = ref<string[]>([])

const testing = ref('')
const channels = ref<ChannelVO[]>([])
const channelsErr = ref<CloudLoadError | null>(null)
const healthLoading = ref(false)

async function loadChannels() {
  healthLoading.value = true
  try {
    const raw = unwrapApi<ChannelVO[]>(await getAiChannels())
    channels.value = Array.isArray(raw) ? raw : []
    channelsErr.value = null
  } catch (e) {
    channels.value = []
    channelsErr.value = describeCloudLoadError('channels', e, getBaseURL())
  } finally {
    healthLoading.value = false
  }
}

async function runChannelTest(id?: string) {
  if (!id) return
  testing.value = id
  try {
    const r = unwrapApi<{ ok?: boolean; message?: string; testedAt?: string }>(
      await testAiChannel(id)
    )
    ElMessage[r?.ok ? 'success' : 'warning'](r?.message || (r?.ok ? '连通正常' : '渠道不可用'))
    await loadChannels()
  } catch (e) {
    ElMessage.error(`测试失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    testing.value = ''
  }
}

const mcpChecking = ref(false)
/** 最近一次 MCP 自检结果：null = 还没测过 */
const mcpResult = ref<{ ok: boolean; text: string } | null>(null)

async function testMcp() {
  mcpChecking.value = true
  try {
    // 工具目录本身是常量（local/backend 两种模式共用），所以只读目录永远"成功"。
    // 真正要验的是执行通道：拿一个只读工具真调一次。
    const tools = await mcpClient.listTools()
    const probe = await mcpClient.callTool({ tool: 'deploy.get_positions', arguments: {} })
    if (probe?.result == null) throw new Error(`探针返回空结果：${JSON.stringify(probe).slice(0, 80)}`)
    mcpResult.value = {
      ok: true,
      text: `${mcpSuccessLabel(tools.length)}，执行通道已响应（${hasRealLogin() ? '后端 REST' : '本机引擎'}）`
    }
    ElMessage.success(`执行通道正常：${tools.length} 个工具可用`)
  } catch (e) {
    mcpResult.value = { ok: false, text: mcpFailureHint(hasRealLogin(), getBaseURL()) }
    ElMessage.error(`连接失败：${(e as Error)?.message || e}`)
  } finally {
    mcpChecking.value = false
  }
}

const tokens = ref<AgentTokenRow[]>([])
const tokensLoading = ref(false)
const tokenErr = ref<CloudLoadError | null>(null)
const tokenForm = ref<{ name: string; scopes: string[]; days: number }>({ name: '', scopes: ['R'], days: 90 })
const creating = ref(false)
const created = ref<CreatedAgentToken | null>(null)
const createdVisible = ref(false)

async function loadTokens() {
  if (!hasRealLogin()) {
    tokenErr.value = { kind: 'auth', title: '需要在线账号', hint: '接入令牌要在登录在线模式后管理。' }
    tokens.value = []
    return
  }
  tokensLoading.value = true
  tokenErr.value = null
  try {
    const raw = unwrapApi<{ items?: AgentTokenRow[] }>(await listAgentTokens({ limit: 50, offset: 0 }))
    tokens.value = Array.isArray(raw?.items) ? raw.items : []
  } catch (e) {
    tokenErr.value = describeCloudLoadError('tokens', e, getBaseURL())
    tokens.value = []
  } finally {
    tokensLoading.value = false
  }
}

async function submitToken() {
  if (!tokenForm.value.name.trim()) {
    ElMessage.warning('请填写令牌名称')
    return
  }
  if (!tokenForm.value.scopes.length) {
    ElMessage.warning('至少选择一个权限范围')
    return
  }
  creating.value = true
  try {
    // 只传日期（yyyy-MM-dd）：后端按当日 23:59:59 计算，避免时区偏差
    const expiresAt = tokenForm.value.days > 0
      ? new Date(Date.now() + tokenForm.value.days * 86400000).toISOString().slice(0, 10)
      : undefined
    const data = unwrapApi<CreatedAgentToken>(
      await createAgentToken({
        name: tokenForm.value.name.trim(),
        scopes: tokenForm.value.scopes,
        expiresAt
      })
    )
    created.value = data
    createdVisible.value = true
    tokenForm.value = { name: '', scopes: ['R'], days: 90 }
    await loadTokens()
  } catch (e) {
    ElMessage.error(`签发失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    creating.value = false
  }
}

async function removeToken(row: AgentTokenRow) {
  try {
    await revokeAgentToken(row.tokenId)
    ElMessage.success(`已吊销 ${row.name}`)
    await loadTokens()
  } catch (e) {
    ElMessage.error(`吊销失败：${(e as Error)?.message || '接口异常'}`)
  }
}

async function rotateToken(row: AgentTokenRow) {
  try {
    await ElMessageBox.confirm(
      `轮换后「${row.name}」的旧密钥立刻失效，正在用它的 Agent 需要换成新密钥。继续？`,
      '轮换令牌',
      { type: 'warning', confirmButtonText: '轮换', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const data = unwrapApi<CreatedAgentToken>(await rotateAgentToken(row.tokenId))
    created.value = data
    createdVisible.value = true
    await loadTokens()
  } catch (e) {
    ElMessage.error(`轮换失败：${(e as Error)?.message || '接口异常'}`)
  }
}

onMounted(() => {
  // 单机模式没有账号，云端两块（AI 渠道 / 接入令牌）一律不发请求：
  // 否则云侧回 401，全局 401 处理会把用户踢到 /login——而单机模式下根本没有登录入口
  if (!hasRealLogin()) {
    channels.value = []
    tokens.value = []
    return
  }
  void loadChannels()
  void loadTokens()
})
</script>

<style scoped lang="scss">
.st-advanced {
  margin-bottom: 14px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  overflow: hidden;

  :deep(.el-collapse-item__header) {
    height: auto;
    padding: 11px 16px;
    font-size: var(--kk-font-size-body);
    font-weight: 600;
    line-height: 1.4;
    color: var(--kk-text-primary);
    background: var(--kk-bg-card);
    border-bottom-color: var(--kk-border-card);
  }

  :deep(.el-collapse-item__wrap) {
    background: var(--kk-bg-card);
    border-bottom: none;
  }

  :deep(.el-collapse-item__content) {
    padding: 0 16px 14px;
  }
}

.adv-title {
  margin-right: 8px;
}

.adv-hint {
  font-size: var(--kk-font-size-xs);
  font-weight: 400;
  color: var(--kk-text-muted);
}

.adv-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 0;
  border-bottom: 1px solid var(--kk-a-xffffff-045);
}

.adv-block {
  padding-top: 12px;
}

.adv-block + .adv-block {
  margin-top: 12px;
  border-top: 1px solid var(--kk-a-xffffff-045);
}

.adv-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: var(--kk-font-size-sm);
  font-weight: 600;
  color: var(--kk-text-secondary);
}

.adv-login-tip {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--kk-a-xffffff-045);
}

/* 云端区块读不到数据时的空态：结论 + 地址 + 重试，别只甩一行接口原文 */
.adv-empty {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 14px;
  border-radius: var(--kk-radius-control);
  background: var(--kk-a-xffffff-030);
  border: 1px solid var(--kk-a-xffffff-070);
}

.adv-empty .row-title {
  font-size: var(--kk-font-size-body);
}

.adv-empty .row-desc {
  margin-top: 2px;
  line-height: 1.5;
}

.mcp-tag {
  margin-left: 8px;
  font-weight: 400;
}

/* 自检结论：连不上时用警示色，正常时保持次要色 */
.mcp-result {
  margin-top: 2px;
  line-height: 1.5;
}

.mcp-result.is-bad {
  color: var(--kk-warning);
}

.row-main {
  flex: 1;
  min-width: 0;
}

.row-title {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.row-desc {
  margin-top: 3px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.55;
  color: var(--kk-text-muted);
}

.row-action {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;

  .el-button + .el-button {
    margin-left: 0;
  }
}

.muted {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.token-create {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.tok-name {
  width: 220px;
}

.tok-days {
  width: 110px;
}
</style>