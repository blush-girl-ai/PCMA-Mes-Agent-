<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { showToast, showSuccessToast } from 'vant'
import {
  getTodayInspections,
  submitInspection,
  type InspectionTask,
} from '@/api'

const list = ref<InspectionTask[]>([])
const loading = ref(false)
const backendOffline = ref(false)

const showForm = ref(false)
const submitting = ref(false)

/** 后端契约：班次只能是 白班/夜班 */
const shifts = ['白班', '夜班']

interface FormRow {
  item: string
  standard: string
  actual: string
  result: string // OK / NG
}

const form = ref({
  deviceCode: '',
  shift: '白班',
  abnormalDesc: '',
  rows: [] as FormRow[],
})

const hasAbnormal = computed(() => form.value.rows.some((r) => r.result === 'NG'))

function norm(task: InspectionTask) {
  return {
    deviceCode: task.deviceCode || task.device_code || '-',
    deviceName: task.deviceName || task.device_name || '',
    shift: task.shift || '-',
    status: task.resultStatus || task.result_status || 'PENDING',
    inspector: task.inspector || '',
  }
}

const statusTag: Record<string, { text: string; type: any }> = {
  PENDING: { text: '待点检', type: 'warning' },
  NORMAL: { text: '正常', type: 'success' },
  ABNORMAL: { text: '异常', type: 'danger' },
}

async function load() {
  loading.value = true
  try {
    const data = await getTodayInspections()
    list.value = Array.isArray(data) ? data : []
    backendOffline.value = false
  } catch {
    list.value = []
    backendOffline.value = true
  } finally {
    loading.value = false
  }
}

function emptyRow(): FormRow {
  return { item: '', standard: '', actual: '', result: 'OK' }
}

/** 打开点检表：已有记录带出预置点检项，也可手动新增设备点检 */
function openForm(task?: InspectionTask) {
  let rows: FormRow[] = []
  const rawItems = task?.itemsJson ?? task?.items_json
  if (rawItems) {
    try {
      const parsed = typeof rawItems === 'string' ? JSON.parse(rawItems) : rawItems
      if (Array.isArray(parsed)) {
        rows = parsed.map((i: any) => ({
          item: i.item || '',
          standard: i.standard || '',
          actual: i.actual ?? '',
          result: i.result === 'NG' || i.result === 'ABNORMAL' ? 'NG' : 'OK',
        }))
      }
    } catch {
      rows = []
    }
  }
  if (rows.length === 0) rows = [emptyRow(), emptyRow(), emptyRow()]
  const n = task ? norm(task) : null
  form.value = {
    deviceCode: n?.deviceCode && n.deviceCode !== '-' ? n.deviceCode : '',
    shift: n?.shift && shifts.includes(n.shift) ? n.shift : '白班',
    abnormalDesc: '',
    rows,
  }
  showForm.value = true
}

function addRow() {
  form.value.rows.push(emptyRow())
}

function removeRow(idx: number) {
  form.value.rows.splice(idx, 1)
}

