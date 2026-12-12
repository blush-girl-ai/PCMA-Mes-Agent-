<script setup lang="ts">
import { ref, computed, onMounted, onActivated } from 'vue'
import { showToast, showSuccessToast } from 'vant'
import {
  getAlarms,
  ackAlarm,
  resolveAlarm,
  type AlarmEvent,
} from '@/api'
import { getUser } from '@/utils/auth'

const user = getUser() || {}
const userId = String(user.username || user.id || 'mobile-user')

const list = ref<AlarmEvent[]>([])
const loading = ref(false)
const activeTab = ref(0)

const detail = ref<AlarmEvent | null>(null)
const showDetail = ref(false)
const resolveRemarks = ref('')
const acting = ref(false)

const tabs = ['活动', '已确认', '已解决', '全部']

const levelTag: Record<string, { text: string; type: any; color: string }> = {
  CRITICAL: { text: '严重', type: 'danger', color: '#ee0a24' },
  WARNING: { text: '警告', type: 'warning', color: '#ff976a' },
  INFO: { text: '提示', type: 'primary', color: '#1989fa' },
}

const statusTag: Record<string, { text: string; type: any }> = {
  ACTIVE: { text: '活动', type: 'danger' },
  ACKNOWLEDGED: { text: '已确认', type: 'warning' },
  RESOLVED: { text: '已解决', type: 'success' },
}

const filtered = computed(() => {
  const byTab: Record<number, (a: AlarmEvent) => boolean> = {
    0: (a) => a.status === 'ACTIVE',
    1: (a) => a.status === 'ACKNOWLEDGED',
    2: (a) => a.status === 'RESOLVED',
    3: () => true,
  }
  const fn = byTab[activeTab.value] || byTab[3]
  return list.value.filter(fn)
})

function fmtTime(t?: string) {
  if (!t) return '-'
  return String(t).replace('T', ' ').slice(0, 19)
}

async function load() {
  loading.value = true
  try {
    const data = await getAlarms()
    list.value = Array.isArray(data) ? data : []
  } catch (e: any) {
    showToast(e?.message || '告警列表加载失败')
  } finally {
    loading.value = false
  }
}

function openDetail(a: AlarmEvent) {
  detail.value = a
  resolveRemarks.value = ''
  showDetail.value = true
}

async function onAck() {
  if (!detail.value) return
  acting.value = true
  try {
    await ackAlarm(detail.value.id, userId)
    showSuccessToast('已确认告警')
    showDetail.value = false
    await load()
  } catch (e: any) {
    showToast(e?.message || '确认失败')
  } finally {
    acting.value = false
  }
}

async function onResolve() {
  if (!detail.value) return
  if (!resolveRemarks.value.trim()) {
    showToast('请填写处理说明')
    return
  }
  acting.value = true
  try {
    await resolveAlarm(detail.value.id, userId, resolveRemarks.value.trim())
    showSuccessToast('告警已解决')
    showDetail.value = false
    await load()
  } catch (e: any) {
    showToast(e?.message || '解决失败')
  } finally {
    acting.value = false
  }
}

onMounted(load)
onActivated(load)
</script>

