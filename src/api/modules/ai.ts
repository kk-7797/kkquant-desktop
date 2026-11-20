import http, { getBaseURL } from '@/api/base'
import { useUserStore } from '@/stores/user'
import { platformFetch } from '@/config/server'

export interface ChannelVO {
  channelId: number
  channelCode: string
  channelName: string
  displayName: string
  enabled: number
}

export interface SysAgentVO {
  agentId: number
  agentName: string
  agentCode: string
  enabled: number
}

export interface SysPromptVO {
  promptId: number
  promptName: string
  scene: string
  content: string
  variables: string | null
  version: number
  enabled: number
  isActive: number
}

export interface PromptPageQuery {
  pageNum?: number
  pageSize?: number
  promptName?: string
  scene?: string
  enabled?: number
}

export interface PromptSaveReq {
  promptId?: number
  promptName: string
  scene: string
  content: string
  variables?: unknown
  enabled?: number
  isActive?: number
}

export const getAiChannels = () => http.get('/ai/channels')
/** 测试后端渠道连通性（会顺带刷新该渠道的 healthStatus） */
export const testAiChannel = (channelId: string) => http.post(`/ai/channels/${channelId}/test`)

/** 已启用的 Agent Team 列表（多角色辩论式决策分析用） */
export const listAiTeams = () => http.get('/system/agent-team/enabled')
/** 按团队编码执行一次多角色辩论分析 */
export const runAiTeamByCode = (teamCode: string, query: string, params?: Record<string, unknown>) =>
  http.post(`/ai/agent-team/execute-by-code/${encodeURIComponent(teamCode)}`, { query, params })
export const getAgentPage = (params: Record<string, unknown>) => http.get('/system/agent/page', { params })
export const getAgentTeamPage = (params: Record<string, unknown>) => http.get('/system/agent-team/page', { params })
export const getPromptPage = (params: PromptPageQuery) => http.get('/system/prompt/page', { params })
export const addPrompt = (data: PromptSaveReq) => http.post('/system/prompt', data)

export interface AiStreamCallbacks {
  onChunk: (text: string) => void
  onDone?: () => void
  onError?: (err: string) => void
  signal?: AbortSignal
}

export async function aiDialogStream(
  body: Record<string, unknown>,
  callbacks: AiStreamCallbacks,
): Promise<void> {
  const userStore = useUserStore()
  const url = `${getBaseURL()}/ai/generate/strategy/dialog/stream`
  const resp = await platformFetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${userStore.token}`,
      'X-Tenant-Id': String(userStore.tenantId ?? ''),
      'X-Client-Type': 'desktop',
    },
    body: JSON.stringify(body),
    signal: callbacks.signal,
  })
  if (!resp.ok || !resp.body) {
    callbacks.onError?.(`HTTP ${resp.status}`)
    return
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''
    for (const line of lines) {
      if (line.startsWith('data:')) {
        const data = line.slice(5).trim()
        if (data === '[DONE]') { callbacks.onDone?.(); return }
        try {
          const parsed = JSON.parse(data)
          if (parsed.content) callbacks.onChunk(parsed.content)
          if (parsed.error) callbacks.onError?.(parsed.error)
        } catch { /* skip non-JSON */ }
      }
    }
  }
  callbacks.onDone?.()
}

export interface DialogGenReq {
  sessionId?: string
  message: string
  autoSelfCheck?: boolean
  timeoutMs?: number
  scene?: string
}

export interface DialogGenResp {
  sessionId?: string
  suggestedName?: string
  strategyCode?: string
  sourceCode?: string
  pythonClass?: string
  strategyId?: number
  selfCheck?: Record<string, { pass: boolean; message?: string }>
  warnings?: string[]
  persisted?: boolean
  providerCode?: string
  modelCode?: string
  message?: string
  mcpUnavailable?: boolean
}

export const chatAssistant = (data: Omit<DialogGenReq, 'scene'>) =>
  http.post('/ai/generate/strategy/dialog', { ...data, scene: 'assistant' })

export async function agentExecuteStream(
  agentId: number,
  body: Record<string, unknown>,
  callbacks: AiStreamCallbacks,
): Promise<void> {
  const userStore = useUserStore()
  const url = `${getBaseURL()}/system/agent/execute/${agentId}/stream`
  const resp = await platformFetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${userStore.token}`,
      'X-Tenant-Id': String(userStore.tenantId ?? ''),
      'X-Client-Type': 'desktop',
    },
    body: JSON.stringify(body),
    signal: callbacks.signal,
  })
  if (!resp.ok || !resp.body) {
    callbacks.onError?.(`HTTP ${resp.status}`)
    return
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''
    for (const line of lines) {
      if (line.startsWith('data:')) {
        const data = line.slice(5).trim()
        if (data === '[DONE]') { callbacks.onDone?.(); return }
        try {
          const parsed = JSON.parse(data)
          if (parsed.content) callbacks.onChunk(parsed.content)
          if (parsed.error) callbacks.onError?.(parsed.error)
        } catch { /* skip */ }
      }
    }
  }
  callbacks.onDone?.()
}