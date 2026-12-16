<script setup lang="ts">
import { ref, onMounted, onActivated } from 'vue'
import { useRouter } from 'vue-router'
import { showConfirmDialog, showToast } from 'vant'
import { getUserInfo } from '@/api'
import { getUser, setUser, removeToken, clearUser } from '@/utils/auth'

const router = useRouter()
const user = ref<any>(getUser() || {})

async function refreshUser() {
  try {
    const info = await getUserInfo()
    if (info) {
      user.value = info
      setUser(info)
    }
  } catch {
    /* 离线时沿用本地缓存的用户信息 */
  }
}

async function onLogout() {
  try {
    await showConfirmDialog({ title: '退出登录', message: '确定退出当前账号？' })
  } catch {
    return
  }
  removeToken()
  clearUser()
  showToast('已退出登录')
  router.replace('/login')
}

onMounted(refreshUser)
onActivated(refreshUser)
</script>

<template>
  <div class="page">
    <van-nav-bar title="我的" fixed placeholder safe-area-inset-top />

    <div class="user-card">
      <van-icon name="manager" size="46" color="#fff" />
      <div class="user-info">
        <div class="user-name">
          {{ user.realName || user.nickname || user.username || '未登录' }}
        </div>
        <div class="user-sub">
          {{ user.position || user.department || '生产执行' }}
          <template v-if="user.username"> · {{ user.username }}</template>
        </div>
      </div>
    </div>

    <van-cell-group inset class="mt">
      <van-cell
        title="我的任务"
        icon="todo-list-o"
        is-link
        to="/tasks"
        label="按当前用户过滤的工单列表"
      />
      <van-cell
        title="设备点检"
        icon="passed"
        is-link
        to="/inspection"
        label="今日点检计划与记录提交"
      />
      <van-cell
        title="扫码报工"
        icon="scan"
        is-link
        to="/report"
        label="扫工单码 / 设备码快速报工"
      />
    </van-cell-group>

    <van-cell-group inset class="mt">
      <van-cell title="应用" value="华尔 PCBA MES · 移动端" />
      <van-cell title="版本" value="v1.0.0" />
      <van-cell title="离线缓存" label="登录凭据与用户资料缓存在本机，弱网环境可直接打开常用页面" />
    </van-cell-group>

    <div class="logout-wrap">
      <van-button block round type="danger" plain @click="onLogout">
        退出登录
      </van-button>
    </div>
  </div>
</template>

<style scoped>
.user-card {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 12px 16px 0;
  padding: 18px 16px;
  border-radius: 12px;
  background: linear-gradient(120deg, #1989fa, #0b5cab);
  color: #fff;
}

.user-name {
  font-size: 18px;
  font-weight: 600;
}

.user-sub {
  font-size: 12px;
  opacity: 0.85;
  margin-top: 4px;
}

.mt {
  margin-top: 12px;
}

.logout-wrap {
  margin: 22px 16px;
}
</style>
