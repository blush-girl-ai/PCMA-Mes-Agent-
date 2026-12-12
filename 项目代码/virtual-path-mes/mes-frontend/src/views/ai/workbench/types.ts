/**
 * 多 Agent 工作台 — 共享类型定义
 *
 * 事件协议以 mes-ai-service 代码为准（src/services/agents/*、src/router/agent.py）：
 * agent_start / supervisor / dispatch / agent_step / tool_call / tool_result /
 * need_confirm / agent_result / report / done / error（`: ping` 为 SSE 注释心跳，不进入事件流）。
 * 所有字段按「旧事件可能缺字段」处理：全部可选，渲染处一律可选链。
 */
import type { AgentReport, AgentStep } from '@/api/agent'

/** 专家通道状态 */
export type LaneStatus = 'idle' | 'queued' | 'running' | 'done' | 'failed'

/** 右栏时间线条目：工具调用（tool_call→tool_result 按 call_id 配对）或子图节点（agent_step） */
export interface TimelineItem {
  kind: 'tool' | 'node'
  /** 配对键：工具为 call_id，节点为 agent-node-ts */
  id: string
  name: string
  argsSummary?: string
  status: 'running' | 'ok' | 'fail' | 'skipped'
  elapsedMs?: number
  ts?: number
  /** tool_result 的结果预览（截断），展开时查看 */
  detail?: string
  expanded?: boolean
}

/** 单个专家的动态卡片 */
export interface ExpertLane {
  agent: string
  label: string
  status: LaneStatus
  instruction?: string
  deviceCode?: string
  index?: number
  elapsedMs?: number
  iterations?: number
  /** agent_result 的结论摘要（≤500 字） */
  digest?: string
  /** 是否发出过 need_confirm（卡片上打标） */
  needConfirm?: boolean
  timeline: TimelineItem[]
}

/** supervisor 事件摘要（派发扇出徽章） */
export interface SupervisorInfo {
  phase?: 'direct' | 'route' | string
  mode?: 'none' | 'parallel' | 'sequential' | string
  agents?: string[]
  fanout?: number
  latencyMs?: number
  fallback?: boolean
}

/** need_confirm 事件的维修草稿（specialist_production._draft_from_state） */
export interface ConfirmDraft {
  device_code?: string
  fault_desc?: string
  suggestion?: string
  priority?: string
  source?: string
  [key: string]: unknown
}

export type ConfirmStatus = 'pending' | 'submitting' | 'confirmed' | 'cancelled' | 'failed'

export interface ConfirmState {
  action: string
  draft: ConfirmDraft
  status: ConfirmStatus
  /** 确认提交后的落库结果摘要（create_repair_draft 的 tool_result） */
  resultText?: string
}

/** 引用来源卡片（search_manual_text 结果 / done.steps 提取） */
export interface SourceItem {
  key: string
  title: string
  category?: string
  page?: number | null
  pages?: number[] | null
  score?: number | null
  parentId?: string | null
  parentContent?: string
  snippet?: string
  expanded?: boolean
}

/** 中栏消息 */
export interface ChatMsg {
  kind: 'user' | 'assistant' | 'confirm'
  /** markdown 原文（assistant 最终回答 / 错误信息） */
  content: string
  streaming?: boolean
  thinking?: boolean
  error?: boolean
  report?: AgentReport | null
  sources?: SourceItem[]
  confirm?: ConfirmState
  steps?: AgentStep[]
  agents?: string[]
  elapsedMs?: number
  ts: Date
  saved?: boolean
}

/** 固定的 5 专家顺序（右栏始终展示，未派发时为「待命」） */
export const AGENT_ORDER = ['production', 'device', 'quality', 'knowledge', 'drawing'] as const

export const AGENT_LABELS: Record<string, string> = {
  production: '生产专家',
  device: '设备专家',
  quality: '质量专家',
  knowledge: '知识专家',
  drawing: '图纸专家',
  general: '通用执行',
}

/** agent_step 节点名 → 中文（右栏时间线） */
export const NODE_LABELS: Record<string, string> = {
  parse: '解析任务',
  query: '数据查询环',
  collect_evidence: '采集证据',
  write_causes: '归因分析',
  verify_citations: '校验引用',
  build_report: '生成报告',
  execute_write: '执行写入',
  rewrite: '改写查询',
  retrieve: '检索文档/图片',
  rerank: '结果精排',
  expand: '父块展开',
  answer: '生成回答',
  search: '图纸检索',
  compare: '版本比对',
  trace: '缺陷追溯',
  tools: '工具执行',
  summarize: '汇总收敛',
  start: '启动',
  done: '完成',
}

export const STATUS_LABELS: Record<LaneStatus, string> = {
  idle: '待命',
  queued: '排队中',
  running: '执行中',
  done: '完成',
  failed: '失败',
}

export function makeLane(agent: string): ExpertLane {
  return {
    agent,
    label: AGENT_LABELS[agent] || agent,
    status: 'idle',
    timeline: [],
  }
}

/** 工具参数摘要（右栏时间线一行展示） */
export function summarizeArgs(args?: Record<string, unknown> | null): string {
  if (!args || typeof args !== 'object') return ''
  const parts: string[] = []
  for (const [k, v] of Object.entries(args)) {
    if (v === undefined || v === null || v === '') continue
    const s = typeof v === 'object' ? JSON.stringify(v) : String(v)
    parts.push(`${k}=${s.length > 24 ? s.slice(0, 24) + '…' : s}`)
  }
  const text = parts.join(', ')
  return text.length > 80 ? text.slice(0, 80) + '…' : text
}

/** tool_result 负载 → 预览文本（result 完整体或 truncated preview 均可） */
export function previewOfPayload(p: Record<string, any>): string {
  const r = p?.result ?? p?.preview
  if (r === undefined || r === null) return ''
  const text = typeof r === 'string' ? r : JSON.stringify(r)
  return text.length > 400 ? text.slice(0, 400) + '…' : text
}
