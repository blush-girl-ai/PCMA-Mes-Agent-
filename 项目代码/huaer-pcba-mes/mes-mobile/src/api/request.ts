/**
 * axios 实例 — 统一携带 JWT、解包 {code,message,data}、401 跳登录。
 * baseURL 使用相对路径 /api：dev 由 vite 代理到网关（:9090），
 * 生产由容器内 nginx 反代到 mes-gateway:9090，两端均无 CORS 问题。
 */
import axios from 'axios'
import { getToken, removeToken, clearUser } from '@/utils/auth'

const service = axios.create({
  baseURL: '/api',
  timeout: 20000,
})

service.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

function toLogin() {
  removeToken()
  clearUser()
  if (window.location.pathname !== '/login') {
    window.location.href = '/login'
  }
}

service.interceptors.response.use(
  (response) => {
    const res = response.data
    if (!res || typeof res !== 'object') return res
    const code = res.code ?? res.status
    if (code === undefined || code === null || isNaN(code)) return res
    if (code === 200 || code === 0) {
      // 直接解包，业务层拿到 data 本体
      return res.data
    }
    if (code === 401) toLogin()
    const err = new Error(res.message || `请求失败 (code: ${code})`) as Error & {
      code?: number
    }
    err.code = code
    return Promise.reject(err)
  },
  (error) => {
    const response = error.response
    if (response) {
      if (response.status === 401) {
        toLogin()
        return Promise.reject(new Error('登录已过期，请重新登录'))
      }
      let message: string
      const data = response.data
      if (data && typeof data === 'object') {
        message = data.message || data.msg || `请求失败 (HTTP ${response.status})`
      } else if (response.status === 404) {
        message = '接口不存在 (HTTP 404)，对应服务可能尚未上线'
      } else {
        message = `服务暂时不可用 (HTTP ${response.status})`
      }
      return Promise.reject(new Error(message))
    }
    const isTimeout =
      error.code === 'ECONNABORTED' || /timeout/i.test(error.message || '')
    return Promise.reject(
      new Error(
        isTimeout ? '请求超时，请检查网络或后端服务' : '无法连接到服务器，请检查网络'
      )
    )
  }
)

/** GET，返回已解包的 data */
export function get<T = any>(url: string, params?: Record<string, any>): Promise<T> {
  return service.get(url, { params }) as unknown as Promise<T>
}

/** POST，返回已解包的 data */
export function post<T = any>(url: string, data?: any, params?: Record<string, any>): Promise<T> {
  return service.post(url, data, { params }) as unknown as Promise<T>
}

export default service
