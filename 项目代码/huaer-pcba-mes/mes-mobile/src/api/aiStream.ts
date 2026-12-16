/**
 * AI 助手流式接口 — 原生 fetch + ReadableStream 解析 SSE。
 *
 * 为什么不用 axios：全局实例的响应拦截器会把响应体按 {code,message,data} 解包，
 * 而 text/event-stream 是连续字节流，必须逐块读取、按空行切分事件帧。
 * 事件切分逻辑与 mes-frontend/src/api/agentStream.ts 保持一致。
 *
 * 请求经 /ai 前缀走代理：dev → vite 代理到 http://localhost:8087，
 * 生产 → nginx 反代到 mes-ai-service:8087（proxy_buffering off）。
 */
import { getToken } from '@/utils/auth'

const AI_BASE_URL = '/ai'

export type AgentStreamEvent =
  | 'agent_start'
  | 'supervisor'
  | 'dispatch'
  | 'agent_step'
  | 'tool_call'
  | 'tool_result'
  | 'agent_result'
  | 'need_confirm'
  | 'report'
  | 'status'
  | 'token'
  | 'evidence'
  | 'draft'
  | 'done'
  | 'error'

export interface AgentStreamPayload {
  ts?: number
  agent?: string
  tool?: string
  content?: string
  text?: string
  delta?: string
  message?: string
  code?: string
  session_id?: string
  [key: string]: any
}

export interface StreamHandlers {
  /** 任意事件都会回调（打字机 / 步骤条 / 引用折叠均由视图层分发） */
  onEvent?: (event: AgentStreamEvent, payload: AgentStreamPayload) => void
  onDone?: (payload: AgentStreamPayload) => void
  onError?: (message: string, code?: string) => void
}

export async function streamAgent(
  message: string,
  sessionId: string | null,
  handlers: StreamHandlers = {},
  signal?: AbortSignal
): Promise<void> {
  const token = getToken()
  const response = await fetch(`${AI_BASE_URL}/api/v1/agent/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      message,
      history: [],
      context: null,
      session_id: sessionId || null,
    }),
    signal,
  })

  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(
      `AI 服务不可用 (HTTP ${response.status})${text ? `: ${text.slice(0, 120)}` : ''}`
    )
  }
  if (!response.body) throw new Error('当前浏览器不支持流式响应')

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  const dispatch = (block: string) => {
    let event = ''
    const dataLines: string[] = []
    for (const rawLine of block.split(/\r?\n/)) {
      const line = rawLine.trim()
      if (!line || line.startsWith(':')) continue
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
    }
    if (!event || dataLines.length === 0) return

    let payload: AgentStreamPayload = {}
    try {
      payload = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }
    handlers.onEvent?.(event as AgentStreamEvent, payload)

    if (event === 'done') {
      handlers.onDone?.(payload)
    } else if (event === 'error') {
      handlers.onError?.(payload.message || '执行失败', payload.code)
    }
  }

  try {
    for (;;) {
      const { value, done: finished } = await reader.read()
      if (finished) break
      buffer += decoder.decode(value, { stream: true })
      let idx = buffer.indexOf('\n\n')
      while (idx !== -1) {
        dispatch(buffer.slice(0, idx))
        buffer = buffer.slice(idx + 2)
        idx = buffer.indexOf('\n\n')
      }
    }
    if (buffer.trim()) dispatch(buffer)
  } finally {
    reader.releaseLock?.()
  }
}
