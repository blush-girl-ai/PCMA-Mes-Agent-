<template>
  <div class="wb-page">
    <!-- ===== 顶栏：标题 / 模型状态 / 本轮耗时 / 新会话 ===== -->
    <div class="wb-top">
      <div class="top-left">
        <div class="top-icon"><el-icon :size="20"><MagicStick /></el-icon></div>
        <div class="top-meta">
          <div class="top-title-row">
            <span class="top-title">AI 生产助理</span>
            <span class="top-badge">多 Agent 工作台</span>
            <span v-if="turnIntent" class="top-intent">{{ turnIntent }}</span>
          </div>
          <span class="top-sub">Supervisor 调度 · 生产 / 设备 / 质量 / 知识 / 图纸 五专家子图</span>
        </div>
      </div>
      <div class="top-right">
        <div class="model-chip" :class="{ degraded: modelInfo && !modelInfo.available, offline: !aiOnline }"
             :title="modelInfo ? `available=${modelInfo.available}` : '模型状态检测中'">
          <span class="mc-dot" :class="aiOnline ? 'on' : 'off'"></span>
          <el-icon :size="12"><Cpu /></el-icon>
          <template v-if="modelInfo">
            <span class="mc-text">{{ modelInfo.provider }} · {{ modelInfo.model }}</span>
            <em v-if="!modelInfo.available" class="mc-tag">规则兜底</em>
          </template>
          <span v-else class="mc-text">模型检测中…</span>
        </div>
        <div v-if="sending || lastElapsedMs > 0" class="timer-chip" :class="{ live: sending }">
          <el-icon :size="12"><Timer /></el-icon>
          <span>本轮 {{ ((sending ? elapsedNow : lastElapsedMs) / 1000).toFixed(1) }}s</span>
        </div>
        <button class="new-btn" :disabled="sending" @click="newConversation()">
          <el-icon :size="13"><Plus /></el-icon><span>新会话</span>
        </button>
      </div>
    </div>

    <div class="wb-body">
      <!-- ===== 左栏：会话列表 ===== -->
      <aside class="wb-left">
        <div class="left-head">
          <span class="left-label">会话</span>
          <span class="left-count">{{ filteredConversations.length }}</span>
        </div>
        <div class="conv-search">
          <el-icon :size="12"><Search /></el-icon>
          <input v-model="convSearch" class="conv-search-input" placeholder="搜索会话" />
        </div>
        <div class="conv-list">
          <div
            v-for="conv in filteredConversations"
            :key="conv.id"
            class="conv-item"
            :class="{ current: conv.id === currentConvId }"
            @click="selectConversation(conv.id)"
          >
            <span class="conv-icon"><el-icon :size="11"><ChatDotRound /></el-icon></span>
            <span class="conv-name">{{ conv.title || '新对话' }}</span>
            <span class="conv-time">{{ relTime(conv.updated_at) }}</span>
            <button class="conv-del" title="删除会话" @click.stop="removeConversation(conv.id)">
              <el-icon :size="11"><Close /></el-icon>
            </button>
          </div>
          <div v-if="loadingList" class="conv-note">加载中…</div>
          <div v-else-if="!filteredConversations.length" class="conv-note">
            {{ convSearch ? '无匹配会话' : '暂无会话，点击「新会话」开始' }}
          </div>
        </div>
        <div class="left-foot">
          <button class="new-conv-btn" :disabled="sending" @click="newConversation()">
            <el-icon :size="12"><Plus /></el-icon>新建会话
          </button>
        </div>
      </aside>

      <!-- ===== 中栏：对话流 ===== -->
      <main class="wb-center">
        <Transition name="banner">
          <div v-if="errorBar" class="error-bar">
            <el-icon :size="14"><WarningFilled /></el-icon>
            <span class="err-text">{{ errorBar.text }}</span>
            <button v-if="errorBar.canRetry && lastRequest" class="err-retry" @click="retryLast">
              <el-icon :size="12"><Refresh /></el-icon>重试
            </button>
            <button class="err-close" @click="errorBar = null"><el-icon :size="12"><Close /></el-icon></button>
          </div>
        </Transition>

        <div ref="chatRef" class="chat-scroll">
          <!-- 欢迎卡 -->
          <div v-if="!messages.length" class="welcome">
            <div class="welcome-icon"><el-icon :size="26"><MagicStick /></el-icon></div>
            <div class="welcome-title">多 Agent 生产助理工作台</div>
            <div class="welcome-sub">Supervisor 解析任务后并行派发给 5 个专家子图，右栏实时呈现每位专家的工具调用</div>
            <div class="welcome-prompts">
              <button v-for="q in quickPrompts" :key="q.text" class="prompt-chip" :disabled="sending" @click="send(q.text)">
                <el-icon :size="12"><component :is="q.icon" /></el-icon>{{ q.text }}
              </button>
            </div>
          </div>

          <template v-for="(msg, i) in messages" :key="i">
            <!-- 用户消息 -->
            <div v-if="msg.kind === 'user'" class="msg user">
              <div class="bubble user-bubble">{{ msg.content }}</div>
              <span class="avatar user-avatar"><el-icon :size="14"><User /></el-icon></span>
            </div>

            <!-- 确认卡 -->
            <div v-else-if="msg.kind === 'confirm'" class="msg assistant">
              <span class="avatar ai-avatar warn"><el-icon :size="14"><WarningFilled /></el-icon></span>
              <ConfirmCard
                :confirm="msg.confirm"
                @confirm="onConfirmDraft(msg)"
                @cancel="onCancelDraft(msg)"
              />
            </div>

            <!-- AI 回复 -->
            <div v-else class="msg assistant">
              <span class="avatar ai-avatar" :class="{ pulsing: msg.thinking }">
                <el-icon :size="14"><MagicStick /></el-icon>
              </span>
              <div class="bubble ai-bubble" :class="{ error: msg.error }">
                <!-- 思考中 -->
                <div v-if="msg.thinking && !msg.content" class="thinking">
                  <div class="thinking-bar"><span></span></div>
                  <span class="thinking-text">Supervisor 正在解析任务并派发专家…（右栏可查看实时动态）</span>
                </div>
                <!-- 正文 markdown -->
                <div v-if="msg.content" class="msg-text" v-html="renderMd(msg.content)" />
                <!-- 流式光标 -->
                <span v-if="msg.streaming && msg.content" class="cursor">▍</span>

                <!-- 结构化报告 -->
                <ReportCard :report="msg.report" @pick="(p: string) => send(p)" />

                <!-- 引用来源 -->
                <SourceList :sources="msg.sources" />

                <!-- 执行步骤（历史消息 / 收口后的摘要） -->
                <div v-if="msg.steps?.length" class="steps-fold">
                  <button class="steps-toggle" @click="stepsOpen[i] = !stepsOpen[i]">
                    <el-icon :size="11"><Operation /></el-icon>
                    <span>执行步骤 {{ msg.steps.length }}</span>
                    <span v-if="msg.agents?.length" class="steps-agents">{{ msg.agents.map(a => AGENT_SHORT[a] || a).join(' / ') }}</span>
                    <el-icon class="steps-chev" :class="{ rot: stepsOpen[i] }" :size="11"><ArrowRight /></el-icon>
                  </button>
                  <div v-if="stepsOpen[i]" class="steps-list">
                    <div v-for="(s, si) in msg.steps" :key="si" class="steps-item">
                      <span class="si-agent">{{ AGENT_SHORT[s.agent || ''] || '执行' }}</span>
                      <span class="si-tool">{{ s.tool }}</span>
                      <span v-if="s.elapsed_ms" class="si-ms">{{ s.elapsed_ms }}ms</span>
                      <el-icon :size="12" :class="s.result?.success ? 'si-ok' : 'si-fail'">
                        <CircleCheckFilled v-if="s.result?.success" /><CircleCloseFilled v-else />
                      </el-icon>
                    </div>
                  </div>
                </div>

                <div class="msg-foot">
                  <span>{{ fmtTime(msg.ts) }}</span>
                  <span v-if="msg.elapsedMs != null" class="foot-elapsed">耗时 {{ (msg.elapsedMs / 1000).toFixed(1) }}s</span>
                  <button v-if="msg.content" class="foot-copy" title="复制" @click="copyText(msg.content)">
                    <el-icon :size="12"><CopyDocument /></el-icon>
                  </button>
                </div>
              </div>
            </div>
          </template>
        </div>

        <!-- 输入区 -->
        <div class="chat-input-area">
          <div class="quick-bar">
            <button v-for="q in quickPrompts" :key="q.text" class="quick-btn" :disabled="sending" @click="send(q.text)">
              {{ q.short }}
            </button>
          </div>
          <div class="input-row">
            <input
              ref="inputRef"
              v-model="input"
              class="msg-input"
              :disabled="sending"
              placeholder="输入生产指令，Enter 发送 — 例如：为 DEV-004 创建维修单"
              @keydown.enter.exact.prevent="onSendClick"
            />
            <button v-if="sending" class="stop-btn" title="停止本轮" @click="stopStream">
              <el-icon :size="14"><VideoPause /></el-icon>
            </button>
            <button v-else class="send-btn" :disabled="!input.trim()" @click="onSendClick">
              <el-icon :size="16"><Promotion /></el-icon>
            </button>
          </div>
        </div>
      </main>

      <!-- ===== 右栏：专家动态 ===== -->
      <aside class="wb-right">
        <div class="right-head">
          <span class="right-label">专家动态</span>
          <span class="right-hint" :class="{ live: sending }">
            <span class="pulse-dot"></span>{{ sending ? '实时接收 SSE 事件' : '等待任务派发' }}
          </span>
        </div>
        <div class="right-scroll">
          <ExpertLanes :lanes="lanes" :supervisor="supervisor" :active="sending" />
        </div>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * AI 生产助理 — 多 Agent 工作台
 *
 * 三栏布局：左（会话列表）/ 中（对话流 + 确认卡 + 报告 + 来源）/ 右（专家动态）。
 * SSE 事件协议以 mes-ai-service 代码为准：
 *   agent_start → supervisor → dispatch → (agent_step | tool_call | tool_result | need_confirm)*
 *   → agent_result → report → done | error   （`: ping` 为注释心跳，解析层已跳过）
 * 健壮性：所有事件字段可选链读取；done 去重（orchestrator 与 router 各发一条）；
 * 流式通道不可用时自动降级 POST /run；无 LLM Key 的规则兜底路径同样完整渲染。
 */
