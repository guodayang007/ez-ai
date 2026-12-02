import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { USER_IDS } from '../api'
import { useUser } from '../user/UserContext'
import { Empty } from './States'

interface NavItem {
  to: string
  label: string
  ico: string
  admin?: boolean
}

const NAV: { section: string; items: NavItem[] }[] = [
  {
    section: '工作台',
    items: [
      { to: '/overview', label: '总览', ico: '◫', admin: true },
      { to: '/workflows', label: '编排管理', ico: '⌘', admin: true },
      { to: '/executions', label: '执行记录', ico: '↗' },
    ],
  },
  {
    section: '消费端',
    items: [
      { to: '/catalog', label: '编排市场', ico: '▦' },
      { to: '/points', label: '积分流水', ico: '✦' },
      { to: '/payment-profile', label: '支付资料', ico: '▣' },
    ],
  },
  { section: '系统', items: [{ to: '/settings', label: '设置', ico: '⚙' }] },
]

const CRUMBS: [RegExp, string][] = [
  [/^\/overview/, '总览'],
  [/^\/workflows\/.+/, '编排编辑'],
  [/^\/workflows/, '编排管理'],
  [/^\/executions\/.+/, '执行详情'],
  [/^\/executions/, '执行记录'],
  [/^\/catalog/, '编排市场'],
  [/^\/points/, '积分流水'],
  [/^\/payment-profile/, '支付资料'],
  [/^\/settings/, '设置'],
]

export function homePath(userId: string) {
  return userId === USER_IDS.admin ? '/overview' : '/catalog'
}

export function Layout() {
  const { userId, isAdmin, me, setUserId } = useUser()
  const location = useLocation()
  const navigate = useNavigate()
  const [sideOpen, setSideOpen] = useState(false)
  // 切换视图：先导航（可能被“未保存修改”拦截），导航成功后再切换用户
  const pending = useRef<{ id: string; path: string } | null>(null)

  useEffect(() => {
    setSideOpen(false)
    const p = pending.current
    pending.current = null
    if (p && p.path === location.pathname) setUserId(p.id)
  }, [location.pathname, setUserId])

  const onRoleChange = (id: string) => {
    const path = homePath(id)
    if (location.pathname === path) {
      setUserId(id)
      return
    }
    pending.current = { id, path }
    navigate(path)
  }

  const crumb = CRUMBS.find(([re]) => re.test(location.pathname))?.[1] ?? ''
  const name = me?.display_name ?? (userId === USER_IDS.admin ? '管理员' : '演示用户')
  const initial = name.slice(0, 1)

  return (
    <div className="layout">
      <aside className={`side ${sideOpen ? 'open' : ''}`}>
        <div className="brand">
          <div className="logo">F</div>
          <span>FlowPilot</span>
        </div>
        {NAV.map((group) => {
          const items = group.items.filter((i) => !i.admin || isAdmin)
          if (items.length === 0) return null
          return (
            <div key={group.section}>
              <div className="section">{group.section}</div>
              {items.map((item) => (
                <NavLink key={item.to} to={item.to} className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}>
                  <span className="ico">{item.ico}</span>
                  {item.label}
                </NavLink>
              ))}
            </div>
          )
        })}
        <div className="side-bottom">
          <div className="profile">
            <div className="avatar">{initial}</div>
            <div>
              <b style={{ fontSize: 12 }}>{name}</b>
              <div className="sub">{isAdmin ? '管理员账户' : '普通用户'}</div>
            </div>
          </div>
        </div>
      </aside>
      <div className={`side-mask ${sideOpen ? 'show' : ''}`} onClick={() => setSideOpen(false)} />
      <main className="main">
        <div className="top">
          <div className="top-left">
            <button className="menu-btn" aria-label="展开菜单" onClick={() => setSideOpen((v) => !v)}>
              ☰
            </button>
            <div className="crumb">
              FlowPilot　/　<b>{crumb}</b>
            </div>
          </div>
          <div className="topright">
            <select className="role" value={userId} onChange={(e) => onRoleChange(e.target.value)}>
              <option value={USER_IDS.admin}>管理员视图</option>
              <option value={USER_IDS.user}>用户视图</option>
            </select>
            <div className="avatar sm" title={name}>
              {initial}
            </div>
          </div>
        </div>
        {/* 切换用户时整体重建页面，避免沿用上一个身份的数据 */}
        <div key={userId}>
          <Outlet />
        </div>
      </main>
    </div>
  )
}

export function AdminOnly({ children }: { children: ReactNode }) {
  const { isAdmin } = useUser()
  if (!isAdmin) {
    return (
      <div className="card">
        <Empty>该页面仅管理员可见，请在右上角切换到“管理员视图”。</Empty>
      </div>
    )
  }
  return <>{children}</>
}
