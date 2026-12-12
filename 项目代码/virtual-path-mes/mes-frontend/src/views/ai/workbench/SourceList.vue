<template>
  <div v-if="sources?.length" class="src-wrap">
    <div class="src-head" @click="allOpen = !allOpen">
      <el-icon :size="12"><Collection /></el-icon>
      <span>引用来源 · {{ sources.length }}</span>
      <el-icon class="src-chev" :class="{ rot: allOpen }" :size="11"><ArrowRight /></el-icon>
    </div>
    <div v-if="allOpen" class="src-list">
      <div v-for="s in sources" :key="s.key" class="src-item" :class="{ open: s.expanded }">
        <div class="src-line" @click="s.expanded = !s.expanded">
          <span class="src-doc"><el-icon :size="11"><Document /></el-icon>{{ s.title || '未命名文档' }}</span>
          <span v-if="s.category" class="src-cat">{{ s.category }}</span>
          <span v-if="pageText(s)" class="src-page">{{ pageText(s) }}</span>
          <el-icon class="src-chev" :class="{ rot: s.expanded }" :size="11"><ArrowRight /></el-icon>
        </div>
        <div v-if="s.expanded" class="src-parent">
          <div v-if="s.parentId" class="src-parent-label">
            父块上下文 <code>{{ s.parentId }}</code>
          </div>
          <div class="src-parent-text">{{ s.parentContent || s.snippet || '父块内容暂缺（需重建知识索引后生效）' }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { Collection, Document, ArrowRight } from '@element-plus/icons-vue'
import type { SourceItem } from './types'

defineProps<{ sources?: SourceItem[] | null }>()

const allOpen = ref(true)

/** 页码展示：优先区间 pages，其次单页 page */
function pageText(s: SourceItem): string {
  const pages = s?.pages
  if (Array.isArray(pages) && pages.length === 2 && pages[0] != null && pages[1] != null && pages[0] !== pages[1]) {
    return `P${pages[0]}-${pages[1]}`
  }
  if (s?.page != null) return `P${s.page}`
  if (Array.isArray(pages) && pages[0] != null) return `P${pages[0]}`
  return ''
}
</script>

<style scoped>
.src-wrap { margin-top: 10px; }
.src-head {
  display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
  font-size: 11px; font-weight: 600; color: var(--text-muted, #505060);
  padding: 3px 0; user-select: none;
}
.src-head:hover { color: var(--accent-secondary, #22d3ee); }
.src-chev { transition: transform 0.2s ease; }
.src-chev.rot { transform: rotate(90deg); }
.src-list { display: flex; flex-direction: column; gap: 5px; margin-top: 6px; }
.src-item {
  border: 1px solid var(--border-light, #1f1f28); border-radius: 7px;
  background: var(--bg-app, #0a0a0f); overflow: hidden;
}
.src-item.open { border-color: rgba(6, 182, 212, 0.3); }
.src-line {
  display: flex; align-items: center; gap: 7px;
  padding: 6px 9px; cursor: pointer; font-size: 11px;
}
.src-line:hover { background: var(--bg-hover, #1a1a28); }
.src-doc {
  display: inline-flex; align-items: center; gap: 5px;
  color: var(--text-primary, #f0f0f5); font-weight: 500; flex: 1; min-width: 0;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.src-doc .el-icon { color: var(--info, #06b6d4); flex-shrink: 0; }
.src-cat {
  font-size: 9.5px; padding: 1px 6px; border-radius: 4px; flex-shrink: 0;
  background: var(--bg-hover, #1a1a28); color: var(--text-muted, #505060);
}
.src-page {
  font-size: 9.5px; padding: 1px 6px; border-radius: 4px; flex-shrink: 0;
  font-family: ui-monospace, Consolas, monospace; font-weight: 700;
  background: var(--info-light, rgba(6, 182, 212, 0.15)); color: var(--info, #06b6d4);
}
.src-parent { padding: 0 10px 9px; }
.src-parent-label {
  font-size: 9.5px; color: var(--text-muted, #505060); margin-bottom: 4px;
  display: flex; align-items: center; gap: 5px;
}
.src-parent-label code {
  font-family: ui-monospace, Consolas, monospace;
  background: var(--bg-hover, #1a1a28); padding: 0 5px; border-radius: 3px;
  color: var(--accent-secondary, #22d3ee);
}
.src-parent-text {
  font-size: 11px; line-height: 1.7; color: var(--text-secondary, #a0a0b0);
  max-height: 160px; overflow-y: auto; white-space: pre-wrap; word-break: break-all;
  padding: 7px 9px; border-radius: 6px;
  background: var(--bg-card, #12121a); border: 1px solid var(--border-light, #1f1f28);
}
</style>