import { ref, reactive, computed, onMounted, onUnmounted, nextTick, markRaw } from 'vue'
import type { Component } from 'vue'
import { marked } from 'marked'
import { ElMessage } from 'element-plus'
import {
  MagicStick, Cpu, Timer, Plus, Search, Close, ChatDotRound, WarningFilled, Refresh,
  User, Operation, ArrowRight, CircleCheckFilled, CircleCloseFilled, CopyDocument,
  Promotion, VideoPause, Monitor, Notebook, Document as DocIcon, TrendCharts, EditPen,
} from '@element-plus/icons-vue'
import request from '@/api'
import {
  listConversations, createConversation, getConversation, deleteConversation,
  addConversationMessage, runAgent,
  type AgentResponse, type AgentStep, type AgentReport, type ConversationListItem,
} from '@/api/agent'
import { streamAgent, type AgentStreamEvent, type AgentStreamPayload } from '@/api/agentStream'
import { notifyDataChanged, TOOL_DATA_DOMAIN, type DataDomain } from '@/utils/events'
import { useUserStore } from '@/stores/user'
import ExpertLanes from './workbench/ExpertLanes.vue'
import ConfirmCard from './workbench/ConfirmCard.vue'
import ReportCard from './workbench/ReportCard.vue'
import SourceList from './workbench/SourceList.vue'
import {
  AGENT_ORDER, makeLane, summarizeArgs, previewOfPayload,
  type ChatMsg, type ExpertLane, type SupervisorInfo, type ConfirmDraft, type ConfirmState, type SourceItem,
} from './workbench/types'

marked.setOptions({ breaks: true, gfm: true })

const AI_BASE_URL = import.meta.env.VITE_AI_SERVICE_URL || '/ai'

const AGENT_SHORT: Record<string, string> = {
  production: '生产', device: '设备', quality: '质量', knowledge: '知识', drawing: '图纸', general: '执行',
}

const userStore = useUserStore()
const userId = computed(() => userStore.userInfo?.username || 'default')

// ---------------- 会话 ----------------
const conversations = ref<ConversationListItem[]>([])
const currentConvId = ref<string | null>(null)
const convSearch = ref('')
const loadingList = ref(false)
/** LangGraph thread_id：优先用 done 回传的 session_id，否则用会话 id */
const threadId = ref<string | null>(null)

const filteredConversations = computed(() => {
  const kw = convSearch.value.trim().toLowerCase()
  if (!kw) return conversations.value
  return conversations.value.filter(c => (c.title || '').toLowerCase().includes(kw))
})

// ---------------- 对话流 ----------------
const messages = ref<ChatMsg[]>([])
const stepsOpen = reactive<Record<number, boolean>>({})
const input = ref('')
const inputRef = ref<HTMLInputElement | null>(null)
const chatRef = ref<HTMLElement | null>(null)
const sending = ref(false)
const errorBar = ref<{ text: string; canRetry: boolean } | null>(null)

// ---------------- 顶部状态 ----------------
const aiOnline = ref(true)
const modelInfo = ref<{ available: boolean; model: string; provider: string } | null>(null)
const elapsedNow = ref(0)
const lastElapsedMs = ref(0)
const turnIntent = ref('')
let timerHandle: ReturnType<typeof setInterval> | null = null
let offlinePoll: ReturnType<typeof setInterval> | null = null

// ---------------- 右栏专家动态 ----------------
const lanes = reactive<Record<string, ExpertLane>>({})
const supervisor = ref<SupervisorInfo | null>(null)
/** 最近一次 need_confirm 的确认状态（跨轮引用：确认重发后回填结果） */
let activeConfirm: ConfirmState | null = null
let confirmOriginText = ''
let lastUserText = ''
let lastRequest: { text: string; history: { role: string; content: string }[]; context: any } | null = null
let eventCount = 0
let finalized = false
let sawError = false
let abortCtrl: AbortController | null = null
/** 用户消息持久化 Promise：assistant 消息落库前先等它完成，保证会话内消息顺序 */
let pendingUserSave: Promise<unknown> | null = null

