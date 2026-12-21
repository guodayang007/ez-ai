import { useState } from 'react'

/** 浏览器画面：容器里的 Camoufox 跑在虚拟显示器上，经 noVNC 嵌入页面，可直接看、也可直接操作（处理验证码等）。 */
export function novncUrl(): string {
  return `${window.location.protocol}//${window.location.hostname}:1023/vnc.html`
}

export function LiveBrowser({ active, note }: { active: boolean; note?: string }) {
  const [open, setOpen] = useState(true)
  const [interactive, setInteractive] = useState(false)
  const src = `${novncUrl()}?autoconnect=true&reconnect=true&reconnect_delay=1000&resize=scale&show_dot=true&view_only=${interactive ? 'false' : 'true'}`
  return (
    <div className="card panel live-browser">
      <div className="panel-head">
        <h2>
          浏览器实时画面 {active ? <span className="tag green">运行中</span> : <span className="tag gray">浏览器已关闭</span>}
        </h2>
        <div className="actions" style={{ alignItems: 'center' }}>
          {open && (
            <label className="checkbox" title="允许在画面里点击、输入，例如处理验证码">
              <input type="checkbox" checked={interactive} onChange={(e) => setInteractive(e.target.checked)} />
              允许操作
            </label>
          )}
          <a className="btn small" href={novncUrl() + '?autoconnect=true&resize=scale'} target="_blank" rel="noreferrer">
            新窗口打开
          </a>
          <button className="btn small" onClick={() => setOpen(!open)}>
            {open ? '收起' : '展开'}
          </button>
        </div>
      </div>
      {open &&
        (active ? (
          <>
            {note && <div className="sub" style={{ marginBottom: 8 }}>{note}</div>}
            <iframe key={src} className="live-frame" src={src} title="浏览器实时画面" />
          </>
        ) : (
          <div className="sub">
            执行结束后浏览器会关闭。想在结束后继续看页面，模拟运行时勾选“走完后保持浏览器打开”；想看清每一步，勾选“观察模式”。
          </div>
        ))}
    </div>
  )
}
