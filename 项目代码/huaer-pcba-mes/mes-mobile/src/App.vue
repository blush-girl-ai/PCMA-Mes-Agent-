<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <router-view />
  <van-tabbar v-if="route.meta?.tab" route safe-area-inset-bottom fixed>
    <van-tabbar-item replace to="/home" icon="wap-home-o">工作台</van-tabbar-item>
    <van-tabbar-item replace to="/ai" icon="chat-o">AI 助手</van-tabbar-item>
    <van-tabbar-item replace to="/alarms" icon="warning-o">告警</van-tabbar-item>
    <van-tabbar-item replace to="/profile" icon="user-o">我的</van-tabbar-item>
  </van-tabbar>
</template>
