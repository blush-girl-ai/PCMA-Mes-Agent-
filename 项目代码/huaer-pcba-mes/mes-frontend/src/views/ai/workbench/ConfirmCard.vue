<template>
  <div class="confirm-card" :class="['cs-' + (confirm?.status || 'pending')]">
    <div class="cc-head">
      <span class="cc-icon"><el-icon :size="16"><WarningFilled /></el-icon></span>
      <div class="cc-title-wrap">
        <div class="cc-title">需要人工确认 — {{ actionLabel }}</div>
        <div class="cc-sub">AI 不直写业务表：确认后仅生成 Redis 草稿，仍需维修工单流程提交</div>
      </div>
      <span class="cc-state">
        <template v-if="confirm?.status === 'pending'">待确认</template>
        <template v-else-if="confirm?.status === 'submitting'"><span class="cc-spin"></span>提交中</template>
        <template v-else-if="confirm?.status === 'confirmed'">已确认</template>
        <template v-else-if="confirm?.status === 'cancelled'">已取消</template>
        <template v-else-if="confirm?.status === 'failed'">提交失败</template>
      </span>
    </div>

    <div class="cc-body">
      <div class="cc-row">
        <span class="cc-label">设备编码</span>
        <span class="cc-value mono">{{ confirm?.draft?.device_code || '（未识别，请补充设备编码）' }}</span>
      </div>
      <div class="cc-row">
        <span class="cc-label">故障描述</span>
        <span class="cc-value">{{ confirm?.draft?.fault_desc || '—' }}</span>
      </div>
      <div class="cc-row">
        <span class="cc-label">优先级</span>
        <span class="cc-value">
          <span class="prio" :class="priorityClass">{{ confirm?.draft?.priority || 'MEDIUM' }}</span>
        </span>
      </div>
      <div v-if="confirm?.draft?.suggestion" class="cc-row">
        <span class="cc-label">维修建议</span>
        <span class="cc-value">{{ confirm?.draft?.suggestion }}</span>
      </div>
      <div v-if="confirm?.draft?.source" class="cc-row">
        <span class="cc-label">来源</span>
        <span class="cc-value mono">{{ confirm?.draft?.source }}</span>
      </div>
    </div>

    <!-- 确认后的落库结果 -->
    <div v-if="confirm?.resultText" class="cc-result" :class="{ fail: confirm?.status === 'failed' }">
      <el-icon :size="12">
        <CircleCheckFilled v-if="confirm?.status === 'confirmed'" />
        <CircleCloseFilled v-else />
      </el-icon>
      <span>{{ confirm.resultText }}</span>
    </div>

    <div v-if="confirm?.status === 'pending' || confirm?.status === 'submitting'" class="cc-actions">
      <button class="cc-btn primary" :disabled="confirm?.status === 'submitting'" @click="emit('confirm')">
        <el-icon :size="13"><Select /></el-icon>确认提交
      </button>
      <button class="cc-btn" :disabled="confirm?.status === 'submitting'" @click="emit('cancel')">
        <el-icon :size="13"><CloseBold /></el-icon>取消
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { WarningFilled, CircleCheckFilled, CircleCloseFilled, Select, CloseBold } from '@element-plus/icons-vue'
import type { ConfirmState } from './types'

const props = defineProps<{ confirm?: ConfirmState | null }>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()

const ACTION_LABELS: Record<string, string> = {
  create_repair_draft: '维修草稿（create_repair_draft）',
}

const actionLabel = computed(() => ACTION_LABELS[props.confirm?.action || ''] || props.confirm?.action || '写入操作')

const priorityClass = computed(() => {
  const p = (props.confirm?.draft?.priority || '').toUpperCase()
  if (p === 'HIGH' || p === 'URGENT') return 'high'
  if (p === 'LOW') return 'low'
  return 'medium'
})
</script>

