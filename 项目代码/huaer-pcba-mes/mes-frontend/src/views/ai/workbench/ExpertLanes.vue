<template>
  <div class="lanes">
    <!-- Supervisor 派发头卡 -->
    <div class="sup-card" :class="{ active: !!supervisor }">
      <div class="sup-head">
        <span class="sup-icon"><el-icon :size="14"><Compass /></el-icon></span>
        <span class="sup-name">Supervisor 调度</span>
        <span v-if="active && !supervisor" class="sup-state thinking">路由中…</span>
        <span v-else-if="!supervisor" class="sup-state">待命</span>
      </div>
      <div v-if="supervisor" class="sup-meta">
        <span v-if="supervisor.phase === 'direct'" class="chip direct">直答（无需派发）</span>
        <template v-else>
          <span class="chip mode">{{ supervisor.mode === 'sequential' ? '串行依赖队列' : '并行扇出' }}</span>
          <span v-if="(supervisor.fanout || 0) > 0" class="chip fanout">×{{ supervisor.fanout }} 任务</span>
        </template>
        <span v-if="supervisor.latencyMs != null" class="chip latency">路由 {{ supervisor.latencyMs }}ms</span>
        <span v-if="supervisor.fallback" class="chip fallback" title="LLM 路由失败，按意图规则兜底派发">规则兜底</span>
      </div>
      <div v-if="supervisor?.agents?.length" class="sup-agents">
        <span v-for="a in supervisor.agents" :key="a" class="sup-agent-tag">{{ agentLabel(a) }}</span>
      </div>
    </div>

    <!-- 5 专家通道（+ 通用兜底通道） -->
    <div
      v-for="lane in visibleLanes"
      :key="lane.agent"
      class="lane"
      :class="['st-' + lane.status, { confirm: lane.needConfirm }]"
    >
      <div class="lane-head">
        <span class="lane-icon"><el-icon :size="14"><component :is="laneIcon(lane.agent)" /></el-icon></span>
        <span class="lane-name">{{ lane.label }}</span>
        <span v-if="lane.needConfirm" class="lane-flag confirm-flag" title="发出了人工确认请求">
          <el-icon :size="11"><WarningFilled /></el-icon>确认
        </span>
        <span class="lane-status">
          <span class="dot"></span>
          <span v-if="lane.status === 'running'" class="spin"></span>
          {{ statusLabel(lane.status) }}
        </span>
      </div>

      <div v-if="lane.instruction" class="lane-task" :title="lane.instruction">
        <el-icon :size="11"><Promotion /></el-icon>
        <span>{{ lane.instruction }}</span>
      </div>

      <!-- 工具/节点时间线 -->
      <div v-if="lane.timeline.length" class="lane-timeline">
        <div
          v-for="item in lane.timeline"
          :key="item.id"
          class="tl-item"
          :class="['k-' + item.kind, 's-' + item.status]"
          @click="item.kind === 'tool' && (item.expanded = !item.expanded)"
        >
          <span class="tl-line"></span>
          <span class="tl-dot">
            <el-icon v-if="item.status === 'ok'" :size="11"><CircleCheckFilled /></el-icon>
            <el-icon v-else-if="item.status === 'fail'" :size="11"><CircleCloseFilled /></el-icon>
            <el-icon v-else-if="item.status === 'skipped'" :size="11"><RemoveFilled /></el-icon>
            <span v-else class="tl-spin"></span>
          </span>
          <span class="tl-name" :class="{ mono: item.kind === 'tool' }">
            {{ item.kind === 'node' ? (nodeLabel(item.name) || item.name) : item.name }}
          </span>
          <span v-if="item.elapsedMs != null && item.elapsedMs > 0" class="tl-ms">{{ item.elapsedMs }}ms</span>
          <el-icon v-if="item.kind === 'tool' && item.detail" class="tl-chevron" :class="{ rot: item.expanded }">
            <ArrowRight />
          </el-icon>
          <div v-if="item.expanded && item.detail" class="tl-detail" @click.stop>
            <div v-if="item.argsSummary" class="tl-args">{{ item.argsSummary }}</div>
            <pre>{{ item.detail }}</pre>
          </div>
          <div v-else-if="item.argsSummary && !item.expanded" class="tl-args-inline">{{ item.argsSummary }}</div>
        </div>
      </div>

      <!-- 结论摘要（agent_result） -->
      <div v-if="lane.digest" class="lane-digest" @click="toggleDigest(lane.agent)">
        <div class="digest-label">
          <el-icon :size="11"><ChatLineSquare /></el-icon>
          <span>阶段结论</span>
          <span v-if="lane.elapsedMs != null" class="digest-ms">{{ (lane.elapsedMs / 1000).toFixed(1) }}s</span>
          <el-icon class="digest-chev" :class="{ rot: digestOpen[lane.agent] }" :size="11"><ArrowRight /></el-icon>
        </div>
        <div v-if="digestOpen[lane.agent]" class="digest-body">{{ lane.digest }}</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive } from 'vue'
