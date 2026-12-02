import { describe, expect, it } from 'vitest'
import {
  baseUrlFromEndpoint,
  explainModelHttpError,
  modelChatCandidates,
  modelChatEndpoint,
  normalizeApiKey,
  normalizeModelBaseUrl,
} from '../modelEndpoint'

describe('modelEndpoint 兼容层', () => {
  it('去掉尾部斜杠和误粘的完整 endpoint', () => {
    expect(normalizeModelBaseUrl(' https://api.deepseek.com/v1/ ')).toBe('https://api.deepseek.com/v1')
    expect(normalizeModelBaseUrl('https://api.deepseek.com/v1/chat/completions')).toBe(
      'https://api.deepseek.com/v1'
    )
    expect(normalizeModelBaseUrl('https://api.anthropic.com/v1/messages')).toBe(
      'https://api.anthropic.com/v1'
    )
  })

  it('给根路径和 LongCat 的 /openai 补 /v1，但不改自定义 /api', () => {
    expect(normalizeModelBaseUrl('https://api.deepseek.com')).toBe('https://api.deepseek.com/v1')
    expect(normalizeModelBaseUrl('https://api.longcat.chat/openai')).toBe(
      'https://api.longcat.chat/openai/v1'
    )
    expect(normalizeModelBaseUrl('https://gateway.example.com/api')).toBe(
      'https://gateway.example.com/api'
    )
  })

  it('按协议生成请求地址', () => {
    expect(modelChatEndpoint('https://api.deepseek.com/v1', 'openai')).toBe(
      'https://api.deepseek.com/v1/chat/completions'
    )
    expect(modelChatEndpoint('https://maas-api.cn-huabei-1.xf-yun.com/v2', 'openai')).toBe(
      'https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions'
    )
    expect(modelChatEndpoint('https://api.longcat.chat/openai', 'openai')).toBe(
      'https://api.longcat.chat/openai/v1/chat/completions'
    )
    expect(modelChatEndpoint('https://api.anthropic.com', 'anthropic')).toBe(
      'https://api.anthropic.com/v1/messages'
    )
    expect(modelChatEndpoint('https://api.anthropic.com/v1', 'anthropic')).toBe(
      'https://api.anthropic.com/v1/messages'
    )
  })

  it('只生成同 host 的候选路径，v1/v2 互为兜底', () => {
    expect(modelChatCandidates('https://maas-api.cn-huabei-1.xf-yun.com/v1', 'openai')).toEqual([
      'https://maas-api.cn-huabei-1.xf-yun.com/v1/chat/completions',
      'https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions',
    ])
    expect(modelChatCandidates('https://maas-api.cn-huabei-1.xf-yun.com/v2', 'openai')).toEqual([
      'https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions',
      'https://maas-api.cn-huabei-1.xf-yun.com/v1/chat/completions',
    ])
    expect(modelChatCandidates('https://gateway.example.com/api', 'openai')).toEqual([
      'https://gateway.example.com/api/chat/completions',
      'https://gateway.example.com/api/v1/chat/completions',
    ])
  })

  it('从成功地址反推 Base URL', () => {
    expect(
      baseUrlFromEndpoint('https://api.longcat.chat/openai/v1/chat/completions', 'openai')
    ).toBe('https://api.longcat.chat/openai/v1')
    expect(baseUrlFromEndpoint('https://api.anthropic.com/v1/messages', 'anthropic')).toBe(
      'https://api.anthropic.com'
    )
  })

  it('清理误粘的 Bearer 前缀和包裹引号', () => {
    expect(normalizeApiKey('  Bearer sk-abc  ')).toBe('sk-abc')
    expect(normalizeApiKey('"sk-abc"')).toBe('sk-abc')
    expect(normalizeApiKey("'sk-abc'")).toBe('sk-abc')
    expect(normalizeApiKey('sk-abc')).toBe('sk-abc')
  })

  it('把 HTTP 错误翻译成可操作提示', () => {
    expect(explainModelHttpError(401, '{"error":{"message":"apikey not found"}}')).toContain(
      '没有识别这把 API Key'
    )
    expect(
      explainModelHttpError(
        401,
        '{"message":"HMAC signature cannot be verified: apikey not found"}',
        'https://maas-api.cn-huabei-1.xf-yun.com/v1/chat/completions'
      )
    ).toContain('讯飞没有识别这把 API Key')
    expect(
      explainModelHttpError(
        401,
        '{"error":{"message":"无效的AppId: 1f6ba93bced144efb420fbb6cdc37bd0.sd6zVwgKyYYJQqRS"}}',
        'https://api.longcat.com/openai/v1/chat/completions'
      )
    ).toContain('LongCat不识别这把 Key')
    expect(explainModelHttpError(404, '{"message":"model not found"}')).toContain(
      '接口路径或模型不存在'
    )
    expect(explainModelHttpError(400, '{"error":{"message":"bad max_tokens"}}')).toContain(
      '请求参数或模型不兼容'
    )
  })
})