<template>
  <div class="page">
    <van-nav-bar title="告警处理" fixed placeholder safe-area-inset-top>
      <template #right>
        <van-icon name="replay" size="18" @click="load" />
      </template>
    </van-nav-bar>

    <van-tabs v-model:active="activeTab" sticky offset-top="46">
      <van-tab v-for="t in tabs" :key="t" :title="t" />
    </van-tabs>

    <van-loading v-if="loading" class="center-loading" size="22">加载中...</van-loading>
    <van-empty
      v-else-if="filtered.length === 0"
      image="search"
      :description="activeTab === 0 ? '当前无活动告警，产线运行平稳' : '暂无记录'"
    />
    <div v-else class="alarm-list">
      <div
        v-for="a in filtered"
        :key="a.id"
        class="alarm-card"
        :style="{ borderLeftColor: levelTag[a.level || '']?.color || '#c8c9cc' }"
        @click="openDetail(a)"
      >
        <div class="alarm-head">
          <van-tag :type="levelTag[a.level || '']?.type || 'default'">
            {{ levelTag[a.level || '']?.text || a.level || '未知' }}
          </van-tag>
          <span class="alarm-code">{{ a.alarmCode || `#${a.id}` }}</span>
          <van-tag :type="statusTag[a.status || '']?.type || 'default'" plain class="alarm-status">
            {{ statusTag[a.status || '']?.text || a.status }}
          </van-tag>
        </div>
        <div class="alarm-msg">{{ a.message || '（无描述）' }}</div>
        <div class="alarm-meta muted">
          {{ a.deviceName || a.deviceCode || '未知设备' }} · {{ fmtTime(a.occurrenceTime) }}
        </div>
      </div>
    </div>

    <van-popup v-model:show="showDetail" position="bottom" round :style="{ maxHeight: '80%' }">
      <div v-if="detail" class="detail">
        <div class="detail-title">
          告警详情
          <van-tag :type="levelTag[detail.level || '']?.type || 'default'" class="ml">
            {{ levelTag[detail.level || '']?.text || detail.level }}
          </van-tag>
        </div>
        <van-cell-group inset>
          <van-cell title="告警编码" :value="detail.alarmCode || `#${detail.id}`" />
          <van-cell title="类型" :value="detail.alarmType || '-'" />
          <van-cell title="设备" :value="`${detail.deviceName || '-'}（${detail.deviceCode || '-'}）`" />
          <van-cell title="发生时间" :value="fmtTime(detail.occurrenceTime)" />
          <van-cell title="状态">
            <template #value>
              <van-tag :type="statusTag[detail.status || '']?.type || 'default'">
                {{ statusTag[detail.status || '']?.text || detail.status }}
              </van-tag>
            </template>
          </van-cell>
          <van-cell title="描述" :label="detail.message || '-'" />
          <van-cell v-if="detail.ackUser" title="确认人" :value="`${detail.ackUser} · ${fmtTime(detail.ackTime)}`" />
          <van-cell v-if="detail.resolveUser" title="解决人" :value="`${detail.resolveUser} · ${fmtTime(detail.resolveTime)}`" />
        </van-cell-group>

        <template v-if="detail.status === 'ACTIVE'">
          <van-cell-group inset class="mt">
            <van-cell title="处理动作" label="确认表示已知晓，解决表示已完成处置" />
          </van-cell-group>
          <div class="detail-actions">
            <van-button type="warning" block round :loading="acting" @click="onAck">
              确认告警
            </van-button>
          </div>
        </template>

        <template v-if="detail.status === 'ACTIVE' || detail.status === 'ACKNOWLEDGED'">
          <van-cell-group inset class="mt">
            <van-field
              v-model="resolveRemarks"
              label="处理说明"
              type="textarea"
              rows="2"
              autosize
              placeholder="填写处置过程 / 根因，必填"
            />
          </van-cell-group>
          <div class="detail-actions">
            <van-button type="primary" block round :loading="acting" @click="onResolve">
              标记解决
            </van-button>
          </div>
        </template>
      </div>
    </van-popup>
  </div>
</template>

<style scoped>
.center-loading {
  display: flex;
  justify-content: center;
  padding: 30px 0;
}

.alarm-list {
  padding: 10px 12px;
}

.alarm-card {
  background: #fff;
  border-radius: 10px;
  border-left: 4px solid #c8c9cc;
  padding: 10px 12px;
  margin-bottom: 10px;
  box-shadow: 0 1px 4px rgba(100, 101, 102, 0.06);
}

.alarm-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.alarm-code {
  font-size: 13px;
  font-weight: 600;
  color: #323233;
}

.alarm-status {
  margin-left: auto;
}

.alarm-msg {
  font-size: 14px;
  color: #323233;
  margin: 6px 0 4px;
  word-break: break-all;
}

.alarm-meta {
  font-size: 12px;
}

.detail {
  padding: 16px 0 24px;
  overflow-y: auto;
  max-height: 80vh;
}

.detail-title {
  text-align: center;
  font-size: 16px;
  font-weight: 600;
  margin-bottom: 12px;
}

.ml {
  margin-left: 6px;
}

.mt {
  margin-top: 10px;
}

.detail-actions {
  margin: 14px 16px 0;
}
</style>