import type { Component } from 'vue'
import {
  Compass, Box, Cpu, Checked, Reading, Picture, MagicStick,
  CircleCheckFilled, CircleCloseFilled, RemoveFilled, ArrowRight,
  WarningFilled, Promotion, ChatLineSquare,
} from '@element-plus/icons-vue'
import {
  AGENT_ORDER, NODE_LABELS, STATUS_LABELS,
  type ExpertLane, type LaneStatus, type SupervisorInfo,
} from './types'

const props = defineProps<{
  lanes: Record<string, ExpertLane>
  supervisor: SupervisorInfo | null
  active: boolean
}>()

const digestOpen = reactive<Record<string, boolean>>({})

function toggleDigest(agent: string) {
  digestOpen[agent] = !digestOpen[agent]
}

/** 固定顺序展示 5 专家；其余通道（general/未知 agent，单 Agent 降级路径）仅在有活动时出现 */
const visibleLanes = computed<ExpertLane[]>(() => {
  const list: ExpertLane[] = []
  for (const a of AGENT_ORDER) {
    const lane = props.lanes[a]
    if (lane) list.push(lane)
  }
  for (const key of Object.keys(props.lanes)) {
    if ((AGENT_ORDER as readonly string[]).includes(key)) continue
    const lane = props.lanes[key]
    if (lane && (lane.timeline.length || lane.status !== 'idle' || lane.digest)) list.push(lane)
  }
  return list
})

const ICONS: Record<string, Component> = {
  production: Box,
  device: Cpu,
  quality: Checked,
  knowledge: Reading,
  drawing: Picture,
  general: MagicStick,
}

function laneIcon(agent: string): Component {
  return ICONS[agent] || MagicStick
}

function agentLabel(agent: string): string {
  return ({ production: '生产', device: '设备', quality: '质量', knowledge: '知识', drawing: '图纸' } as Record<string, string>)[agent] || agent
}

function statusLabel(s: LaneStatus): string {
  return STATUS_LABELS[s] || s
}

function nodeLabel(n: string): string {
  return NODE_LABELS[n] || n
}
</script>

<style scoped>
.lanes { display: flex; flex-direction: column; gap: 8px; }

