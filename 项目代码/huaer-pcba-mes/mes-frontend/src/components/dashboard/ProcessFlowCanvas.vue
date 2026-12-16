<template>
  <div class="pfc-wrap">
    <div class="pfc-track">
      <template v-for="(node, idx) in nodes" :key="node.key">
        <!-- 工序节点卡片 -->
        <div
          class="pfc-node"
          :class="{ alarm: node.alarm > 0, idle: node.total === 0, live: node.running > 0 && node.alarm === 0 }"
          :style="{ animationDelay: `${idx * 0.05}s` }"
          :title="node.devices.map(d => `${d.name}（${d.statusText}）`).join('\n') || '暂无关联设备'"
          @click="openDevices(node)"
        >
          <span v-if="node.alarm > 0" class="pfc-badge">{{ node.alarm }}</span>
          <div class="pfc-head">
            <span class="pfc-idx">{{ String(idx + 1).padStart(2, '0') }}</span>
            <span class="pfc-name">{{ node.name }}</span>
          </div>
          <div class="pfc-status">
            <span class="pfc-st run"><i></i>{{ node.running }}</span>
            <span class="pfc-st alarmst"><i></i>{{ node.alarm }}</span>
            <span class="pfc-st off"><i></i>{{ node.offline }}</span>
          </div>
          <div class="pfc-devs">
            <template v-if="node.devices.length">
              <span v-for="d in node.devices.slice(0, 2)" :key="d.code" class="pfc-dev">{{ d.name }}</span>
              <span v-if="node.devices.length > 2" class="pfc-dev more">+{{ node.devices.length - 2 }}</span>
            </template>
            <span v-else class="pfc-dev none">未关联设备</span>
          </div>
          <div v-if="node.qualityRoute" class="pfc-quality" @click.stop="goQuality(node)">
            <el-icon :size="11"><View /></el-icon> 质量记录
          </div>
        </div>

        <!-- 流向连接线 -->
        <div v-if="idx < nodes.length - 1" class="pfc-conn">
          <span class="pfc-line"></span>
          <span class="pfc-arrow"></span>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { View } from '@element-plus/icons-vue'

const props = defineProps<{ devices: any[] }>()

const router = useRouter()

interface FlowDevice {
  code: string
  name: string
  status: string
  statusText: string
}

interface FlowNode {
  key: string
  name: string
  keywords: string[]
  qualityRoute?: string
  devices: FlowDevice[]
  running: number
  alarm: number
  offline: number
  total: number
}

/** PCBA 工艺流程定义（顺序即产线流向） */
const PROCESS_DEFS = [
  { key: 'print', name: '锡膏印刷', keywords: ['印刷', 'printer', 'print'] },
  { key: 'spi', name: 'SPI 检测', keywords: ['spi', '锡膏检测'], qualityRoute: '/vision-inspect' },
  { key: 'mount', name: '贴片', keywords: ['贴片', '贴装', 'mounter', 'smt'] },
  { key: 'reflow', name: '回流焊', keywords: ['回流', 'reflow'] },
  { key: 'aoi', name: 'AOI 检测', keywords: ['aoi', '光学检测'], qualityRoute: '/vision-inspect' },
  { key: 'dip', name: '插件 (DIP)', keywords: ['插件', 'insertion', 'dip'] },
  { key: 'wave', name: '波峰焊', keywords: ['波峰', 'wave'] },
  { key: 'coat', name: '三防涂覆', keywords: ['三防', '涂覆', 'conformal', '固化', 'curing'] },
  { key: 'test', name: 'ICT/FCT 测试', keywords: ['ict', 'fct', '测试', 'test', '老化', 'burn'], qualityRoute: '/quality' },
]

const STATUS_TEXT: Record<string, string> = {
  ONLINE: '运行', OFFLINE: '离线', ALARM: '告警', MAINTENANCE: '维护',
}

/** 按设备名称/编码/类型关键词把真实设备映射到工序 */
const nodes = computed<FlowNode[]>(() => {
  const list: FlowDevice[] = (props.devices || []).map((d: any, i: number) => ({
    code: d.deviceCode || `DEV-${i + 1}`,
    name: d.deviceName || d.deviceCode || `设备${i + 1}`,
    status: d.status || 'OFFLINE',
    statusText: STATUS_TEXT[d.status] || '离线',
  }))

  return PROCESS_DEFS.map(def => {
    const matched = list.filter(d => {
      const hay = d.name.toLowerCase() + ' ' + d.code.toLowerCase()
      return def.keywords.some(k => hay.includes(k.toLowerCase()))
    })
    return {
      ...def,
      devices: matched,
      running: matched.filter(d => d.status === 'ONLINE').length,
      alarm: matched.filter(d => d.status === 'ALARM').length,
      offline: matched.filter(d => d.status === 'OFFLINE' || d.status === 'MAINTENANCE').length,
      total: matched.length,
    }
  })
})