async function onSubmit() {
  const deviceCode = form.value.deviceCode.trim()
  if (!deviceCode) {
    showToast('请填写设备编码')
    return
  }
  const items = form.value.rows.filter((r) => r.item.trim())
  if (items.length === 0) {
    showToast('请至少填写一个点检项')
    return
  }
  const abnormal = items.some((r) => r.result === 'NG')
  if (abnormal && !form.value.abnormalDesc.trim()) {
    showToast('存在异常项时必须填写异常描述')
    return
  }
  submitting.value = true
  try {
    await submitInspection({
      deviceCode,
      shift: form.value.shift,
      itemsJson: JSON.stringify(
        items.map((r) => ({
          item: r.item.trim(),
          standard: r.standard || '',
          actual: String(r.actual ?? ''),
          result: r.result,
        }))
      ),
      resultStatus: abnormal ? 'ABNORMAL' : 'NORMAL',
      abnormalDesc: form.value.abnormalDesc.trim() || undefined,
    })
    showSuccessToast('点检已提交')
    showForm.value = false
    await load()
  } catch (e: any) {
    showToast(e?.message || '提交失败')
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page page--plain">
    <van-nav-bar
      title="设备点检"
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

    <van-notice-bar
      v-if="backendOffline"
      wrapable
      left-icon="info-o"
      text="点检服务暂不可用，请稍后重试或联系系统管理员。"
    />

    <div class="section-title">今日点检记录</div>
    <van-loading v-if="loading" class="center-loading" size="22">
      加载中...
    </van-loading>
    <van-empty
      v-else-if="list.length === 0"
      image="search"
      description="今日暂无点检记录"
    />
    <van-cell-group v-else inset>
      <van-cell
        v-for="(t, idx) in list"
        :key="t.id ?? idx"
        :title="`${norm(t).deviceCode}${norm(t).deviceName ? ' · ' + norm(t).deviceName : ''}`"
        :label="`班次：${norm(t).shift}${norm(t).inspector ? ' · 点检人：' + norm(t).inspector : ''}`"
        is-link
        @click="openForm(t)"
      >
        <template #value>
          <van-tag :type="statusTag[norm(t).status]?.type || 'default'">
            {{ statusTag[norm(t).status]?.text || norm(t).status }}
          </van-tag>
        </template>
      </van-cell>
    </van-cell-group>

    <div class="add-wrap">
      <van-button block round type="primary" plain icon="add-o" @click="openForm()">
        新增设备点检（手动输入设备码）
      </van-button>
    </div>

    <van-popup
      v-model:show="showForm"
      position="bottom"
      round
      :style="{ maxHeight: '86%' }"
    >
      <div class="form-pop">
        <div class="form-title">点检记录</div>
        <div class="form-body">
          <van-cell-group inset>
            <van-field
              v-model="form.deviceCode"
              label="设备编码"
              placeholder="如 SMT-01 / WAVE-02"
            />
            <van-cell title="班次" center>
              <template #value>
                <van-radio-group v-model="form.shift" direction="horizontal">
                  <van-radio v-for="s in shifts" :key="s" :name="s">{{ s }}</van-radio>
                </van-radio-group>
              </template>
            </van-cell>
          </van-cell-group>

          <div class="section-title">点检项 Checklist</div>
          <van-cell-group
            v-for="(row, idx) in form.rows"
            :key="idx"
            inset
            class="item-group"
          >
            <van-field v-model="row.item" :label="`项 ${idx + 1}`" placeholder="点检项名称，如 治具清洁">
              <template #button>
                <van-icon
                  v-if="form.rows.length > 1"
                  name="delete-o"
                  size="18"
                  color="#ee0a24"
                  @click="removeRow(idx)"
                />
              </template>
            </van-field>
            <van-field v-model="row.standard" label="标准" placeholder="标准 / 规格要求" />
            <van-field v-model="row.actual" label="实测值" placeholder="实测数值或状态描述" />
            <van-cell title="判定" center>
              <template #value>
                <van-radio-group v-model="row.result" direction="horizontal">
                  <van-radio name="OK">正常</van-radio>
                  <van-radio name="NG">异常</van-radio>
                </van-radio-group>
              </template>
            </van-cell>
          </van-cell-group>

          <div class="add-row">
            <van-button size="small" icon="plus" plain @click="addRow">
              添加点检项
            </van-button>
          </div>

          <van-cell-group v-if="hasAbnormal" inset>
            <van-field
              v-model="form.abnormalDesc"
              label="异常描述"
              type="textarea"
              rows="2"
              autosize
              placeholder="请描述异常现象与临时处置措施"
            />
          </van-cell-group>

          <div class="submit-wrap">
            <van-button
              block
              round
              type="primary"
              :loading="submitting"
              loading-text="提交中..."
              @click="onSubmit"
            >
              提交点检
            </van-button>
            <p class="muted tip">同设备 · 同日期 · 同班次重复提交将被服务端拒绝</p>
          </div>
        </div>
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

.add-wrap {
  margin: 18px 16px;
}

.form-pop {
  display: flex;
  flex-direction: column;
  max-height: 86vh;
}

.form-title {
  text-align: center;
  font-size: 16px;
  font-weight: 600;
  padding: 14px 0 6px;
  flex: none;
}

.form-body {
  overflow-y: auto;
  padding-bottom: 20px;
}

.item-group {
  margin-bottom: 10px;
}

.add-row {
  display: flex;
  justify-content: center;
  margin: 10px 0;
}

.submit-wrap {
  margin: 16px;
}

.tip {
  text-align: center;
  margin-top: 10px;
}
</style>
