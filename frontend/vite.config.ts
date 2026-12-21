import { defineConfig, type Connect, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// 本项目所有服务只允许使用 1020–1025 端口：后端 1020，前端开发 1021，前端预览 1022
const ALLOWED = { min: 1020, max: 1025 }

function port(name: string, fallback: number): number {
  const raw = process.env[name]
  const value = raw ? Number(raw) : fallback
  if (!Number.isInteger(value) || value < ALLOWED.min || value > ALLOWED.max) {
    throw new Error(`${name}=${raw} 超出允许的端口范围 ${ALLOWED.min}–${ALLOWED.max}`)
  }
  return value
}

const apiPort = port('EZ_AI_PORT', 1020)
// /api 代理目标：本机运行时是 127.0.0.1，Docker 里由 compose 设为 http://backend:1020
const apiUrl = process.env.EZ_AI_API_URL || `http://127.0.0.1:${apiPort}`
// Docker 里关闭来源 IP 校验：容器看到的来源是 Docker 网关，本机限制由端口只映射到宿主 127.0.0.1 保证
const localOnlyEnabled = process.env.EZ_AI_LOCAL_ONLY !== '0'

// macOS 上普通用户不能把 1024 以下端口绑定到 127.0.0.1，只能监听全部地址（0.0.0.0）。
// 这里拒绝非本机请求，效果等同只监听本机；否则局域网请求会经 /api 代理以本机身份到达后端。
function isLoopback(address: string | undefined): boolean {
  if (!address) return false
  const ip = address.startsWith('::ffff:') ? address.slice(7) : address
  return ip === '::1' || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(ip)
}

const localOnly: Connect.NextHandleFunction = (req, res, next) => {
  if (isLoopback(req.socket.remoteAddress)) return next()
  res.statusCode = 403
  res.setHeader('Content-Type', 'text/plain; charset=utf-8')
  res.end('只允许本机访问')
}

function localOnlyPlugin(): Plugin {
  return {
    name: 'ez-ai-local-only',
    configureServer(server) {
      server.middlewares.use(localOnly)
      // HMR 的 WebSocket 升级请求不经过中间件，单独拦截
      server.httpServer?.on('upgrade', (req, socket) => {
        if (!isLoopback(req.socket.remoteAddress)) socket.destroy()
      })
    },
    configurePreviewServer(server) {
      server.middlewares.use(localOnly)
    },
  }
}

export default defineConfig({
  plugins: [...(localOnlyEnabled ? [localOnlyPlugin()] : []), react()],
  server: {
    host: '0.0.0.0',
    port: port('EZ_AI_FRONTEND_PORT', 1021),
    strictPort: true, // 端口被占用时直接报错，不自动换到范围外的端口
    proxy: {
      '/api': {
        target: apiUrl,
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: '0.0.0.0',
    port: port('EZ_AI_PREVIEW_PORT', 1022),
    strictPort: true,
  },
})
