<script setup lang="ts">
import { ref, nextTick, onUnmounted } from 'vue'
import { showToast } from 'vant'
import { streamAgent, type AgentStreamEvent, type AgentStreamPayload } from '@/api/aiStream'

interface ChatMessage {
  role: 'user' | 'ai'
  content: string
  steps: string[]
  evidence: string[]
  draft: string
  streaming: boolean
  error: string
}

const messages = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const sessionId = ref<string | null>(null)
const listEl = ref<HTMLElement | null>(null)
let abortCtrl: AbortController | null = null

function newAiMessage(): ChatMessage {
  return {
    role: 'ai',
    content: '',
    steps: [],
    evidence: [],
    draft: '',
    streaming: true,
    error: '',
  }
}

async function scrollBottom() {
  await nextTick()
  const el = listEl.value
  if (el) el.scrollTop = el.scrollHeight
}

function stepLabel(event: AgentStreamEvent, p: AgentStreamPayload): string {
  const agent = p.agent ? `[${p.agent}] ` : ''
  switch (event) {
    case 'agent_start':
      return `${agent}开始分析`
    case 'supervisor':
      return `${agent}调度：${p.content || p.message || '规划任务'}`
    case 'dispatch':
      return `${agent}分派子任务${p.content ? '：' + p.content : ''}`
    case 'agent_step':
      return `${agent}${p.node || 'step'} ${p.phase || ''}${p.ok === false ? ' 失败' : ''}`.trim()
    case 'tool_call':
      return `${agent}调用工具 ${p.tool || ''}`
    case 'tool_result':
      return `${agent}工具 ${p.tool || ''} 返回${p.success === false ? '（失败）' : ''}`
    case 'status':
      return `${agent}${p.content || p.message || p.status || '处理中'}`
    default:
      return `${agent}${event}`
  }
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  input.value = ''
  messages.value.push({ ...newAiMessage(), role: 'user', content: text, streaming: false } as ChatMessage)
  const ai = newAiMessage()
  messages.value.push(ai)
  const aiRef = messages.value[messages.value.length - 1]
  sending.value = true
  abortCtrl = new AbortController()
  await scrollBottom()

  try {
    await streamAgent(
      text,
      sessionId.value,
      {
        onEvent: (event, payload) => {
          switch (event) {
            case 'token': {
              // 增量 token → 打字机效果
              const piece = payload.content ?? payload.text ?? payload.delta ?? ''
              if (piece) aiRef.content += piece
              break
            }
            case 'evidence':
            case 'report':
            case 'agent_result': {
              const ev =
                payload.content ||
                (payload.evidence ? JSON.stringify(payload.evidence, null, 2) : '') ||
                JSON.stringify(payload, null, 2)
              aiRef.evidence.push(String(ev).slice(0, 2000))
              break
            }
            case 'draft':
            case 'need_confirm': {
              aiRef.draft = JSON.stringify(payload.draft ?? payload, null, 2)
              break
            }
            case 'done':
              break
            case 'error':
              aiRef.error = payload.message || '执行失败'
              break
            default: {
              // status / tool / 过程类事件 → 执行步骤条
              aiRef.steps.push(stepLabel(event, payload))
              if (aiRef.steps.length > 30) aiRef.steps.shift()
            }
          }
          scrollBottom()
        },
        onDone: (payload) => {
          if (!aiRef.content) {
            aiRef.content = String(
              payload.content || payload.answer || payload.message || '已完成分析（无文本结果）'
            )
          }
          if (payload.session_id) sessionId.value = String(payload.session_id)
        },
        onError: (message) => {
          aiRef.error = message
        },
      },
      abortCtrl.signal
    )
  } catch (e: any) {
    if (e?.name !== 'AbortError') {
      aiRef.error = e?.message || 'AI 服务请求失败'
    }
  } finally {
    aiRef.streaming = false
    if (!aiRef.content && !aiRef.error) {
      aiRef.content = '（本次无返回内容）'
    }
    sending.value = false
    abortCtrl = null
    await scrollBottom()
  }
}

function stop() {
  abortCtrl?.abort()
}

function clearChat() {
  if (sending.value) stop()
  messages.value = []
  sessionId.value = null
  showToast('已开启新会话')
}

onUnmounted(() => abortCtrl?.abort())

const suggestions = [
  '当前有哪些活动告警？',
  '今天 SMT 产线产量如何？',
  '查一下在制工单进度',
]
</script>

