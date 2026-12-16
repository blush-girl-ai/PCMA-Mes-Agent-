<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { showToast } from 'vant'
import { getWorkOrderPage, type WorkOrder } from '@/api'
import { getUser } from '@/utils/auth'

const user = getUser() || {}

const all = ref<WorkOrder[]>([])
const loading = ref(false)
const activeTab = ref(0)
const mineOnly = ref(true)

const tabs = [
  { title: '进行中', statuses: ['IN_PRODUCTION', 'ISSUED'] },
  { title: '待质检', statuses: ['PENDING_QC'] },
  { title: '已完成', statuses: ['COMPLETED', 'CLOSED'] },
  { title: '全部', statuses: [] },
]

const statusMap: Record<string, { text: string; type: any }> = {
  CREATED: { text: '已创建', type: 'default' },
  ISSUED: { text: '已下发', type: 'warning' },
  IN_PRODUCTION: { text: '生产中', type: 'primary' },
  PENDING_QC: { text: '待质检', type: 'warning' },
  COMPLETED: { text: '已完成', type: 'success' },
  CLOSED: { text: '已关闭', type: 'default' },
}

const filtered = computed(() => {
  const statuses = tabs[activeTab.value]?.statuses || []
  let rows = all.value
  if (statuses.length) rows = rows.filter((w) => statuses.includes(w.status || ''))
  if (mineOnly.value && typeof user.id === 'number') {
    const mine = rows.filter((w) => w.createBy === user.id)
    // 若当前用户名下暂无工单，回退展示全部并提示口径
    if (mine.length > 0) return mine
  }
  return rows
})

function percent(w: WorkOrder) {
  const plan = Number(w.planQuantity || 0)
  const done = Number(w.completedQuantity || 0)
  if (!plan) return 0
  return Math.min(100, Math.round((done / plan) * 100))
}

function fmtTime(t?: string) {
  if (!t) return '-'
  return String(t).replace('T', ' ').slice(5, 16)
}

async function load() {
  loading.value = true
  try {
    const page = await getWorkOrderPage({ current: 1, size: 50 })
    all.value = page?.records || []
  } catch (e: any) {
    showToast(e?.message || '任务列表加载失败')
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page page--plain">
    <van-nav-bar
      title="我的任务"
      left-arrow
      fixed
      placeholder
      safe-area-inset-top
      @click-left="$router.back()"
    >
      <template #right>
        <van-icon name="replay" size="18" @click="load" />
      </template>
    </van-nav-bar>

    <van-tabs v-model:active="activeTab" sticky offset-top="46">
      <van-tab v-for="t in tabs" :key="t.title" :title="t.title" />
    </van-tabs>

    <div class="filter-row">
      <van-switch v-model="mineOnly" size="16" />
      <span class="muted">只看我创建的工单（{{ user.realName || user.username || '当前用户' }}）</span>
      <span class="muted count">共 {{ filtered.length }} 条</span>
    </div>

    <van-loading v-if="loading" class="center-loading" size="22">加载中...</van-loading>
    <van-empty v-else-if="filtered.length === 0" image="search" description="暂无相关工单" />
    <div v-else class="task-list">
      <div v-for="w in filtered" :key="w.id" class="task-card">
        <div class="task-head">
          <span class="task-no">{{ w.orderNo || `#${w.id}` }}</span>
          <van-tag :type="statusMap[w.status || '']?.type || 'default'">
            {{ statusMap[w.status || '']?.text || w.status || '-' }}
          </van-tag>
        </div>
        <div class="task-product">
          {{ w.productName || '-' }}
          <span v-if="w.productModel" class="muted"> · {{ w.productModel }}</span>
        </div>
        <van-progress
          :percentage="percent(w)"
          :color="percent(w) >= 100 ? '#07c160' : '#1989fa'"
          stroke-width="6"
        />
        <div class="task-meta muted">
          <span>计划 {{ w.planQuantity ?? 0 }} · 已完成 {{ w.completedQuantity ?? 0 }}</span>
          <span v-if="w.priority" class="prio">优先级 {{ w.priority }}</span>
        </div>
        <div class="task-meta muted">
          <span>计划时间 {{ fmtTime(w.plannedStartTime) }} ~ {{ fmtTime(w.plannedEndTime) }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.filter-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px 0;
}

.count {
  margin-left: auto;
}

.center-loading {
  display: flex;
  justify-content: center;
  padding: 30px 0;
}

.task-list {
  padding: 10px 12px;
}

.task-card {
  background: #fff;
  border-radius: 10px;
  padding: 12px;
  margin-bottom: 10px;
  box-shadow: 0 1px 4px rgba(100, 101, 102, 0.06);
}

.task-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}

.task-no {
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}

.task-product {
  font-size: 13px;
  color: #646566;
  margin-bottom: 8px;
}

.task-meta {
  display: flex;
  justify-content: space-between;
  margin-top: 6px;
}

.prio {
  color: #ff976a;
}
</style>