// ---------------- 快捷指令 ----------------
const quickPrompts: { text: string; short: string; icon: Component }[] = [
  { text: '全厂设备健康度怎么样？帮我标注异常设备', short: '健康总览', icon: markRaw(Monitor) },
  { text: 'DEV-004 最近温度告警频繁，请采集证据诊断根因并给出处置建议', short: '异常诊断', icon: markRaw(TrendCharts) },
  { text: '为 DEV-004 创建维修单：回流焊炉温异常，需要紧急处理', short: '维修草稿(确认门控)', icon: markRaw(EditPen) },
  { text: '回流焊连锡超标怎么处理？请给出手册依据和页码', short: '手册检索', icon: markRaw(Notebook) },
  { text: '最近一批单板出现连锡不良，请追因到工单和批次', short: '质量追溯', icon: markRaw(DocIcon) },
]

// ================================================================ 基础工具

function scrollBottom(force = true) {
  nextTick(() => {
    const el = chatRef.value
    if (!el) return
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 140
    if (force || nearBottom) el.scrollTo({ top: el.scrollHeight, behavior: force ? 'smooth' : 'auto' })
  })
}

const mdCache = new Map<string, string>()
function renderMd(text: string): string {
  if (!text) return ''
  const hit = mdCache.get(text)
  if (hit) return hit
  let html = marked.parse(text) as string
  html = html.replace(/DEV-[\w-]+/g, m =>
    `<a class="device-link" href="/device?device=${m}" title="查看 ${m} 设备详情">🔗 ${m}</a>`)
  if (mdCache.size > 200) mdCache.clear()
  mdCache.set(text, html)
  return html
}

function fmtTime(d: Date): string {
  return (d instanceof Date ? d : new Date(d)).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

function relTime(iso: string): string {
  const d = new Date(iso), n = new Date()
  const diff = n.getTime() - d.getTime()
  if (diff < 60_000) return '刚刚'
  if (diff < 3600_000) return Math.floor(diff / 60_000) + 'm'
  if (diff < 86400_000) return Math.floor(diff / 3600_000) + 'h'
  return d.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('复制失败')
  }
}

function startTimer() {
  const startedAt = Date.now()
  elapsedNow.value = 0
  stopTimer()
  timerHandle = setInterval(() => { elapsedNow.value = Date.now() - startedAt }, 200)
}
function stopTimer() {
  if (timerHandle) { clearInterval(timerHandle); timerHandle = null }
  lastElapsedMs.value = elapsedNow.value
}

// ================================================================ 会话 CRUD

async function ensureUser() {
  if (!userStore.userInfo && userStore.token) {
    try { await userStore.getUserInfo() } catch { /* 回退 default */ }
  }
}

async function loadConversations() {
  loadingList.value = true
  try {
    await ensureUser()
    conversations.value = await listConversations(userId.value)
  } catch { /* 静默：服务未启动时左栏为空 */ } finally {
    loadingList.value = false
  }
}

async function newConversation(): Promise<boolean> {
  if (sending.value) return false
  try {
    await ensureUser()
    const conv = await createConversation(userId.value, '新对话')
    conversations.value = [conv, ...conversations.value.filter(c => c.id !== conv.id)]
    currentConvId.value = conv.id
    threadId.value = null
    messages.value = []
    resetTurn()
    aiOnline.value = true
    errorBar.value = null
    nextTick(() => inputRef.value?.focus())
    return true
  } catch (e: any) {
    aiOnline.value = false
    startOfflinePoll()
    errorBar.value = { text: e?.message || 'AI 服务不可用，请确认 mes-ai-service 已启动', canRetry: false }
    return false
  }
}

async function selectConversation(id: string) {
  if (id === currentConvId.value || sending.value) return
  currentConvId.value = id
  threadId.value = null
  messages.value = []
  resetTurn()
  errorBar.value = null
  try {
    const detail = await getConversation(id)
    messages.value = (detail?.messages || []).map((m): ChatMsg => ({
      kind: m.role === 'user' ? 'user' : 'assistant',
      content: m.content || '',
      steps: m.steps || [],
      ts: new Date(m.created_at),
      saved: true,
    }))
  } catch { /* 保持空列表 */ }
  scrollBottom(false)
}

async function removeConversation(id: string) {
  try {
    await deleteConversation(id)
    conversations.value = conversations.value.filter(c => c.id !== id)
    if (currentConvId.value === id) {
      currentConvId.value = null
      threadId.value = null
      messages.value = []
      resetTurn()
    }
  } catch { /* 静默 */ }
}

// ================================================================ 模型状态

async function loadModelInfo() {
  try {
    const res: any = await request.get(`${AI_BASE_URL}/api/v1/llm/info`, { timeout: 5000 })
    modelInfo.value = {
      available: !!res?.available,
      model: String(res?.model || '未知模型'),
      provider: String(res?.provider || '未配置'),
    }
    aiOnline.value = true
    stopOfflinePoll()
  } catch {
    aiOnline.value = false
    startOfflinePoll()
  }
}

function startOfflinePoll() {
  if (offlinePoll) return
  offlinePoll = setInterval(() => { if (!aiOnline.value) loadModelInfo() }, 5000)
}
function stopOfflinePoll() {
  if (offlinePoll) { clearInterval(offlinePoll); offlinePoll = null }
}

// ================================================================ 专家通道

function resetTurn() {
  for (const k of Object.keys(lanes)) delete lanes[k]
  for (const a of AGENT_ORDER) lanes[a] = makeLane(a)
  lanes['general'] = makeLane('general')
  supervisor.value = null
  turnIntent.value = ''
}

function laneFor(agent?: string | null): ExpertLane {
  const key = agent || 'general'
  if (!lanes[key]) lanes[key] = makeLane(key)
  return lanes[key]
}

// ================================================================ 来源提取

function sourcesFromResults(results: any): SourceItem[] {
  const out: SourceItem[] = []
  for (const r of Array.isArray(results) ? results : []) {
    if (!r || typeof r !== 'object') continue
    out.push({
      key: String(r.parent_id || r.id || `${r.title}-${r.page}-${out.length}`),
      title: String(r.title || '未命名文档'),
      category: r.category ? String(r.category) : undefined,
      page: r.page ?? null,
      pages: Array.isArray(r.pages) ? r.pages : null,
      score: typeof r.score === 'number' ? r.score : null,
      parentId: r.parent_id ? String(r.parent_id) : null,
      parentContent: r.parent_content ? String(r.parent_content) : '',
      snippet: r.content ? String(r.content) : '',
      expanded: false,
    })
  }
  return out
}

function sourcesFromSteps(steps?: AgentStep[] | null): SourceItem[] {
  const out: SourceItem[] = []
  for (const s of steps || []) {
    if (s?.tool !== 'search_manual_text') continue
    const results = (s?.result as any)?.results
    if (Array.isArray(results)) out.push(...sourcesFromResults(results))
  }
  return out
}

function mergeSources(old: SourceItem[] | undefined, add: SourceItem[]): SourceItem[] {
  const map = new Map<string, SourceItem>()
  for (const s of [...(old || []), ...add]) {
    const prev = map.get(s.key)
    // 后到的更完整（父块内容）则覆盖
    if (!prev || (!prev.parentContent && s.parentContent)) map.set(s.key, s)
  }
  return [...map.values()].slice(0, 12)
}

// ================================================================ SSE 事件处理