<style scoped>
.confirm-card {
  border-radius: var(--radius-md, 10px);
  border: 1px solid rgba(245, 158, 11, 0.45);
  background: linear-gradient(180deg, rgba(245, 158, 11, 0.07), transparent 40%), var(--bg-card, #12121a);
  padding: 14px 16px;
  animation: ccIn 0.35s ease;
  max-width: 560px;
}
@keyframes ccIn { from { opacity: 0; transform: translateY(8px) scale(0.98); } }
.confirm-card.cs-confirmed { border-color: rgba(16, 185, 129, 0.45); background: linear-gradient(180deg, rgba(16, 185, 129, 0.06), transparent 40%), var(--bg-card, #12121a); }
.confirm-card.cs-cancelled { border-color: var(--border-color, #252530); opacity: 0.7; }
.confirm-card.cs-failed { border-color: rgba(239, 68, 68, 0.5); }

.cc-head { display: flex; align-items: flex-start; gap: 10px; }
.cc-icon {
  width: 30px; height: 30px; border-radius: 9px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--warning-light, rgba(245, 158, 11, 0.15)); color: var(--warning, #f59e0b);
}
.cs-confirmed .cc-icon { background: var(--success-light, rgba(16, 185, 129, 0.15)); color: var(--success, #10b981); }
.cs-failed .cc-icon { background: var(--danger-light, rgba(239, 68, 68, 0.15)); color: var(--danger, #ef4444); }
.cc-title-wrap { flex: 1; min-width: 0; }
.cc-title { font-size: 13px; font-weight: 700; color: var(--text-primary, #f0f0f5); }
.cc-sub { font-size: 10.5px; color: var(--text-muted, #505060); margin-top: 2px; line-height: 1.5; }
.cc-state {
  font-size: 10px; font-weight: 600; padding: 2px 9px; border-radius: 999px; flex-shrink: 0;
  display: inline-flex; align-items: center; gap: 5px;
  background: var(--warning-light, rgba(245, 158, 11, 0.15)); color: var(--warning, #f59e0b);
}
.cs-confirmed .cc-state { background: var(--success-light, rgba(16, 185, 129, 0.15)); color: var(--success, #10b981); }
.cs-cancelled .cc-state { background: var(--bg-hover, #1a1a28); color: var(--text-muted, #505060); }
.cs-failed .cc-state { background: var(--danger-light, rgba(239, 68, 68, 0.15)); color: var(--danger, #ef4444); }
.cc-spin {
  width: 9px; height: 9px; border-radius: 50%;
  border: 2px solid rgba(245, 158, 11, 0.3); border-top-color: var(--warning, #f59e0b);
  animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.cc-body {
  margin-top: 11px; padding: 10px 12px; border-radius: 8px;
  background: var(--bg-app, #0a0a0f); border: 1px solid var(--border-light, #1f1f28);
  display: flex; flex-direction: column; gap: 7px;
}
.cc-row { display: flex; gap: 10px; font-size: 12px; line-height: 1.6; }
.cc-label { width: 62px; flex-shrink: 0; color: var(--text-muted, #505060); font-size: 11px; }
.cc-value { color: var(--text-primary, #f0f0f5); word-break: break-all; flex: 1; }
.cc-value.mono { font-family: ui-monospace, Consolas, monospace; color: var(--accent-secondary, #22d3ee); }
.prio {
  font-size: 10px; font-weight: 700; padding: 1px 8px; border-radius: 4px; letter-spacing: 0.5px;
}
.prio.high { background: var(--danger-light, rgba(239, 68, 68, 0.15)); color: var(--danger, #ef4444); }
.prio.medium { background: var(--warning-light, rgba(245, 158, 11, 0.15)); color: var(--warning, #f59e0b); }
.prio.low { background: var(--bg-hover, #1a1a28); color: var(--text-secondary, #a0a0b0); }

.cc-result {
  display: flex; align-items: flex-start; gap: 6px;
  margin-top: 10px; padding: 8px 11px; border-radius: 7px; font-size: 11.5px; line-height: 1.6;
  background: var(--success-light, rgba(16, 185, 129, 0.1)); color: var(--success, #10b981);
  border: 1px solid rgba(16, 185, 129, 0.25);
}
.cc-result .el-icon { margin-top: 3px; flex-shrink: 0; }
.cc-result.fail { background: var(--danger-light, rgba(239, 68, 68, 0.1)); color: var(--danger, #ef4444); border-color: rgba(239, 68, 68, 0.25); }

.cc-actions { display: flex; gap: 9px; margin-top: 12px; }
.cc-btn {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 8px 18px; border-radius: 8px; font-size: 12px; font-weight: 600;
  cursor: pointer; font-family: inherit; transition: all 0.15s ease;
  border: 1px solid var(--border-color, #252530);
  background: transparent; color: var(--text-secondary, #a0a0b0);
}
.cc-btn:hover:not(:disabled) { border-color: var(--text-muted, #505060); color: var(--text-primary, #f0f0f5); }
.cc-btn.primary {
  border: none; color: #fff;
  background: linear-gradient(135deg, #06b6d4, #0891b2);
  box-shadow: 0 3px 12px rgba(6, 182, 212, 0.35);
}
.cc-btn.primary:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 5px 16px rgba(6, 182, 212, 0.45); color: #fff; }
.cc-btn:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
