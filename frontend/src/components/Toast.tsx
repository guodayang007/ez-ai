import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { ApiError } from '../api'

interface ToastItem {
  id: number
  text: string
  kind: 'info' | 'error'
  errors?: string[]
}

interface ToastApi {
  success: (text: string) => void
  error: (text: string, errors?: string[]) => void
  /** 统一处理接口错误：读取 detail（兼容 {message, errors}） */
  fromError: (e: unknown, prefix?: string) => void
}

const ToastContext = createContext<ToastApi | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const seq = useRef(0)

  const push = useCallback((item: Omit<ToastItem, 'id'>) => {
    const id = ++seq.current
    setItems((list) => [...list.slice(-3), { ...item, id }])
    const ttl = item.kind === 'error' ? 5000 : 2900
    window.setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), ttl)
  }, [])

  const api = useMemo<ToastApi>(
    () => ({
      success: (text) => push({ text, kind: 'info' }),
      error: (text, errors) => push({ text, kind: 'error', errors }),
      fromError: (e, prefix) => {
        if (e instanceof DOMException && e.name === 'AbortError') return
        const msg = e instanceof Error ? e.message : '未知错误'
        const errors = e instanceof ApiError ? e.errors : undefined
        push({ text: prefix ? `${prefix}：${msg}` : msg, kind: 'error', errors })
      },
    }),
    [push],
  )

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind === 'error' ? 'error' : ''}`}>
            {t.text}
            {t.errors && t.errors.length > 0 && (
              <ul>
                {t.errors.slice(0, 6).map((e, i) => (
                  <li key={i}>{e}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast 必须在 ToastProvider 内使用')
  return ctx
}