function handleEvent(ev: AgentStreamEvent, p: AgentStreamPayload | null | undefined, ph: ChatMsg) {
  eventCount++
  const d: any = p || {}
  try {
    switch (ev) {
      case 'agent_start':
        resetTurn()
        turnIntent.value = String(d.intent_label || d.intent || '')
        break

      case 'supervisor':
        supervisor.value = {
          phase: d.phase,
          mode: d.mode,
          agents: Array.isArray(d.agents) ? d.agents : [],
          fanout: Array.isArray(d.agents) ? d.agents.length : 0,
          latencyMs: d.latency_ms != null ? Number(d.latency_ms) : undefined,
          fallback: !!d.fallback,
        }
        break

      case 'dispatch': {
        const tasks: any[] = Array.isArray(d.tasks) ? d.tasks : []
        tasks.forEach((t, i) => {
          const lane = laneFor(t?.agent)
          lane.instruction = String(t?.instruction || '')
          lane.deviceCode = String(t?.device_code || '')
          lane.index = t?.index ?? i
          if (lane.status === 'idle') lane.status = 'queued'
        })
        if (!supervisor.value && tasks.length) {
          supervisor.value = {
            phase: 'route',
            mode: d.mode,
            agents: tasks.map(t => String(t?.agent || '')).filter(Boolean),
            fanout: tasks.length,
          }
        }
        break
      }

      case 'agent_step': {
        const lane = laneFor(d.agent)
        const node = String(d.node || '')
        if (node === 'start') {
          if (d.phase === 'start') lane.status = 'running'
          else if (d.ok === false) lane.status = 'failed'
        } else if (node === 'done') {
          lane.status = d.ok === false ? 'failed' : 'done'
          if (d.elapsed_ms != null) lane.elapsedMs = Number(d.elapsed_ms)
          if (d.iterations != null) lane.iterations = Number(d.iterations)
        } else {
          lane.timeline.push({
            kind: 'node',
            id: `node-${lane.agent}-${node}-${d.ts || lane.timeline.length}`,
            name: node,
            status: d.ok === false ? 'fail' : 'ok',
            elapsedMs: d.elapsed_ms != null ? Number(d.elapsed_ms) : undefined,
            ts: d.ts,
          })
        }
        if (lane.status === 'idle') lane.status = 'running'
        break
      }

      case 'tool_call': {
        const lane = laneFor(d.agent)
        if (lane.status === 'idle' || lane.status === 'queued') lane.status = 'running'
        lane.timeline.push({
          kind: 'tool',
          id: String(d.call_id || `tc-${lane.agent}-${d.tool}-${d.step}-${d.ts || lane.timeline.length}`),
          name: String(d.tool || '工具'),
          argsSummary: summarizeArgs(d.args),
          status: 'running',
          ts: d.ts,
        })
        break
      }

      case 'tool_result': {
        const lane = laneFor(d.agent)
        const callId = String(d.call_id || '')
        const toolName = String(d.tool || '')
        let item = callId ? lane.timeline.find(t => t.id === callId) : undefined
        if (!item) {
          // 同通道内最近一个运行中的同名工具（call_id 缺失/不一致时的兜底配对）
          item = [...lane.timeline].reverse()
            .find(t => t.kind === 'tool' && t.status === 'running' && (!toolName || t.name === toolName))
        }
        if (!item) {
          // 跨通道搜索（降级路径 agent 为空串时 tool_call 可能落在 general）
          for (const l of Object.values(lanes)) {
            const found = [...l.timeline].reverse()
              .find(t => t.kind === 'tool' && t.status === 'running' && (!toolName || t.name === toolName))
            if (found) { item = found; break }
          }
        }
        const status = d.success ? 'ok' : (d.skipped ? 'skipped' : 'fail')
        const elapsed = d.elapsed_ms != null ? Number(d.elapsed_ms) : undefined
        const detail = previewOfPayload(d)
        if (item) {
          item.status = status
          if (elapsed != null) item.elapsedMs = elapsed
          if (detail) item.detail = detail
        } else {
          lane.timeline.push({
            kind: 'tool',
            id: callId || `tr-${lane.agent}-${toolName}-${d.ts || lane.timeline.length}`,
            name: toolName || '工具',
            status, elapsedMs: elapsed, detail, ts: d.ts,
          })
        }
        // 知识检索命中 → 实时更新中栏来源卡片
        if (toolName === 'search_manual_text') {
          const srcs = sourcesFromResults(d.result?.results)
          if (srcs.length) ph.sources = mergeSources(ph.sources, srcs)
        }
        // 维修草稿落库结果 → 回填确认卡
        if (toolName === 'create_repair_draft' && activeConfirm) {
          const r: any = d.result ?? null
          if (d.success) {
            activeConfirm.status = 'confirmed'
            const draftId = r?.draft_id || r?.id || r?.repair_id || 'Redis 草稿'
            activeConfirm.resultText = `维修草稿已保存（${draftId}）${r?.message ? '：' + r.message : ''}。请在维修工单流程中人工提交，AI 不直写业务表。`
          } else if (!d.skipped) {
            activeConfirm.status = 'failed'
            activeConfirm.resultText = String(r?.error || '草稿保存失败')
          }
        }
        break
      }

      case 'need_confirm': {
        laneFor(d.agent).needConfirm = true
        const confirmState: ConfirmState = {
          action: String(d.action || 'create_repair_draft'),
          draft: (d.draft || {}) as ConfirmDraft,
          status: 'pending',
        }
        messages.value.push({ kind: 'confirm', content: '', ts: new Date(), confirm: confirmState })
        activeConfirm = confirmState
        confirmOriginText = lastUserText
        break
      }

      case 'agent_result': {
        const lane = laneFor(d.agent)
        if (d.content) lane.digest = String(d.content)
        lane.status = d.ok === false ? 'failed' : (lane.status === 'failed' ? 'failed' : 'done')
        break
      }

      case 'report': {
        const rep = d as AgentReport
        if (rep?.summary || rep?.key_points?.length || rep?.tables?.length ||
            rep?.recommendations?.length || rep?.follow_ups?.length) {
          ph.report = rep
        }
        break
      }

      case 'token':
      case 'delta': {
        // 后端当前不发射 token 级事件（最终文本随 done 下发）；协议预留，来了就增量渲染
        const piece = String(d.delta ?? d.token ?? d.content ?? '')
        if (piece) {
          ph.content += piece
          ph.thinking = false
          ph.streaming = true
        }
        break
      }

      default:
        break
    }
  } catch (e) {
    // 单个事件渲染失败不能中断整条流（旧版本事件缺字段等场景）
    console.warn('[ai-workbench] 事件处理失败:', ev, e)
  }
  scrollBottom(false)
}

// ================================================================ 收口 / 错误

