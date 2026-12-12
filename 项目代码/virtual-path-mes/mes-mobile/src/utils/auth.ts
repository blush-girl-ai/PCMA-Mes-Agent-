/**
 * 本地凭据与用户信息缓存（离线缓存口径：token 与用户资料落 localStorage，
 * 弱网/重开企业微信 H5 时无需重新登录）。
 */
const TOKEN_KEY = 'mes-mobile-token'
const USER_KEY = 'mes-mobile-user'
const REMEMBER_KEY = 'mes-mobile-remember'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function removeToken() {
  localStorage.removeItem(TOKEN_KEY)
}

export function getUser(): any | null {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function setUser(user: any) {
  localStorage.setItem(USER_KEY, JSON.stringify(user || {}))
}

export function clearUser() {
  localStorage.removeItem(USER_KEY)
}

export function getRememberedUsername(): string {
  return localStorage.getItem(REMEMBER_KEY) || ''
}

export function setRememberedUsername(username: string | null) {
  if (username) localStorage.setItem(REMEMBER_KEY, username)
  else localStorage.removeItem(REMEMBER_KEY)
}
