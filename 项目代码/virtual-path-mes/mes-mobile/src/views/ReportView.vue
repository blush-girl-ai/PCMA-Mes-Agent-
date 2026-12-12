<script setup lang="ts">
import { ref, computed, onUnmounted } from 'vue'
import { showToast, showSuccessToast, showDialog } from 'vant'
import { Html5Qrcode } from 'html5-qrcode'
import { getWorkOrderPage, submitReport, type WorkOrder } from '@/api'

/* ===== 扫码 ===== */
const scanning = ref(false)
const scanError = ref('')
let scanner: Html5Qrcode | null = null
let lastScanned = ''

async function startScan() {
  if (scanning.value) return
  scanError.value = ''
  try {
    scanner = new Html5Qrcode('qr-reader')
    await scanner.start(
      { facingMode: 'environment' },
      { fps: 10, qrbox: { width: 220, height: 220 } },
      (text) => onScanText(text),
      () => {} // 单帧识别失败忽略
    )
    scanning.value = true
  } catch (e: any) {
    scanError.value = '无法调起摄像头，请使用下方手动输入编码'
    scanning.value = false
    scanner = null
  }
}

async function stopScan() {
  if (!scanner) return
  try {
    await scanner.stop()
    scanner.clear()
  } catch {
    /* 已停止 */
  }
  scanner = null
  scanning.value = false
}

function onScanText(text: string) {
  const code = (text || '').trim()
  if (!code || code === lastScanned) return
  lastScanned = code
  stopScan()
  lookupByCode(code)
}

onUnmounted(() => {
  stopScan()
})

/* ===== 手输编码 ===== */
const manualCode = ref('')

function onManualSubmit() {
  const code = manualCode.value.trim()
  if (!code) {
    showToast('请输入工单号或设备码')
    return
  }
  lookupByCode(code)
}

/* ===== 工单查询与报工 ===== */
const searching = ref(false)
const candidates = ref<WorkOrder[]>([])
const showPicker = ref(false)
const selected = ref<WorkOrder | null>(null)

const qualified = ref<string>('')
const defective = ref<string>('')
const remark = ref('')
const submitting = ref(false)

const reportTotal = computed(() => {
  const q = Number(qualified.value || 0)
  const d = Number(defective.value || 0)
  return (isNaN(q) ? 0 : q) + (isNaN(d) ? 0 : d)
})

const statusMap: Record<string, { text: string; type: any }> = {
  CREATED: { text: '已创建', type: 'default' },
  ISSUED: { text: '已下发', type: 'warning' },
  IN_PRODUCTION: { text: '生产中', type: 'primary' },
  PENDING_QC: { text: '待质检', type: 'warning' },
  COMPLETED: { text: '已完成', type: 'success' },
  CLOSED: { text: '已关闭', type: 'default' },
}

async function lookupByCode(code: string) {
  searching.value = true
  selected.value = null
  try {
    const page = await getWorkOrderPage({ current: 1, size: 10, keyword: code })
    const records = page?.records || []
    if (records.length === 0) {
      candidates.value = []
      showToast(`未找到与「${code}」相关的工单`)
    } else if (records.length === 1) {
      selectOrder(records[0])
    } else {
      candidates.value = records
      showPicker.value = true
    }
  } catch (e: any) {
    showToast(e?.message || '查询工单失败')
  } finally {
    searching.value = false
  }
}

function selectOrder(order: WorkOrder) {
  selected.value = order
  showPicker.value = false
  qualified.value = ''
  defective.value = ''
  remark.value = ''
}