<template>
  <div class="ai-page">
    <van-nav-bar title="AI 助手" fixed placeholder safe-area-inset-top>
      <template #right>
        <van-icon name="delete-o" size="18" @click="clearChat" />
      </template>
    </van-nav-bar>

    <div class="session-bar">
      <van-tag v-if="sessionId" type="primary" plain size="medium">
        会话 {{ String(sessionId).slice(0, 8) }} · 可继续追问
      </van-tag>
      <van-tag v-else type="default" plain size="medium">新会话 · 输入问题开始</van-tag>
    </div>

    <div ref="listEl" class="msg-list">
      <div v-if="messages.length === 0" class="welcome">
        <van-icon name="chat-o" size="44" color="#1989fa" />
        <p>生产 / 设备 / 质量智能问答</p>
        <div class="sugg">
          <span
            v-for="s in suggestions"
            :key="s"
            class="sugg-chip"
            @click="input = s"
          >{{ s }}</span>
        </div>
      </div>

      <div
        v-for="(m, i) in messages"
        :key="i"
        class="msg-row"
        :class="m.role"
      >
        <div class="bubble" :class="m.role">
          <template v-if="m.role === 'ai'">
            <div v-if="m.steps.length" class="steps">
              <div class="steps-title">
                <van-loading v-if="m.streaming" size="12" />
                <span>执行步骤（{{ m.steps.length }}）</span>
              </div>
              <div v-for="(s, si) in m.steps.slice(-6)" :key="si" class="step-line">
                · {{ s }}
              </div>
            </div>
            <div class="content">
              {{ m.content }}<span v-if="m.streaming && !m.content" class="dots">思考中...</span>
            </div>
            <div v-if="m.error" class="err">{{ m.error }}</div>
            <van-collapse v-if="m.evidence.length" class="evi">
              <van-collapse-item
                :title="`引用来源（${m.evidence.length}）`"
                name="evi"
              >
                <pre v-for="(e, ei) in m.evidence" :key="ei" class="evi-pre">{{ e }}</pre>
              </van-collapse-item>
            </van-collapse>
            <van-collapse v-if="m.draft" class="evi">
              <van-collapse-item title="待确认操作草稿" name="draft">
                <pre class="evi-pre">{{ m.draft }}</pre>
              </van-collapse-item>
            </van-collapse>
          </template>
          <template v-else>
            <div class="content">{{ m.content }}</div>
          </template>
        </div>
      </div>
    </div>

    <div class="input-bar">
      <van-field
        v-model="input"
        class="input-field"
        placeholder="输入问题，如：今天有哪些活动告警？"
        :disabled="sending"
        @keyup.enter="send"
      />
      <van-button
        v-if="!sending"
        type="primary"
        size="small"
        round
        class="send-btn"
        @click="send"
      >
        发送
      </van-button>
      <van-button
        v-else
        type="danger"
        size="small"
        round
        class="send-btn"
        @click="stop"
      >
        停止
      </van-button>
    </div>
  </div>
</template>

<style scoped>
.ai-page {
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: #f7f8fa;
}

.session-bar {
  padding: 8px 12px 0;
  flex: none;
}

.msg-list {
  flex: 1;
  overflow-y: auto;
  padding: 10px 12px 12px;
  /* 底部：输入条 56px + Tabbar 50px */
  margin-bottom: 106px;
}

.welcome {
  text-align: center;
  color: #969799;
  padding-top: 14vh;
  font-size: 14px;
}

.sugg {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
}

.sugg-chip {
  font-size: 12px;
  color: #1989fa;
  background: #fff;
  border: 1px solid #d4e6fc;
  border-radius: 999px;
  padding: 6px 14px;
}

.msg-row {
  display: flex;
  margin-bottom: 10px;
}

.msg-row.user {
  justify-content: flex-end;
}

.bubble {
  max-width: 84%;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
}

.bubble.user {
  background: #1989fa;
  color: #fff;
  border-bottom-right-radius: 2px;
}

.bubble.ai {
  background: #fff;
  color: #323233;
  border-bottom-left-radius: 2px;
}

.steps {
  border-left: 2px solid #ebedf0;
  padding-left: 8px;
  margin-bottom: 8px;
}

.steps-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #969799;
  margin-bottom: 2px;
}

.step-line {
  font-size: 12px;
  color: #969799;
  line-height: 1.7;
}

.content {
  white-space: pre-wrap;
}

.dots {
  color: #969799;
  font-size: 12px;
}

.err {
  margin-top: 6px;
  color: #ee0a24;
  font-size: 12px;
}

.evi {
  margin-top: 8px;
}

.evi-pre {
  font-size: 11px;
  background: #f7f8fa;
  padding: 6px 8px;
  border-radius: 6px;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-all;
  margin: 4px 0;
}

.input-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 50px; /* Tabbar 之上 */
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #fff;
  border-top: 1px solid #ebedf0;
  z-index: 10;
}

.input-field {
  flex: 1;
  background: #f7f8fa;
  border-radius: 999px;
  padding: 6px 14px;
}

.send-btn {
  flex: none;
}
</style>
