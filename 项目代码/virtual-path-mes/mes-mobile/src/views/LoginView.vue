<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import { login, getUserInfo } from '@/api'
import {
  setToken,
  setUser,
  getRememberedUsername,
  setRememberedUsername,
} from '@/utils/auth'

const router = useRouter()
const route = useRoute()

const username = ref(getRememberedUsername())
const password = ref('')
const remember = ref(!!getRememberedUsername())
const loading = ref(false)

/** 常用账号快速填充（账号由管理员统一开通） */
const quickAccounts = [
  { label: '管理员', username: 'admin' },
  { label: '生产主管', username: 'zhangsan' },
  { label: '操作员', username: 'lisi' },
  { label: '质检员', username: 'wangwu' },
  { label: '工程师', username: 'zhaoliu' },
]

function fillAccount(acc: { username: string }) {
  username.value = acc.username
  password.value = 'admin123'
}

async function onSubmit() {
  if (!username.value || !password.value) {
    showToast('请输入账号和密码')
    return
  }
  loading.value = true
  try {
    const data = await login(username.value.trim(), password.value)
    if (!data?.token) throw new Error('登录响应缺少 token')
    setToken(data.token)
    setRememberedUsername(remember.value ? username.value.trim() : null)
    try {
      const info = await getUserInfo()
      setUser(info)
    } catch {
      setUser({ username: username.value.trim() })
    }
    showToast({ message: '登录成功', position: 'top' })
    const redirect = (route.query.redirect as string) || '/home'
    router.replace(redirect)
  } catch (e: any) {
    showToast(e?.message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="brand">
      <div class="brand-logo">华</div>
      <h1>华尔 PCBA MES</h1>
      <p>智控平台 · 移动端</p>
    </div>

    <van-form class="login-form" @submit="onSubmit">
      <van-cell-group inset>
        <van-field
          v-model="username"
          name="username"
          label="账号"
          placeholder="请输入账号"
          autocomplete="username"
          clearable
        />
        <van-field
          v-model="password"
          type="password"
          name="password"
          label="密码"
          placeholder="请输入密码"
          autocomplete="current-password"
          clearable
        />
      </van-cell-group>

      <div class="form-options">
        <van-checkbox v-model="remember" shape="square" icon-size="16px">
          记住登录（本机缓存凭据，弱网可离线打开）
        </van-checkbox>
      </div>

      <div class="login-btn-wrap">
        <van-button
          round
          block
          type="primary"
          native-type="submit"
          :loading="loading"
          loading-text="登录中..."
        >
          登 录
        </van-button>
      </div>
    </van-form>

    <div class="quick">
      <div class="quick-label">常用账号 · 点击填充</div>
      <div class="quick-chips">
        <span
          v-for="acc in quickAccounts"
          :key="acc.username"
          class="quick-chip"
          :class="{ active: username === acc.username }"
          @click="fillAccount(acc)"
        >
          {{ acc.label }} <em>{{ acc.username }}</em>
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  background: linear-gradient(160deg, #1989fa 0%, #0b5cab 45%, #f7f8fa 45.1%);
  padding-top: 12vh;
  box-sizing: border-box;
}

.brand {
  text-align: center;
  color: #fff;
  margin-bottom: 28px;
}

.brand-logo {
  width: 56px;
  height: 56px;
  line-height: 56px;
  margin: 0 auto 10px;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.18);
  border: 1px solid rgba(255, 255, 255, 0.5);
  font-size: 28px;
  font-weight: 700;
}

.brand h1 {
  font-size: 22px;
  margin: 0 0 4px;
  letter-spacing: 2px;
}

.brand p {
  margin: 0;
  font-size: 13px;
  opacity: 0.85;
  letter-spacing: 4px;
}

.login-form {
  padding: 0 8px;
}

.form-options {
  margin: 14px 24px 0;
  font-size: 12px;
  color: #646566;
}

.login-btn-wrap {
  margin: 20px 16px 0;
}

.quick {
  margin: 26px 24px 0;
  text-align: center;
}

.quick-label {
  font-size: 12px;
  color: #969799;
  margin-bottom: 10px;
}

.quick-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
}

.quick-chip {
  font-size: 12px;
  color: #646566;
  background: #fff;
  border: 1px solid #ebedf0;
  border-radius: 999px;
  padding: 5px 12px;
}

.quick-chip.active {
  color: #1989fa;
  border-color: #1989fa;
}

.quick-chip em {
  font-style: normal;
  color: #969799;
  margin-left: 2px;
}
</style>
