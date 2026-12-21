import { useEffect, useMemo, useState } from 'react'
import { api, errorMessage, type CheckNode, type Evidence, type ProbeInfo } from '../../api'
import { ScreenshotThumb } from '../Screenshot'
import { frameSelector } from './debugUtil'

const INTERACTIVE = new Set([
  'button', 'link', 'textbox', 'combobox', 'checkbox', 'radio', 'tab', 'menuitem', 'option', 'searchbox',
  'spinbutton', 'switch', 'listbox', 'menuitemcheckbox', 'menuitemradio', 'slider', 'treeitem',
])
const ARIA_LINE = /^(\s*)- ([a-z]+)(?: "((?:[^"\\]|\\.)*)")?.*?\[ref=((?:f\d+)?e\d+)\]/

export function probeSummary(p: ProbeInfo | undefined): string {
  if (!p) return ''
  if (p.error) return `定位出错：${p.error}`
  const parts: string[] = []
  if (p.frames_matched !== undefined) parts.push(`iframe ${p.frames_matched} 个`)
  if (p.frames_matched !== 0) parts.push(`匹配 ${p.count ?? 0} 个，可见 ${p.visible ?? 0} 个`)
  const samples = (p.samples ?? []).filter((s) => s.text || s.tag).slice(0, 3)
  if (samples.length)
    parts.push('样例：' + samples.map((s) => `<${s.tag ?? '?'}>${s.text ?? ''}${s.visible ? '' : '（不可见）'}`).join('；'))
  return parts.join(' · ')
}

export function CheckTree({ node, depth = 0 }: { node: CheckNode; depth?: number }) {
  if (node.error && !node.condition) return <div className="ck fail">计算失败：{node.error}</div>
  return (
    <>
      <div className={`ck ${node.result ? 'ok' : 'fail'}`} style={{ marginLeft: depth * 18 }}>
        <b>{node.result ? '✓' : '✗'}</b> {node.condition}
        {node.probe && <span className="ck-probe">{probeSummary(node.probe)}</span>}
        {node.url && <span className="ck-probe">当前网址 {node.url}</span>}
      </div>
      {node.children?.map((c, i) => <CheckTree key={i} node={c} depth={depth + 1} />)}
    </>
  )
}

function AriaView({
  text,
  pickable,
  onPick,
}: {
  text: string
  pickable: boolean
  onPick: (ref: string, role: string, name?: string) => void
}) {
  const [query, setQuery] = useState('')
  const lines = useMemo(() => text.split('\n'), [text])
  const shown = query.trim()
    ? lines.filter((l) => l.toLowerCase().includes(query.trim().toLowerCase()))
    : lines
  return (
    <>
      <div className="aria-bar">
        <input className="search" placeholder="搜索页面结构，如 Change、Card、iframe" value={query} onChange={(e) => setQuery(e.target.value)} />
        <span className="sub">
          {pickable ? '点击按钮、输入框等元素，自动推荐定位' : '执行暂停时，最新的页面结构可以点选元素'} · 共 {lines.length} 行
        </span>
      </div>
      <div className="aria">
        {shown.map((line, i) => {
          const m = line.match(ARIA_LINE)
          const role = m?.[2]
          const can = pickable && !!m && !!role && INTERACTIVE.has(role)
          return (
            <div
              key={i}
              className={`aria-line${can ? ' pick' : ''}`}
              onClick={can ? () => onPick(m![4], role!, m![3] || undefined) : undefined}
              title={can ? '点击生成定位' : undefined}
            >
              {line}
            </div>
          )
        })}
        {shown.length === 0 && <div className="sub">没有匹配的行</div>}
      </div>
    </>
  )
}