async function onSubmit() {
  if (!selected.value) {
    showToast('请先扫码或输入编码定位工单')
    return
  }
  const q = Number(qualified.value || 0)
  const d = Number(defective.value || 0)
  if (isNaN(q) || isNaN(d) || q < 0 || d < 0) {
    showToast('请输入正确的合格数 / 不合格数')
    return
  }
  if (reportTotal.value < 1) {
    showToast('报工数量必须大于 0')
    return
  }
  submitting.value = true
  try {
    await submitReport({
      workOrderId: selected.value.id,
      reportQuantity: reportTotal.value,
      qualifiedQuantity: q,
      defectiveQuantity: d,
      remark: remark.value || undefined,
    })
    showSuccessToast('报工成功')
    await showDialog({
      title: '报工已提交',
      message: `工单 ${selected.value.orderNo || selected.value.id}\n合格 ${q} · 不合格 ${d}`,
      confirmButtonText: '继续报工',
    })
    selected.value = null
    manualCode.value = ''
  } catch (e: any) {
    // 同批次重复提交时，由服务端幂等校验返回错误提示
    showDialog({
      title: '报工未通过',
      message: e?.message || '提交失败，请稍后重试',
    })
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="page page--plain">
    <van-nav-bar
      title="扫码报工"
      left-arrow
      fixed
      placeholder
      safe-area-inset-top
      @click-left="$router.back()"
    />

    <div class="section-title">扫描工单 / 设备二维码</div>
    <div class="scan-box">
      <div id="qr-reader" class="qr-reader"></div>
      <div v-if="!scanning" class="scan-mask">
        <van-icon name="scan" size="40" color="#c8c9cc" />
        <p class="muted">摄像头未开启</p>
      </div>
    </div>
    <div class="scan-actions">
      <van-button
        v-if="!scanning"
        type="primary"
        size="small"
        icon="scan"
        @click="startScan"
      >
        开启摄像头扫码
      </van-button>
      <van-button v-else type="danger" size="small" icon="cross" @click="stopScan">
        停止扫码
      </van-button>
    </div>
    <p v-if="scanError" class="scan-error">{{ scanError }}</p>

    <div class="section-title">手动输入编码</div>
    <van-cell-group inset>
      <van-field
        v-model="manualCode"
        label="编码"
        placeholder="工单号 / 设备码"
        clearable
        @keyup.enter="onManualSubmit"
      >
        <template #button>
          <van-button size="small" type="primary" :loading="searching" @click="onManualSubmit">
            查询
          </van-button>
        </template>
      </van-field>
    </van-cell-group>

    <template v-if="selected">
      <div class="section-title">工单信息</div>
      <van-cell-group inset>
        <van-cell title="工单号" :value="selected.orderNo || '-'" />
        <van-cell title="产品" :value="selected.productName || '-'" />
        <van-cell title="型号" :value="selected.productModel || '-'" />
        <van-cell title="计划 / 已完成" :value="`${selected.planQuantity ?? 0} / ${selected.completedQuantity ?? 0}`" />
        <van-cell title="状态" center>
          <template #value>
            <van-tag :type="statusMap[selected.status || '']?.type || 'default'">
              {{ statusMap[selected.status || '']?.text || selected.status || '-' }}
            </van-tag>
          </template>
        </van-cell>
      </van-cell-group>

      <div class="section-title">填写报工数量</div>
      <van-cell-group inset>
        <van-field
          v-model="qualified"
          type="digit"
          label="合格数"
          placeholder="本次合格数量"
        />
        <van-field
          v-model="defective"
          type="digit"
          label="不合格数"
          placeholder="本次不合格数量"
        />
        <van-cell title="报工合计" :value="String(reportTotal)" />
        <van-field
          v-model="remark"
          label="备注"
          type="textarea"
          rows="2"
          autosize
          maxlength="200"
          show-word-limit
          placeholder="选填：异常说明、批次信息等"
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
          提交报工
        </van-button>
      </div>
    </template>

    <van-popup v-model:show="showPicker" position="bottom" round>
      <div class="picker">
        <div class="picker-title">找到多个工单，请选择</div>
        <van-cell
          v-for="c in candidates"
          :key="c.id"
          :title="c.orderNo || `#${c.id}`"
          :label="`${c.productName || '-'} · 计划 ${c.planQuantity ?? 0}`"
          is-link
          @click="selectOrder(c)"
        >
          <template #value>
            <van-tag :type="statusMap[c.status || '']?.type || 'default'" plain>
              {{ statusMap[c.status || '']?.text || c.status }}
            </van-tag>
          </template>
        </van-cell>
      </div>
    </van-popup>
  </div>
</template>

<style scoped>
.scan-box {
  position: relative;
  margin: 0 16px;
  min-height: 200px;
  border-radius: 10px;
  background: #fff;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.qr-reader {
  width: 100%;
}

.qr-reader :deep(video) {
  border-radius: 10px;
}

.scan-mask {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: #fff;
}

.scan-actions {
  display: flex;
  justify-content: center;
  margin-top: 10px;
}

.scan-error {
  margin: 8px 16px 0;
  font-size: 12px;
  color: #ff976a;
  text-align: center;
}

.submit-wrap {
  margin: 18px 16px;
}

.picker {
  padding: 16px 0 24px;
}

.picker-title {
  text-align: center;
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 8px;
}
</style>
