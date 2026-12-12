import { get, post } from './request'

/* ===== 认证（mes-auth，经网关 /api/auth/**） ===== */

export function login(username: string, password: string) {
  return post<{ token: string }>('/auth/login', { username, password })
}

export function getUserInfo() {
  return get<any>('/auth/info')
}

/* ===== 告警（mes-dashboard AlarmController，经网关 /api/alarm/**） ===== */

export interface AlarmEvent {
  id: number
  alarmCode?: string
  message?: string
  level?: string // CRITICAL / WARNING / INFO
  alarmType?: string
  deviceCode?: string
  deviceName?: string
  status?: string // ACTIVE / ACKNOWLEDGED / RESOLVED
  occurrenceTime?: string
  ackTime?: string
  ackUser?: string
  resolveTime?: string
  resolveUser?: string
  remarks?: string
}

export function getAlarms() {
  return get<AlarmEvent[]>('/alarm')
}

export function getActiveAlarmCount() {
  return get<number>('/alarm/count/active')
}

export function ackAlarm(alarmId: number, userId: string) {
  return post<void>(`/alarm/${alarmId}/ack`, null, { userId })
}

export function resolveAlarm(alarmId: number, userId: string, remarks: string) {
  return post<void>(`/alarm/${alarmId}/resolve`, null, { userId, remarks })
}

/* ===== 工单（mes-workorder，经网关 /api/workorder/**） ===== */

export interface WorkOrder {
  id: number
  orderNo?: string
  productName?: string
  productModel?: string
  planQuantity?: number
  completedQuantity?: number
  status?: string // CREATED/ISSUED/IN_PRODUCTION/PENDING_QC/COMPLETED/CLOSED
  priority?: string
  plannedStartTime?: string
  plannedEndTime?: string
  remark?: string
  createBy?: number
}

export interface PageResult<T> {
  total: number
  records: T[]
  current: number
  size: number
  pages: number
}

export function getWorkOrderPage(params: {
  current?: number
  size?: number
  status?: string
  keyword?: string
}) {
  return get<PageResult<WorkOrder>>('/workorder/page', params)
}

/** 提交报工：reportQuantity = 合格数 + 不合格数（后端校验 ≥1） */
export function submitReport(data: {
  workOrderId: number
  reportQuantity: number
  qualifiedQuantity?: number
  defectiveQuantity?: number
  remark?: string
}) {
  return post<any>('/workorder/report', data)
}

/* ===== 设备点检（mes-dashboard InspectionController，/api/dashboard/inspections/**） ===== */

export interface InspectionItem {
  item: string
  standard: string
  actual: string
  result: string // OK / NG
}

export interface InspectionTask {
  id?: number | string
  planCode?: string
  deviceCode?: string
  device_code?: string
  deviceName?: string
  device_name?: string
  inspectionDate?: string
  shift?: string // 白班 / 夜班
  inspector?: string
  itemsJson?: string
  items_json?: string
  resultStatus?: string // NORMAL / ABNORMAL
  result_status?: string
  abnormalDesc?: string
  [key: string]: any
}

export function getTodayInspections() {
  return get<InspectionTask[]>('/dashboard/inspections/today')
}

/** 提交点检记录；同设备+同日期+同班次重复提交由服务端拒绝 */
export function submitInspection(data: {
  deviceCode: string
  shift: string
  itemsJson: string
  resultStatus: string
  abnormalDesc?: string
  inspector?: string
  planCode?: string
}) {
  return post<number>('/dashboard/inspections', data)
}
