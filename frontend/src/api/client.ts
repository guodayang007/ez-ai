// 类型化 fetch 封装：统一前缀 /api，自动携带 X-User-Id，统一解析错误。

export const USER_IDS = { admin: 'admin', user: 'demo-user' } as const
const USER_KEY = 'flowpilot.userId'

export function getUserId(): string {
  try {
    return localStorage.getItem(USER_KEY) || USER_IDS.admin
  } catch {
    return USER_IDS.admin
  }
}

export function storeUserId(id: string) {
  try {
    localStorage.setItem(USER_KEY, id)
  } catch {
    /* 忽略存储不可用 */
  }
}

export class ApiError extends Error {
  status: number
  errors: string[]
  constructor(status: number, message: string, errors: string[] = []) {
    super(message)
    this.status = status
    this.errors = errors
  }
}

/** 兼容 {"detail":"..."}、{"detail":{"message","errors"}} 以及 FastAPI 默认的校验错误数组 */
function parseError(status: number, body: unknown): ApiError {
  const fallback = `请求失败（HTTP ${status}）`
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return new ApiError(status, detail)
    if (Array.isArray(detail)) {
      const msgs = detail.map((d) =>
        d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d),
      )
      return new ApiError(status, '请求参数不合法', msgs)
    }
    if (detail && typeof detail === 'object') {
      const d = detail as { message?: unknown; errors?: unknown }
      const errors = Array.isArray(d.errors) ? d.errors.map(String) : []
      return new ApiError(status, typeof d.message === 'string' ? d.message : fallback, errors)
    }
  }
  if (status === 403) return new ApiError(status, '没有权限执行此操作')
  if (status === 404) return new ApiError(status, '资源不存在')
  if (status >= 500) return new ApiError(status, '服务器内部错误，请稍后再试')
  return new ApiError(status, fallback)
}

interface RequestOptions {
  body?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
}

async function rawRequest(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { 'X-User-Id': getUserId(), ...opts.headers }
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, '无法连接服务器，请确认后端已启动')
  }
  if (!res.ok) {
    let body: unknown = null
    try {
      body = await res.json()
    } catch {
      /* 非 JSON 错误体 */
    }
    throw parseError(res.status, body)
  }
  return res
}

export async function request<T>(method: string, path: string, opts?: RequestOptions): Promise<T> {
  const res = await rawRequest(method, path, opts)
  if (res.status === 204) return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

export async function requestText(path: string): Promise<string> {
  const res = await rawRequest('GET', path)
  return res.text()
}

export async function requestBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  const res = await rawRequest('GET', path, { signal })
  return res.blob()
}

export const http = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>('GET', path, { signal }),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    request<T>('POST', path, { body: body ?? {}, headers }),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, { body }),
  del: <T = void>(path: string) => request<T>('DELETE', path),
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.message
  return '未知错误'
}

/** 生成幂等键：优先 crypto.randomUUID（需安全上下文），否则退化为 getRandomValues 拼装 v4 UUID */
export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  const b = crypto.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}