function finalizeDone(res: AgentResponse | null, ph: ChatMsg) {
  if (!res || finalized) return
  finalized = true
  ph.streaming = false
  ph.thinking = false
  ph.error = !res.success
  ph.content = res.success ? (res.content || '已完成') : ('执行失败：' + (res.content || '未知错误'))
  if (res.report) ph.report = res.report
  ph.steps = res.steps || []
  ph.agents = res.agents || []
  ph.elapsedMs = elapsedNow.value
  if (res.session_id) threadId.value = res.session_id

  const srcs = sourcesFromSteps(res.steps)
  if (srcs.length) ph.sources = mergeSources(ph.sources, srcs)

  // 确认卡收尾（tool_result 未回填时按整体结果判定）
  if (activeConfirm && activeConfirm.status === 'submitting') {
    const draftStep = (res.steps || []).find(s => s.tool === 'create_repair_draft')
    const r: any = draftStep?.result || null
    if (draftStep && r?.success) {
      activeConfirm.status = 'confirmed'
      activeConfirm.resultText = activeConfirm.resultText ||
        `维修草稿已保存（${r?.draft_id || r?.id || 'Redis 草稿'}），请在维修工单流程中人工提交。`
    } else if (draftStep) {
      activeConfirm.status = 'failed'
      activeConfirm.resultText = String(r?.error || '草稿保存失败')
    } else {
      activeConfirm.status = res.success ? 'confirmed' : 'failed'
    }
  }
  if (activeConfirm && activeConfirm.status !== 'pending') activeConfirm = null

  // AI 写入型工具成功 → 广播数据变更（相关页面自动刷新，与旧实现一致）
  try {
    const changed = new Set<DataDomain>()
    for (const s of res.steps || []) {
      if (!s?.result?.success) continue
      const domain = TOOL_DATA_DOMAIN[s.tool]
      if (domain) changed.add(domain)
    }
    changed.forEach(dm => notifyDataChanged(dm, { source: 'ai' }))
  } catch { /* 广播失败不影响展示 */ }

  persistAssistant(ph)
  loadConversations()
}

function onStreamError(message: string, code?: string, ph?: ChatMsg) {
  sawError = true
  const text = code === 'llm_unavailable'
    ? `${message || '大模型服务暂不可用'}（服务在线，配置 API Key 后启用 LLM 编排）`
    : (message || '执行失败')
  errorBar.value = { text, canRetry: true }
  if (ph && !finalized) {
    ph.streaming = false
    ph.thinking = false
    ph.error = true
    if (!ph.content) ph.content = message || '执行失败'
  }
}

async function persistAssistant(ph: ChatMsg) {
  const convId = currentConvId.value
  if (!convId || ph.saved || !ph.content) return
  try {
    if (pendingUserSave) await pendingUserSave
    await addConversationMessage(convId, 'assistant', ph.content, (ph.steps || []) as AgentStep[])
    ph.saved = true
  } catch { /* 静默：持久化失败不影响展示 */ }
}

// ================================================================ 发送

async function send(text: string, opts: { confirmed?: boolean; skipUser?: boolean } = {}): Promise<boolean> {
  const t = (text || '').trim()
  if (!t || sending.value) return false

  // 确保会话存在
  if (!currentConvId.value) {
    const ok = await newConversation()
    if (!ok) return false
  }
  const convId = currentConvId.value!
  errorBar.value = null

  // 历史（仅已收口的 user/assistant 消息，排除本轮）
  const history = messages.value
    .filter(m => (m.kind === 'user' || m.kind === 'assistant') && m.content && !m.streaming && !m.error)
    .slice(-10)
    .map(m => ({ role: m.kind as 'user' | 'assistant', content: m.content }))

  if (!opts.skipUser) {
    const autoTitle = messages.value.filter(m => m.kind !== 'confirm').length === 0
    const um: ChatMsg = { kind: 'user', content: t, ts: new Date(), saved: false }
    messages.value.push(um)
    pendingUserSave = addConversationMessage(convId, 'user', t, undefined, autoTitle)
      .then(() => { um.saved = true })
      .catch(() => { /* 静默 */ })
    lastUserText = t
  } else {
    pendingUserSave = null
  }

  resetTurn()
  sending.value = true
  sawError = false
  finalized = false
  eventCount = 0
  startTimer()
  scrollBottom()

  const ph: ChatMsg = { kind: 'assistant', content: '', streaming: true, thinking: true, ts: new Date() }
  messages.value.push(ph)

  const context = opts.confirmed ? { confirmed: true } : null
  lastRequest = { text: t, history, context }
  abortCtrl = new AbortController()

  const sid = threadId.value || convId
  try {
    const res = await streamAgent(t, history, context, sid, {
      onEvent: (ev, p) => handleEvent(ev, p, ph),
      onDone: r => finalizeDone(r, ph),
      onError: (m, code) => onStreamError(m, code, ph),
    }, abortCtrl.signal)

    if (!res && !finalized) {
      if (sawError) {
        /* error 帧已处理，不再叠加断流提示 */
      } else if (eventCount === 0) {
        await fallbackRun(t, history, context, sid, ph)
      } else {
        onStreamError('连接中断：未收到最终结果（SSE 流提前结束），可点击重试', 'stream_broken', ph)
      }
    }
  } catch (e: any) {
    if (abortCtrl?.signal.aborted) {
      ph.streaming = false
      ph.thinking = false
      if (!ph.content) { ph.content = '_已停止本轮执行_'; ph.error = true }
    } else if (eventCount === 0) {
      // 流式通道不可用（501 multi_agent 关闭 / 代理故障）→ 降级一次性 /run
      await fallbackRun(t, history, context, sid, ph)
    } else {
      onStreamError(e?.message || '连接中断', 'network', ph)
    }
  } finally {
    sending.value = false
    stopTimer()
    ph.streaming = false
    if (ph.thinking && !ph.content) {
      ph.thinking = false
      if (!ph.error) ph.content = '（本轮未取得回答，请重试或检查 AI 服务）'
    }
    if (!ph.saved && !finalized && ph.content && !ph.error) persistAssistant(ph)
    scrollBottom()
    nextTick(() => inputRef.value?.focus())
  }
  return finalized
}

/** 流式不可用时的一次性降级调用 */
async function fallbackRun(
  text: string,
  history: { role: string; content: string }[],
  context: any,
  sid: string,
  ph: ChatMsg,
) {
  try {
    const r = await runAgent(text, history, context, sid)
    finalizeDone(r, ph)
  } catch (e2: any) {
    aiOnline.value = false
    startOfflinePoll()
    onStreamError(e2?.message || 'AI 服务未连接，请确认 mes-ai-service 已启动', 'offline', ph)
  }
}

async function retryLast() {
  if (!lastRequest || sending.value) return
  const { text, context } = lastRequest
  errorBar.value = null
  // 重试不重复插入用户气泡
  await send(text, { confirmed: !!context?.confirmed, skipUser: true })
}

function onSendClick() {
  const t = input.value.trim()
  if (!t || sending.value) return
  input.value = ''
  send(t)
}

function stopStream() {
  abortCtrl?.abort()
}

// ================================================================ 确认卡

async function onConfirmDraft(msg: ChatMsg) {
  const c = msg.confirm
  if (!c || c.status !== 'pending') return
  c.status = 'submitting'
  activeConfirm = c
  const draftText = `为 ${c.draft?.device_code || '该设备'} 创建维修单：${c.draft?.fault_desc || ''}`
  const text = confirmOriginText || lastRequest?.text || draftText
  const ok = await send(text, { confirmed: true, skipUser: true })
  if (c.status === 'submitting') {
    c.status = ok ? 'confirmed' : 'failed'
    c.resultText = c.resultText || (ok ? '确认请求已执行，详情见下方回复' : '提交未完成，请重试')
  }
  if (activeConfirm === c) activeConfirm = null
}

function onCancelDraft(msg: ChatMsg) {
  if (msg.confirm && msg.confirm.status === 'pending') {
    msg.confirm.status = 'cancelled'
    if (activeConfirm === msg.confirm) activeConfirm = null
  }
}

