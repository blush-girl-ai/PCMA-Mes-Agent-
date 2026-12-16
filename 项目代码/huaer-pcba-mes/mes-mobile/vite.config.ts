/**
 * Vite 配置 — 华尔 PCBA MES · 移动端
 * dev server 固定 3001；/api 代理到网关（默认 http://localhost:9090，取自 .env 的 VITE_API_BASE），
 * /ai 代理到 AI 服务（默认 http://localhost:8087，取自 VITE_AI_BASE），避免浏览器 CORS。
 * 生产构建后由 nginx 承担同样的反代职责（见 nginx.conf）。
 */
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget = env.VITE_API_BASE || 'http://localhost:9090'
  const aiTarget = env.VITE_AI_BASE || 'http://localhost:8087'

  return {
    plugins: [vue()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      port: 3001,
      host: true,
      proxy: {
        // 网关：路径原样透传（/api/auth/login → gateway /api/auth/login）
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        },
        // AI 服务：去掉 /ai 前缀（/ai/api/v1/agent/stream → :8087/api/v1/agent/stream）
        // 注意 key 带尾斜杠：避免拦截 SPA 路由 /ai（AI 助手页）
        '/ai/': {
          target: aiTarget,
          changeOrigin: true,
          rewrite: (p: string) => p.replace(/^\/ai/, ''),
        },
      },
    },
    build: {
      chunkSizeWarningLimit: 1200,
    },
  }
})