/* ===== Supervisor ===== */
.sup-card {
  border: 1px solid var(--border-color, #252530);
  border-radius: var(--radius-md, 10px);
  background: var(--bg-card, #12121a);
  padding: 10px 12px;
  transition: border-color 0.2s ease;
}
.sup-card.active { border-color: rgba(6, 182, 212, 0.45); }
.sup-head { display: flex; align-items: center; gap: 7px; }
.sup-icon {
  width: 24px; height: 24px; border-radius: 7px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--info-light, rgba(6, 182, 212, 0.15)); color: var(--info, #06b6d4);
}
.sup-name { font-size: 12px; font-weight: 600; color: var(--text-primary, #f0f0f5); flex: 1; }
.sup-state { font-size: 10px; color: var(--text-muted, #505060); }
.sup-state.thinking { color: var(--info, #06b6d4); animation: blink 1.2s ease-in-out infinite; }
@keyframes blink { 50% { opacity: 0.4; } }
.sup-meta { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
.chip {
  font-size: 10px; padding: 2px 8px; border-radius: 999px; font-weight: 600;
  border: 1px solid transparent; white-space: nowrap;
}
.chip.mode { background: var(--info-light, rgba(6, 182, 212, 0.15)); color: var(--info, #06b6d4); border-color: rgba(6, 182, 212, 0.3); }
.chip.fanout { background: var(--accent-light, rgba(6, 182, 212, 0.15)); color: var(--accent, #06b6d4); border-color: rgba(6, 182, 212, 0.3); }
.chip.direct { background: var(--bg-hover, #1a1a28); color: var(--text-secondary, #a0a0b0); border-color: var(--border-color, #252530); }
.chip.latency { background: transparent; color: var(--text-muted, #505060); border-color: var(--border-color, #252530); }
.chip.fallback { background: var(--warning-light, rgba(245, 158, 11, 0.15)); color: var(--warning, #f59e0b); border-color: rgba(245, 158, 11, 0.3); }
.sup-agents { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 7px; }
.sup-agent-tag {
  font-size: 10px; padding: 1px 7px; border-radius: 4px;
  background: var(--bg-hover, #1a1a28); color: var(--text-secondary, #a0a0b0);
}

/* ===== 专家卡片 ===== */
.lane {
  border: 1px solid var(--border-color, #252530);
  border-radius: var(--radius-md, 10px);
  background: var(--bg-card, #12121a);
  padding: 9px 11px;
  opacity: 0.75;
  transition: all 0.25s ease;
}
.lane.st-running, .lane.st-queued, .lane.st-done, .lane.st-failed { opacity: 1; }
.lane.st-running { border-color: rgba(6, 182, 212, 0.5); box-shadow: 0 0 0 1px rgba(6, 182, 212, 0.12), 0 2px 10px rgba(6, 182, 212, 0.08); }
.lane.st-done { border-color: rgba(16, 185, 129, 0.35); }
.lane.st-failed { border-color: rgba(239, 68, 68, 0.4); }
.lane.confirm { border-color: rgba(245, 158, 11, 0.5); }

.lane-head { display: flex; align-items: center; gap: 7px; }
.lane-icon {
  width: 24px; height: 24px; border-radius: 7px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--bg-hover, #1a1a28); color: var(--text-muted, #505060);
}
.st-running .lane-icon { background: var(--info-light, rgba(6, 182, 212, 0.15)); color: var(--info, #06b6d4); }
.st-done .lane-icon { background: var(--success-light, rgba(16, 185, 129, 0.15)); color: var(--success, #10b981); }
.st-failed .lane-icon { background: var(--danger-light, rgba(239, 68, 68, 0.15)); color: var(--danger, #ef4444); }
.lane-name { font-size: 12px; font-weight: 600; color: var(--text-primary, #f0f0f5); flex: 1; }
.lane-flag {
  font-size: 9px; padding: 1px 6px; border-radius: 999px; font-weight: 600;
  display: inline-flex; align-items: center; gap: 3px;
}
.confirm-flag { background: var(--warning-light, rgba(245, 158, 11, 0.15)); color: var(--warning, #f59e0b); border: 1px solid rgba(245, 158, 11, 0.35); }
.lane-status {
  display: inline-flex; align-items: center; gap: 5px;
  font-size: 10px; color: var(--text-muted, #505060); flex-shrink: 0; position: relative;
}
.lane-status .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--text-muted, #505060); }
.st-queued .lane-status .dot { background: var(--warning, #f59e0b); }
.st-running .lane-status { color: var(--info, #06b6d4); }
.st-running .lane-status .dot { background: var(--info, #06b6d4); animation: blink 1s ease-in-out infinite; }
.st-done .lane-status { color: var(--success, #10b981); }
.st-done .lane-status .dot { background: var(--success, #10b981); }
.st-failed .lane-status { color: var(--danger, #ef4444); }
.st-failed .lane-status .dot { background: var(--danger, #ef4444); }
.spin {
  width: 9px; height: 9px; border-radius: 50%;
  border: 2px solid rgba(6, 182, 212, 0.25); border-top-color: var(--info, #06b6d4);
  animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.lane-task {
  display: flex; align-items: flex-start; gap: 5px;
  margin-top: 6px; font-size: 10px; line-height: 1.5;
  color: var(--text-secondary, #a0a0b0);
}
.lane-task .el-icon { margin-top: 2px; color: var(--info, #06b6d4); flex-shrink: 0; }
.lane-task span {
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}

/* ===== 时间线 ===== */
.lane-timeline { margin-top: 8px; padding-left: 2px; max-height: 240px; overflow-y: auto; }
.tl-item { position: relative; padding: 3px 0 3px 16px; cursor: default; }
.tl-item.k-tool { cursor: pointer; }
.tl-line {
  position: absolute; left: 5px; top: 0; bottom: 0; width: 1px;
  background: var(--border-color, #252530);
}
.tl-item:first-child .tl-line { top: 8px; }
.tl-item:last-child .tl-line { bottom: calc(100% - 8px); }
.tl-dot {
  position: absolute; left: 1px; top: 6px;
  width: 10px; height: 10px; display: flex; align-items: center; justify-content: center;
  color: var(--text-muted, #505060);
}
.tl-dot .el-icon { width: 10px; height: 10px; }
.s-ok .tl-dot { color: var(--success, #10b981); }
.s-fail .tl-dot { color: var(--danger, #ef4444); }
.s-skipped .tl-dot { color: var(--warning, #f59e0b); }
.tl-spin {
  width: 8px; height: 8px; border-radius: 50%;
  border: 2px solid rgba(6, 182, 212, 0.25); border-top-color: var(--info, #06b6d4);
  animation: spin 0.7s linear infinite;
}
.tl-name { font-size: 11px; color: var(--text-primary, #f0f0f5); }
.tl-name.mono { font-family: ui-monospace, Consolas, monospace; color: var(--accent-secondary, #22d3ee); font-size: 10.5px; }
.k-node .tl-name { color: var(--text-secondary, #a0a0b0); }
.tl-ms { font-size: 9px; color: var(--text-muted, #505060); margin-left: 6px; }
.tl-chevron { color: var(--text-muted, #505060); margin-left: 4px; transition: transform 0.2s ease; vertical-align: -1px; }
.tl-chevron.rot { transform: rotate(90deg); }
.tl-args-inline {
  font-size: 9.5px; color: var(--text-muted, #505060); margin-top: 1px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.tl-detail { margin-top: 4px; }
.tl-args {
  font-size: 9.5px; color: var(--text-muted, #505060); margin-bottom: 3px;
  font-family: ui-monospace, Consolas, monospace; word-break: break-all;
}
.tl-detail pre {
  margin: 0; padding: 6px 8px; border-radius: 5px;
  background: var(--bg-app, #0a0a0f); border: 1px solid var(--border-light, #1f1f28);
  font-size: 9.5px; line-height: 1.5; color: var(--text-secondary, #a0a0b0);
  max-height: 130px; overflow: auto; white-space: pre-wrap; word-break: break-all;
}

/* ===== 阶段结论 ===== */
.lane-digest { margin-top: 7px; cursor: pointer; }
.digest-label {
  display: flex; align-items: center; gap: 5px;
  font-size: 10px; color: var(--text-muted, #505060); font-weight: 600;
}
.digest-ms { margin-left: auto; font-weight: 400; }
.digest-chev { transition: transform 0.2s ease; }
.digest-chev.rot { transform: rotate(90deg); }
.digest-body {
  margin-top: 4px; padding: 6px 8px; border-radius: 6px;
  background: var(--bg-app, #0a0a0f); border: 1px solid var(--border-light, #1f1f28);
  font-size: 10.5px; line-height: 1.6; color: var(--text-secondary, #a0a0b0);
  max-height: 140px; overflow-y: auto; white-space: pre-wrap;
}
</style>