// ================================================================ 生命周期

onMounted(() => {
  resetTurn()
  loadConversations()
  loadModelInfo()
  nextTick(() => inputRef.value?.focus())
})

onUnmounted(() => {
  stopTimer()
  stopOfflinePoll()
  abortCtrl?.abort()
})
</script>

<style scoped>
.wb-page { display: flex; flex-direction: column; height: 100%; min-height: 0; background: var(--bg-app, #0a0a0f); }

/* ===== 顶栏 ===== */
.wb-top {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  padding: 12px 18px; flex-shrink: 0;
  background:
    radial-gradient(500px 80px at 10% 0%, rgba(6, 182, 212, 0.12), transparent 70%),
    radial-gradient(400px 70px at 90% 0%, rgba(59, 130, 246, 0.1), transparent 70%),
    var(--bg-card, #12121a);
  border-bottom: 1px solid var(--border-color, #252530);
}
.top-left { display: flex; align-items: center; gap: 12px; min-width: 0; }
.top-icon {
  width: 40px; height: 40px; border-radius: 12px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center; color: #fff;
  background: linear-gradient(135deg, #06b6d4, #3b82f6);
  box-shadow: 0 4px 14px rgba(6, 182, 212, 0.35);
}
.top-meta { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.top-title-row { display: flex; align-items: center; gap: 8px; }
.top-title { font-size: 15px; font-weight: 700; color: var(--text-primary, #f0f0f5); }
.top-badge {
  font-size: 10px; padding: 2px 8px; border-radius: 999px; font-weight: 600;
  background: var(--info-light, rgba(6, 182, 212, 0.15)); color: var(--info, #06b6d4);
  border: 1px solid rgba(6, 182, 212, 0.3);
}
.top-intent {
  font-size: 10px; padding: 2px 8px; border-radius: 999px;
  background: var(--bg-hover, #1a1a28); color: var(--text-secondary, #a0a0b0);
  border: 1px solid var(--border-color, #252530);
  max-width: 160px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.top-sub { font-size: 11px; color: var(--text-muted, #505060); }
.top-right { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }

.model-chip {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 12px; border-radius: 999px; font-size: 11px;
  background: var(--bg-hover, #1a1a28); border: 1px solid var(--border-color, #252530);
  color: var(--text-secondary, #a0a0b0); max-width: 300px;
}
.model-chip .mc-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.model-chip .mc-tag {
  font-style: normal; font-size: 9px; font-weight: 700; padding: 1px 6px; border-radius: 4px;
  background: var(--warning-light, rgba(245, 158, 11, 0.15)); color: var(--warning, #f59e0b);
}
.model-chip.degraded { border-color: rgba(245, 158, 11, 0.4); }
.model-chip.offline { border-color: rgba(239, 68, 68, 0.4); color: var(--text-muted, #505060); }
.mc-dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
.mc-dot.on { background: var(--success, #10b981); box-shadow: 0 0 7px rgba(16, 185, 129, 0.6); }
.mc-dot.off { background: var(--danger, #ef4444); }

.timer-chip {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 6px 11px; border-radius: 999px; font-size: 11px;
  background: var(--bg-hover, #1a1a28); border: 1px solid var(--border-color, #252530);
  color: var(--text-secondary, #a0a0b0); font-variant-numeric: tabular-nums;
}
.timer-chip.live { border-color: rgba(6, 182, 212, 0.45); color: var(--info, #06b6d4); }

.new-btn {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 8px 16px; border: none; border-radius: 9px; cursor: pointer;
  background: linear-gradient(135deg, #06b6d4, #0e7490); color: #fff;
  font-size: 12px; font-weight: 600; font-family: inherit; transition: all 0.2s ease;
  box-shadow: 0 3px 12px rgba(6, 182, 212, 0.3);
}
.new-btn:hover { transform: translateY(-1px); box-shadow: 0 5px 16px rgba(6, 182, 212, 0.45); }
.new-btn:disabled { opacity: 0.45; cursor: not-allowed; transform: none; }

/* ===== 三栏主体 ===== */
.wb-body { display: flex; flex: 1; min-height: 0; }

/* ===== 左栏 ===== */
.wb-left {
  width: 224px; flex-shrink: 0; display: flex; flex-direction: column;
  background: var(--bg-sidebar, #0d0d12); border-right: 1px solid var(--border-color, #252530);
}
.left-head {
  display: flex; align-items: center; justify-content: space-between;
  padding: 13px 14px 8px;
}
.left-label {
  font-size: 10px; font-weight: 700; color: var(--text-muted, #505060);
  text-transform: uppercase; letter-spacing: 0.8px;
}
.left-count {
  font-size: 10px; padding: 1px 7px; border-radius: 999px; font-weight: 600;
  background: var(--info-light, rgba(6, 182, 212, 0.15)); color: var(--info, #06b6d4);
}
.conv-search {
  display: flex; align-items: center; gap: 6px; margin: 0 10px 8px;
  padding: 6px 9px; border-radius: 7px; color: var(--text-muted, #505060);
  background: var(--bg-input, #1a1a24); border: 1px solid var(--border-color, #252530);
}
.conv-search:focus-within { border-color: var(--info, #06b6d4); }
.conv-search-input {
  flex: 1; background: transparent; border: none; outline: none; min-width: 0;
  color: var(--text-primary, #f0f0f5); font-size: 11px; font-family: inherit;
}
.conv-search-input::placeholder { color: var(--text-muted, #505060); }
.conv-list { flex: 1; overflow-y: auto; padding: 0 8px; display: flex; flex-direction: column; gap: 2px; }
.conv-item {
  display: flex; align-items: center; gap: 7px; padding: 8px 9px;
  border-radius: 7px; cursor: pointer; transition: all 0.12s ease; position: relative;
}
.conv-item:hover { background: var(--bg-hover, #1a1a28); }
.conv-item.current {
  background: var(--info-light, rgba(6, 182, 212, 0.1));
  border-left: 2px solid var(--info, #06b6d4); border-radius: 4px 7px 7px 4px; padding-left: 8px;
}
.conv-item.current .conv-name { color: var(--info, #06b6d4); font-weight: 600; }
.conv-icon {
  width: 19px; height: 19px; border-radius: 5px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--bg-hover, #1a1a28); color: var(--text-muted, #505060);
}
.conv-item.current .conv-icon { background: rgba(6, 182, 212, 0.15); color: var(--info, #06b6d4); }
.conv-name {
  font-size: 12px; color: var(--text-primary, #f0f0f5); flex: 1; min-width: 0;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.conv-time { font-size: 9.5px; color: var(--text-muted, #505060); flex-shrink: 0; }
.conv-del {
  width: 18px; height: 18px; border-radius: 4px; border: none; padding: 0; cursor: pointer;
  display: none; align-items: center; justify-content: center; flex-shrink: 0;
  background: transparent; color: var(--text-muted, #505060);
}
.conv-del:hover { background: rgba(239, 68, 68, 0.15); color: var(--danger, #ef4444); }
.conv-item:hover .conv-del, .conv-item.current .conv-del { display: inline-flex; }
.conv-note { font-size: 11px; color: var(--text-muted, #505060); padding: 18px 8px; text-align: center; line-height: 1.7; }
.left-foot { padding: 10px; border-top: 1px solid var(--border-color, #252530); }
.new-conv-btn {
  width: 100%; padding: 8px 0; border-radius: 8px; cursor: pointer; font-family: inherit;
  border: 1px dashed var(--border-color, #252530); background: transparent;
  color: var(--text-secondary, #a0a0b0); font-size: 12px;
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  transition: all 0.15s ease;
}
.new-conv-btn:hover { border-color: var(--info, #06b6d4); color: var(--info, #06b6d4); background: rgba(6, 182, 212, 0.06); }
.new-conv-btn:disabled { opacity: 0.45; cursor: not-allowed; }

/* ===== 中栏 ===== */
.wb-center { flex: 1; min-width: 0; display: flex; flex-direction: column; background: var(--bg-app, #0a0a0f); }

.error-bar {
  display: flex; align-items: center; gap: 8px; flex-shrink: 0;
  padding: 9px 16px; font-size: 12px; color: var(--danger, #ef4444);
  background: linear-gradient(90deg, rgba(239, 68, 68, 0.12), rgba(245, 158, 11, 0.06));
  border-bottom: 1px solid rgba(239, 68, 68, 0.2);
}
.error-bar .err-text { flex: 1; min-width: 0; line-height: 1.5; }
.err-retry {
  display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0;
  padding: 3px 10px; border-radius: 5px; cursor: pointer; font-size: 11px; font-family: inherit;
  border: 1px solid rgba(239, 68, 68, 0.35); background: transparent; color: var(--danger, #ef4444);
}
.err-retry:hover { background: rgba(239, 68, 68, 0.14); }
.err-close {
  width: 22px; height: 22px; border: none; border-radius: 5px; cursor: pointer; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
  background: transparent; color: var(--text-muted, #505060);
}
.err-close:hover { color: var(--text-primary, #f0f0f5); }
.banner-enter-active, .banner-leave-active { transition: all 0.25s ease; }
.banner-enter-from, .banner-leave-to { opacity: 0; transform: translateY(-6px); }

.chat-scroll {
  flex: 1; min-height: 0; overflow-y: auto;
  padding: 20px 26px; display: flex; flex-direction: column; gap: 16px;
}

/* 欢迎卡 */
.welcome {
  margin: auto; max-width: 560px; text-align: center;
  padding: 34px 30px; border-radius: var(--radius-lg, 14px);
  background: var(--bg-card, #12121a); border: 1px solid var(--border-color, #252530);
}
.welcome-icon {
  width: 54px; height: 54px; margin: 0 auto 14px; border-radius: 16px; color: #fff;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, #06b6d4, #3b82f6);
  box-shadow: 0 6px 20px rgba(6, 182, 212, 0.35);
}
.welcome-title { font-size: 16px; font-weight: 700; color: var(--text-primary, #f0f0f5); }
.welcome-sub { font-size: 12px; color: var(--text-muted, #505060); margin-top: 7px; line-height: 1.7; }
.welcome-prompts { display: flex; flex-direction: column; gap: 7px; margin-top: 18px; text-align: left; }
.prompt-chip {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 9px 13px; border-radius: 9px; cursor: pointer; font-family: inherit;
  border: 1px solid var(--border-color, #252530); background: var(--bg-hover, #1a1a28);
  color: var(--text-secondary, #a0a0b0); font-size: 12px; transition: all 0.15s ease;
}
.prompt-chip:hover:not(:disabled) { border-color: rgba(6, 182, 212, 0.5); color: var(--info, #06b6d4); transform: translateX(2px); }
.prompt-chip:disabled { opacity: 0.5; cursor: not-allowed; }
.prompt-chip .el-icon { color: var(--info, #06b6d4); flex-shrink: 0; }

/* 消息 */
.msg { display: flex; gap: 10px; max-width: 92%; animation: msgIn 0.3s ease; }
.msg.user { align-self: flex-end; }
.msg.assistant { align-self: flex-start; }
@keyframes msgIn { from { opacity: 0; transform: translateY(10px); } }
.avatar {
  width: 30px; height: 30px; border-radius: 50%; flex-shrink: 0; margin-top: 2px;
  display: flex; align-items: center; justify-content: center;
}
.ai-avatar {
  background: linear-gradient(135deg, rgba(6, 182, 212, 0.22), rgba(59, 130, 246, 0.18));
  color: var(--info, #06b6d4); box-shadow: 0 0 0 1px rgba(6, 182, 212, 0.25);
}
.ai-avatar.warn {
  background: var(--warning-light, rgba(245, 158, 11, 0.15));
  color: var(--warning, #f59e0b); box-shadow: 0 0 0 1px rgba(245, 158, 11, 0.3);
}
.ai-avatar.pulsing { animation: avatarPulse 1.6s ease-in-out infinite; }
@keyframes avatarPulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(6, 182, 212, 0.35); }
  50% { box-shadow: 0 0 0 7px rgba(6, 182, 212, 0); }
}
.user-avatar { background: var(--success-light, rgba(16, 185, 129, 0.15)); color: var(--success, #10b981); }
.bubble {
  padding: 11px 15px; border-radius: var(--radius-md, 10px);
  font-size: 13px; line-height: 1.75; min-width: 0; word-break: break-word;
}
.user-bubble {
  background: linear-gradient(135deg, rgba(6, 182, 212, 0.22), rgba(59, 130, 246, 0.16));
  border: 1px solid rgba(6, 182, 212, 0.15); color: var(--text-primary, #f0f0f5);
  white-space: pre-wrap;
}
.ai-bubble {
  background: var(--bg-card, #12121a); border: 1px solid var(--border-light, #1f1f28);
  color: var(--text-primary, #f0f0f5); flex: 1; min-width: 200px;
}
.ai-bubble.error { border-color: rgba(239, 68, 68, 0.35); }

/* 思考中 */
.thinking { display: flex; flex-direction: column; gap: 9px; padding: 4px 0; }
.thinking-bar { width: 160px; height: 3px; background: var(--border-color, #252530); border-radius: 2px; overflow: hidden; }
.thinking-bar span {
  display: block; width: 35%; height: 100%; border-radius: 2px;
  background: linear-gradient(90deg, #06b6d4, #3b82f6);
  animation: progressBar 1.6s ease-in-out infinite;
}
@keyframes progressBar {
  0% { transform: translateX(-110%); }
  100% { transform: translateX(320%); }
}
.thinking-text { font-size: 11.5px; color: var(--text-muted, #505060); }
.cursor { color: var(--info, #06b6d4); animation: blink 0.9s step-end infinite; font-size: 12px; }

/* markdown 正文 */
.msg-text :deep(p) { margin: 4px 0; }
.msg-text :deep(p:first-child) { margin-top: 0; }
.msg-text :deep(p:last-child) { margin-bottom: 0; }
.msg-text :deep(strong) { color: var(--info, #06b6d4); font-weight: 600; }
.msg-text :deep(code) {
  background: var(--bg-app, #0a0a0f); padding: 2px 6px; border-radius: 4px;
  font-size: 12px; color: var(--accent-secondary, #22d3ee);
}
.msg-text :deep(ul), .msg-text :deep(ol) { padding-left: 18px; margin: 6px 0; }
.msg-text :deep(li) { margin: 3px 0; }
.msg-text :deep(li::marker) { color: var(--info, #06b6d4); }
.msg-text :deep(h1), .msg-text :deep(h2), .msg-text :deep(h3), .msg-text :deep(h4) {
  font-size: 14px; color: var(--text-primary, #f0f0f5); margin: 12px 0 6px; font-weight: 700;
}
.msg-text :deep(table) { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 12px; }
.msg-text :deep(th) {
  background: var(--bg-app, #0a0a0f); color: var(--text-secondary, #a0a0b0);
  padding: 6px 8px; text-align: left; font-weight: 600;
  border-bottom: 1px solid var(--border-color, #252530);
}
.msg-text :deep(td) { padding: 6px 8px; border-bottom: 1px solid var(--border-light, #1f1f28); }
.msg-text :deep(blockquote) {
  border-left: 3px solid var(--info, #06b6d4); margin: 8px 0; padding: 4px 12px;
  color: var(--text-secondary, #a0a0b0);
}
.msg-text :deep(pre) {
  background: var(--bg-app, #0a0a0f); padding: 10px 14px; border-radius: 6px;
  overflow-x: auto; margin: 8px 0; font-size: 12px;
  border: 1px solid var(--border-light, #1f1f28);
}
.msg-text :deep(hr) { border: none; border-top: 1px solid var(--border-color, #252530); margin: 12px 0; }
.msg-text :deep(a.device-link) {
  display: inline-flex; align-items: center; gap: 2px; margin: 0 2px;
  padding: 2px 8px; border-radius: 5px; font-size: 12px; font-weight: 500; text-decoration: none;
  background: var(--info-light, rgba(6, 182, 212, 0.12)); color: var(--info, #06b6d4);
  transition: all 0.15s;
}
.msg-text :deep(a.device-link:hover) { background: var(--info, #06b6d4); color: #fff; }

/* 执行步骤折叠 */
.steps-fold { margin-top: 10px; }
.steps-toggle {
  display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
  padding: 4px 10px; border-radius: 7px; font-size: 11px; font-family: inherit;
  border: 1px solid var(--border-color, #252530); background: var(--bg-app, #0a0a0f);
  color: var(--text-muted, #505060); transition: all 0.15s ease;
}
.steps-toggle:hover { border-color: rgba(6, 182, 212, 0.4); color: var(--info, #06b6d4); }
.steps-agents { color: var(--accent-secondary, #22d3ee); font-weight: 600; }
.steps-chev { transition: transform 0.2s ease; }
.steps-chev.rot { transform: rotate(90deg); }
.steps-list { margin-top: 6px; display: flex; flex-direction: column; gap: 3px; }
.steps-item {
  display: flex; align-items: center; gap: 8px; font-size: 11px;
  padding: 5px 9px; border-radius: 6px; background: var(--bg-app, #0a0a0f);
}
.si-agent {
  font-size: 9.5px; padding: 1px 6px; border-radius: 999px; flex-shrink: 0; font-weight: 600;
  background: var(--info-light, rgba(6, 182, 212, 0.12)); color: var(--info, #06b6d4);
}
.si-tool { font-family: ui-monospace, Consolas, monospace; color: var(--accent-secondary, #22d3ee); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.si-ms { color: var(--text-muted, #505060); font-size: 10px; flex-shrink: 0; }
.si-ok { color: var(--success, #10b981); flex-shrink: 0; }
.si-fail { color: var(--danger, #ef4444); flex-shrink: 0; }

.msg-foot {
  display: flex; align-items: center; gap: 10px; margin-top: 9px;
  font-size: 10.5px; color: var(--text-muted, #505060);
}
.foot-elapsed { font-variant-numeric: tabular-nums; }
.foot-copy {
  margin-left: auto; border: none; background: transparent; cursor: pointer; padding: 2px;
  color: var(--text-muted, #505060); display: inline-flex; border-radius: 4px;
}
.foot-copy:hover { color: var(--info, #06b6d4); }

/* 输入区 */
.chat-input-area {
  flex-shrink: 0; padding: 12px 26px 16px;
  border-top: 1px solid var(--border-color, #252530); background: var(--bg-card, #12121a);
}
.quick-bar { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 9px; }
.quick-btn {
  font-size: 11px; padding: 4px 12px; border-radius: 999px; cursor: pointer; font-family: inherit;
  border: 1px solid var(--border-color, #252530); background: transparent;
  color: var(--text-secondary, #a0a0b0); transition: all 0.15s ease; white-space: nowrap;
}
.quick-btn:hover:not(:disabled) { border-color: var(--info, #06b6d4); color: var(--info, #06b6d4); background: rgba(6, 182, 212, 0.07); }
.quick-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.input-row { display: flex; gap: 10px; align-items: center; }
.msg-input {
  flex: 1; padding: 12px 16px; border-radius: var(--radius-md, 10px); outline: none;
  border: 1px solid var(--border-color, #252530); background: var(--bg-input, #1a1a24);
  color: var(--text-primary, #f0f0f5); font-size: 13px; font-family: inherit;
  transition: all 0.2s ease; min-width: 0;
}
.msg-input:focus { border-color: var(--info, #06b6d4); box-shadow: 0 0 0 3px rgba(6, 182, 212, 0.12); }
.msg-input::placeholder { color: var(--text-muted, #505060); }
.msg-input:disabled { opacity: 0.5; cursor: not-allowed; }
.send-btn {
  width: 44px; height: 44px; border-radius: var(--radius-md, 10px); border: none;
  display: flex; align-items: center; justify-content: center; cursor: pointer; flex-shrink: 0;
  background: linear-gradient(135deg, #06b6d4, #0e7490); color: #fff; transition: all 0.2s ease;
  box-shadow: 0 3px 12px rgba(6, 182, 212, 0.3);
}
.send-btn:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 5px 16px rgba(6, 182, 212, 0.45); }
.send-btn:disabled { opacity: 0.35; cursor: not-allowed; }
.stop-btn {
  width: 44px; height: 44px; border-radius: var(--radius-md, 10px); cursor: pointer; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  border: 1px solid rgba(239, 68, 68, 0.4); background: rgba(239, 68, 68, 0.1);
  color: var(--danger, #ef4444); transition: all 0.15s ease;
}
.stop-btn:hover { background: rgba(239, 68, 68, 0.2); }

/* ===== 右栏 ===== */
.wb-right {
  width: 320px; flex-shrink: 0; display: flex; flex-direction: column;
  background: var(--bg-sidebar, #0d0d12); border-left: 1px solid var(--border-color, #252530);
}
.right-head {
  display: flex; align-items: center; justify-content: space-between;
  padding: 13px 14px 10px; flex-shrink: 0;
}
.right-label {
  font-size: 10px; font-weight: 700; color: var(--text-muted, #505060);
  text-transform: uppercase; letter-spacing: 0.8px;
}
.right-hint {
  display: inline-flex; align-items: center; gap: 5px;
  font-size: 10px; color: var(--text-muted, #505060);
}
.right-hint.live { color: var(--info, #06b6d4); }
.pulse-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.right-hint.live .pulse-dot { animation: blink 1s ease-in-out infinite; }
@keyframes blink { 50% { opacity: 0.35; } }
.right-scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 0 10px 14px; }

/* 窄屏适配 */
@media (max-width: 1280px) {
  .wb-right { width: 270px; }
  .wb-left { width: 190px; }
}
@media (max-width: 1024px) {
  .wb-right { display: none; }
}
</style>