export function EvidenceView({
  executionId,
  ev,
  pickable,
  onPick,
  onUseFrame,
}: {
  executionId: string
  ev: Evidence
  pickable: boolean
  onPick: (ref: string, role: string, name?: string) => void
  onUseFrame?: (selector: string) => void
}) {
  const [aria, setAria] = useState<string | null>(null)
  const [ariaError, setAriaError] = useState<string | null>(null)

  useEffect(() => {
    setAria(null)
    setAriaError(null)
    if (!ev.aria_file) return
    let alive = true
    api
      .debugFile(executionId, ev.aria_file)
      .then((t) => alive && setAria(t))
      .catch((e) => alive && setAriaError(errorMessage(e)))
    return () => {
      alive = false
    }
  }, [executionId, ev.aria_file])

  const checks = Object.entries(ev.checks ?? {})
  const events = ev.events ?? []

  return (
    <>
      <div className="panel-head">
        <h2>
          {ev.seq === null ? '当前页面快照' : `第 ${ev.seq} 步 · ${ev.name || ev.step_id}`}
          {ev.type && <i className="step-type" style={{ marginLeft: 8 }}>{ev.type}</i>}
        </h2>
        <span className="sub">
          {ev.status}
          {ev.duration_ms !== undefined && ` · ${(ev.duration_ms / 1000).toFixed(1)}s`}
        </span>
      </div>
      {ev.error && <div className="alert red">{ev.error}</div>}
      <div className="kv">
        <div>
          <span>网址</span>
          <b className="mono">{ev.url || '—'}</b>
        </div>
        <div>
          <span>标题</span>
          <b>{ev.title || '—'}</b>
        </div>
      </div>
      {ev.screenshot && (
        <div style={{ marginTop: 10 }}>
          <ScreenshotThumb executionId={executionId} name={ev.screenshot} title={ev.name || '截图'} />
        </div>
      )}
      {ev.capture_error && <div className="sub">证据采集出错：{ev.capture_error}</div>}

      {checks.length > 0 && (
        <section className="dbg-sec">
          <h3>条件 / 定位逐项结果</h3>
          {checks.map(([k, node]) => (
            <div key={k} style={{ marginBottom: 8 }}>
              <div className="sub">{k}</div>
              <CheckTree node={node} />
            </div>
          ))}
        </section>
      )}

      {ev.frames && (
        <section className="dbg-sec">
          <h3>iframe 清单（{ev.frames.length}）</h3>
          {ev.frames.length === 0 ? (
            <div className="sub">页面上没有 iframe</div>
          ) : (
            <table className="dbg-table">
              <tbody>
                {ev.frames.map((f) => (
                  <tr key={f.index} className={f.visible === false ? 'muted' : ''}>
                    <td>#{f.index}</td>
                    <td>{f.visible === false ? '隐藏' : f.visible ? '可见' : '?'}</td>
                    <td className="mono">{frameSelector(f)}</td>
                    <td className="mono sub">{f.url}</td>
                    <td>
                      {onUseFrame && (
                        <button className="btn small" onClick={() => onUseFrame(frameSelector(f))}>
                          用作 frame
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      {events.length > 0 && (
        <section className="dbg-sec">
          <h3>浏览器事件（{events.length}）</h3>
          <div className="dbg-events">
            {events.slice(-60).map((e, i) => (
              <div key={i} className={e.kind.startsWith('console.error') || e.kind === 'pageerror' ? 'bad' : ''}>
                <code>{e.kind}</code> {e.text}
              </div>
            ))}
          </div>
        </section>
      )}

      {ev.aria_file && (
        <section className="dbg-sec">
          <h3>页面结构（ARIA，含 iframe 内容；输入框的值已隐藏）</h3>
          {ariaError ? (
            <div className="sub">加载失败：{ariaError}</div>
          ) : aria === null ? (
            <div className="sub">加载中…</div>
          ) : (
            <AriaView text={aria} pickable={pickable} onPick={onPick} />
          )}
        </section>
      )}
      {ev.aria_error && <div className="sub">页面结构抓取失败：{ev.aria_error}</div>}
      {!ev.full && (
        <div className="sub" style={{ marginTop: 12 }}>
          这一步只记录了网址和浏览器事件。失败、暂停、截图步骤和手动抓取时才会记录完整页面结构。
        </div>
      )}
    </>
  )
}
