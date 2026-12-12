<template>
  <div v-if="hasContent" class="report-card">
    <div class="rc-head">
      <el-icon :size="13"><DataAnalysis /></el-icon>
      <span>结构化交付报告</span>
    </div>

    <div v-if="report?.summary" class="rc-summary">{{ report.summary }}</div>

    <div v-if="report?.key_points?.length" class="rc-section">
      <div class="rc-label"><el-icon :size="11"><Aim /></el-icon>关键结论</div>
      <ul class="rc-points">
        <li v-for="(kp, i) in report.key_points" :key="i">{{ kp }}</li>
      </ul>
    </div>

    <div v-for="(tbl, ti) in (report?.tables || [])" :key="ti" class="rc-section">
      <div class="rc-label"><el-icon :size="11"><Grid /></el-icon>{{ tbl?.title || '数据表格' }}</div>
      <div class="rc-table-wrap">
        <table class="rc-table">
          <thead>
            <tr><th v-for="(c, ci) in (tbl?.columns || [])" :key="ci">{{ c }}</th></tr>
          </thead>
          <tbody>
            <tr v-for="(row, ri) in (tbl?.rows || [])" :key="ri">
              <td v-for="(cell, ci) in (row || [])" :key="ci">{{ cell }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="report?.recommendations?.length" class="rc-section">
      <div class="rc-label"><el-icon :size="11"><Opportunity /></el-icon>处置建议</div>
      <ul class="rc-points rec">
        <li v-for="(r, i) in report.recommendations" :key="i">
          <el-icon :size="12"><CircleCheckFilled /></el-icon><span>{{ r }}</span>
        </li>
      </ul>
    </div>

    <div v-if="report?.follow_ups?.length" class="rc-section">
      <div class="rc-label"><el-icon :size="11"><ChatDotSquare /></el-icon>可以追问</div>
      <div class="rc-followups">
        <button v-for="(f, i) in report.follow_ups" :key="i" class="rc-followup" @click="emit('pick', f)">
          {{ f }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import {
  DataAnalysis, Aim, Grid, Opportunity, CircleCheckFilled, ChatDotSquare,
} from '@element-plus/icons-vue'
import type { AgentReport } from '@/api/agent'

const props = defineProps<{ report?: AgentReport | null }>()
const emit = defineEmits<{ pick: [text: string] }>()

const hasContent = computed(() => {
  const r = props.report
  if (!r) return false
  return !!(r.summary || r.key_points?.length || r.tables?.length || r.recommendations?.length || r.follow_ups?.length)
})
</script>

<style scoped>
.report-card {
  margin-top: 10px; border-radius: var(--radius-md, 10px);
  border: 1px solid rgba(6, 182, 212, 0.3);
  background: linear-gradient(180deg, rgba(6, 182, 212, 0.05), transparent 30%), var(--bg-app, #0a0a0f);
  padding: 12px 14px;
}
.rc-head {
  display: flex; align-items: center; gap: 6px;
  font-size: 11px; font-weight: 700; letter-spacing: 0.5px;
  color: var(--info, #06b6d4); margin-bottom: 8px;
}
.rc-summary {
  font-size: 12.5px; font-weight: 600; line-height: 1.7;
  color: var(--text-primary, #f0f0f5); margin-bottom: 8px;
}
.rc-section { margin-top: 9px; }
.rc-label {
  display: flex; align-items: center; gap: 5px;
  font-size: 10.5px; font-weight: 600; color: var(--text-muted, #505060);
  text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 5px;
}
.rc-points { margin: 0; padding: 0; list-style: none; }
.rc-points li {
  position: relative; padding: 2px 0 2px 13px;
  font-size: 12px; line-height: 1.65; color: var(--text-secondary, #a0a0b0);
}
.rc-points li::before {
  content: ''; position: absolute; left: 2px; top: 10px;
  width: 5px; height: 5px; border-radius: 50%; background: var(--info, #06b6d4);
}
.rc-points.rec li { display: flex; align-items: flex-start; gap: 6px; padding-left: 0; }
.rc-points.rec li::before { display: none; }
.rc-points.rec li .el-icon { color: var(--success, #10b981); margin-top: 3px; flex-shrink: 0; }
.rc-table-wrap { overflow-x: auto; border-radius: 6px; border: 1px solid var(--border-light, #1f1f28); }
.rc-table { width: 100%; border-collapse: collapse; font-size: 11px; }
.rc-table th {
  background: var(--bg-card, #12121a); color: var(--text-secondary, #a0a0b0);
  padding: 5px 8px; text-align: left; font-weight: 600; white-space: nowrap;
  border-bottom: 1px solid var(--border-color, #252530);
}
.rc-table td {
  padding: 5px 8px; color: var(--text-primary, #f0f0f5);
  border-bottom: 1px solid var(--border-light, #1f1f28);
}
.rc-table tr:last-child td { border-bottom: none; }
.rc-followups { display: flex; flex-wrap: wrap; gap: 6px; }
.rc-followup {
  font-size: 11px; padding: 4px 11px; border-radius: 999px; cursor: pointer;
  border: 1px dashed rgba(6, 182, 212, 0.4); background: transparent;
  color: var(--accent-secondary, #22d3ee); font-family: inherit; transition: all 0.15s ease;
}
.rc-followup:hover { background: var(--info-light, rgba(6, 182, 212, 0.12)); border-style: solid; }
</style>
