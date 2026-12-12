<script setup lang="ts">
import { ref, onMounted, onActivated } from 'vue'
import { useRouter } from 'vue-router'
import {
  getWorkOrderPage,
  getActiveAlarmCount,
  getTodayInspections,
} from '@/api'
import { getUser } from '@/utils/auth'

const router = useRouter()
const user = getUser() || {}

const todoCount = ref<number | null>(null)
const alarmCount = ref<number | null>(null)
const inspectionText = ref('加载中...')
const loading = ref(false)

const entries = [
  { title: '扫码报工', icon: 'scan', color: '#1989fa', path: '/report' },
  { title: '设备点检', icon: 'passed', color: '#07c160', path: '/inspection' },
  { title: '告警处理', icon: 'warning-o', color: '#ff976a', path: '/alarms' },
  { title: '我的任务', icon: 'todo-list-o', color: '#7232dd', path: '/tasks' },
]

async function loadOverview() {
  loading.value = true
  // 待办工单：已下发 + 生产中
  const [issued, inProd] = await Promise.allSettled([
    getWorkOrderPage({ current: 1, size: 1, status: 'ISSUED' }),
    getWorkOrderPage({ current: 1, size: 1, status: 'IN_PRODUCTION' }),
  ])
  let total = 0
  let ok = false
  if (issued.status === 'fulfilled') {
    total += Number(issued.value?.total || 0)
    ok = true
  }
  if (inProd.status === 'fulfilled') {
    total += Number(inProd.value?.total || 0)
    ok = true
  }
  todoCount.value = ok ? total : null

  const alarmRes = await getActiveAlarmCount().catch(() => null)
  alarmCount.value = alarmRes === null ? null : Number(alarmRes)

  const insp = await getTodayInspections().catch(() => null)
  if (!insp || !Array.isArray(insp)) {
    inspectionText.value = '不可用'
  } else if (insp.length === 0) {
    inspectionText.value = '暂无记录'
  } else {
    const ab = insp.filter((i: any) => {
      const s = i.resultStatus || i.result_status
      return s === 'ABNORMAL'
    }).length
    inspectionText.value = ab > 0 ? `完成${insp.length} 异常${ab}` : `完成 ${insp.length} 项`
  }
  loading.value = false
}

onMounted(loadOverview)
onActivated(loadOverview)
</script>

<template>
  <div class="page">
    <van-nav-bar title="工作台" fixed placeholder safe-area-inset-top>
      <template #right>
        <van-icon name="replay" size="18" @click="loadOverview" />
      </template>
    </van-nav-bar>

    <div class="hello">
      <div class="hello-text">
        <p class="hello-hi">
          你好，{{ user.realName || user.nickname || user.username || '同事' }}
        </p>
        <p class="hello-sub">华尔 PCBA MES · 移动端</p>
      </div>
      <van-tag v-if="loading" type="primary" plain>刷新中</van-tag>
    </div>

    <div class="overview">
      <div class="ov-card">
        <div class="ov-num">{{ todoCount ?? '—' }}</div>
        <div class="ov-label">待办工单</div>
      </div>
      <div class="ov-card">
        <div class="ov-num" :class="{ danger: (alarmCount ?? 0) > 0 }">
          {{ alarmCount ?? '—' }}
        </div>
        <div class="ov-label">活动告警</div>
      </div>
      <div class="ov-card">
        <div class="ov-num small">{{ inspectionText }}</div>
        <div class="ov-label">今日点检</div>
      </div>
    </div>

    <div class="section-title">快捷入口</div>
    <van-grid :column-num="4" :border="false" class="entries">
      <van-grid-item
        v-for="e in entries"
        :key="e.path"
        :icon="e.icon"
        :text="e.title"
        :icon-color="e.color"
        @click="router.push(e.path)"
      />
    </van-grid>

    <van-cell-group inset class="notice">
      <van-cell
        title="生产动态"
        icon="volume-o"
        label="当日批次须结批；扫码报工后数据实时同步至 MES 看板"
      />
    </van-cell-group>
  </div>
</template>

<style scoped>
.hello {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px 6px;
}

.hello-hi {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: #323233;
}

.hello-sub {
  margin: 4px 0 0;
  font-size: 12px;
  color: #969799;
}

.overview {
  display: flex;
  gap: 10px;
  padding: 8px 16px 0;
}

.ov-card {
  flex: 1;
  background: #fff;
  border-radius: 10px;
  padding: 14px 6px;
  text-align: center;
  box-shadow: 0 1px 4px rgba(100, 101, 102, 0.06);
}

.ov-num {
  font-size: 22px;
  font-weight: 700;
  color: #1989fa;
  line-height: 1.3;
}

.ov-num.small {
  font-size: 15px;
  line-height: 2;
}

.ov-num.danger {
  color: #ee0a24;
}

.ov-label {
  font-size: 12px;
  color: #969799;
  margin-top: 2px;
}

.entries {
  margin: 0 8px;
  border-radius: 10px;
  overflow: hidden;
}

.notice {
  margin-top: 16px;
}
</style>