/** 点击节点 → 跳转设备监控页（带首个关联设备编码） */
const openDevices = (node: FlowNode) => {
  if (node.devices.length) {
    router.push({ path: '/device', query: { code: node.devices[0].code } })
  } else {
    router.push('/device')
  }
}

/** 检测类工序 → 跳转对应质量页 */
const goQuality = (node: FlowNode) => {
  if (node.qualityRoute) router.push(node.qualityRoute)
}
</script>

<style scoped>
.pfc-wrap {
  width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
  padding: 4px 2px 8px;
}
.pfc-track {
  display: flex;
  align-items: stretch;
  gap: 0;
  min-width: max-content;
}

/* ===== 工序节点卡片 ===== */
.pfc-node {
  position: relative;
  width: 148px;
  flex-shrink: 0;
  padding: 10px 12px 8px;
  background: var(--bg-hover);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: all var(--transition-fast);
  animation: pfcIn 0.4s ease both;
}
.pfc-node:hover {
  transform: translateY(-3px);
  border-color: var(--accent);
  box-shadow: 0 6px 18px rgba(6, 182, 212, 0.18);
}
.pfc-node.live { border-color: rgba(6, 182, 212, 0.45); }
.pfc-node.live::after {
  content: '';
  position: absolute;
  inset: 0 0 auto 0;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: var(--gradient-primary);
}
.pfc-node.alarm {
  border-color: rgba(239, 68, 68, 0.55);
  background: linear-gradient(180deg, rgba(239, 68, 68, 0.08), var(--bg-hover) 60%);
}
.pfc-node.idle { opacity: 0.55; }
.pfc-node.idle:hover { opacity: 0.9; }

/* 告警角标 */
.pfc-badge {
  position: absolute;
  top: -7px; right: -6px;
  min-width: 18px; height: 18px;
  padding: 0 5px;
  display: flex; align-items: center; justify-content: center;
  background: var(--danger);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  border-radius: 9px;
  box-shadow: 0 0 8px rgba(239, 68, 68, 0.7);
  animation: badgePulse 1.4s ease-in-out infinite;
}

.pfc-head { display: flex; align-items: center; gap: 6px; margin-bottom: 7px; }
.pfc-idx {
  font-family: Consolas, monospace;
  font-size: 10px;
  font-weight: 700;
  color: var(--accent);
  background: var(--accent-light);
  border-radius: 4px;
  padding: 1px 4px;
  flex-shrink: 0;
}
.pfc-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 状态计数 */
.pfc-status { display: flex; gap: 10px; margin-bottom: 6px; }
.pfc-st {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-family: Consolas, monospace;
  color: var(--text-secondary);
}
.pfc-st i { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
.pfc-st.run i { background: var(--success); }
.pfc-st.run { color: var(--success); }
.pfc-st.alarmst i { background: var(--danger); }
.pfc-st.alarmst { color: var(--danger); }
.pfc-st.off i { background: var(--text-muted); }

/* 关联设备 */
.pfc-devs { display: flex; flex-wrap: wrap; gap: 3px; min-height: 18px; }
.pfc-dev {
  font-size: 10px;
  color: var(--text-muted);
  background: var(--bg-card);
  border: 1px solid var(--border-light);
  border-radius: 4px;
  padding: 0 4px;
  max-width: 118px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pfc-dev.none { border-style: dashed; }
.pfc-dev.more { color: var(--accent); border-color: rgba(6, 182, 212, 0.3); }

/* 质量记录入口 */
.pfc-quality {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-top: 6px;
  font-size: 10px;
  color: var(--accent);
  opacity: 0.75;
  transition: opacity var(--transition-fast);
}
.pfc-node:hover .pfc-quality { opacity: 1; }
.pfc-quality:hover { text-decoration: underline; }

/* ===== 流向连接线 ===== */
.pfc-conn {
  position: relative;
  width: 30px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}
.pfc-line {
  position: absolute;
  left: 2px; right: 8px;
  height: 2px;
  border-radius: 1px;
  background: linear-gradient(90deg, rgba(6, 182, 212, 0.25), rgba(34, 211, 238, 0.9), rgba(6, 182, 212, 0.25));
  background-size: 200% 100%;
  animation: flowMove 1.6s linear infinite;
}
.pfc-arrow {
  position: absolute;
  right: 2px;
  width: 0; height: 0;
  border-top: 5px solid transparent;
  border-bottom: 5px solid transparent;
  border-left: 7px solid #22d3ee;
  filter: drop-shadow(0 0 3px rgba(34, 211, 238, 0.8));
}

@keyframes flowMove {
  from { background-position: 200% 0; }
  to { background-position: -200% 0; }
}
@keyframes pfcIn {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes badgePulse {
  0%, 100% { box-shadow: 0 0 6px rgba(239, 68, 68, 0.6); }
  50% { box-shadow: 0 0 14px rgba(239, 68, 68, 0.95); }
}
</style>
