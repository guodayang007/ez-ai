import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, getUserId, storeUserId, USER_IDS, type User } from '../api'

interface UserContextValue {
  userId: string
  /** 视图角色：由当前用户 id 推断（admin 为管理员视图），/me 返回后以接口为准 */
  isAdmin: boolean
  me: User | null
  setUserId: (id: string) => void
  refreshMe: () => Promise<void>
}

const UserContext = createContext<UserContextValue | null>(null)

export function UserProvider({ children }: { children: ReactNode }) {
  const [userId, setUserIdState] = useState(getUserId)
  const [me, setMe] = useState<User | null>(null)

  const refreshMe = useCallback(async () => {
    try {
      const u = await api.me()
      if (u.id === getUserId()) setMe(u)
    } catch {
      /* 后端未启动时保持为空，页面各自展示错误 */
    }
  }, [])

  useEffect(() => {
    setMe(null)
    void refreshMe()
  }, [userId, refreshMe])

  const setUserId = useCallback((id: string) => {
    storeUserId(id)
    setUserIdState(id)
  }, [])

  const isAdmin = me ? me.role === 'admin' : userId === USER_IDS.admin

  return (
    <UserContext.Provider value={{ userId, isAdmin, me, setUserId, refreshMe }}>{children}</UserContext.Provider>
  )
}

export function useUser(): UserContextValue {
  const ctx = useContext(UserContext)
  if (!ctx) throw new Error('useUser 必须在 UserProvider 内使用')
  return ctx
}
