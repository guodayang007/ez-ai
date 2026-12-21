import { useState } from 'react'
import { api, type CheckNode, type ExecResult, type FrameInfo, type PickResult, type Step, type Target } from '../../api'
import { useToast } from '../../components/Toast'
import { TargetEditor } from '../../workflows/fields'
import { describeTarget } from '../../workflows/stepMeta'
import { CheckTree, probeSummary } from './EvidenceView'
import { frameSelector, targetFilled } from './debugUtil'

/** 定位试验台：在暂停中的页面上试定位、点击、填写，不影响执行记录。 */
export function LocatorBench({
  executionId,
  live,
  frames,
  target,
  setTarget,
  pick,
  canUseInStep,
  onUseInStep,
  onPageChanged,
}: {
  executionId: string
  live: boolean
  frames: FrameInfo[]
  target: Target
  setTarget: (t: Target) => void
  pick: PickResult | null
  canUseInStep: boolean
  onUseInStep: (t: Target) => void
  onPageChanged: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState<string | null>(null)
  const [fillValue, setFillValue] = useState('')
  const [probe, setProbe] = useState<CheckNode | null>(null)
  const [exec, setExec] = useState<ExecResult | null>(null)

  const ready = live && targetFilled(target)

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name)
    try {
      await fn()
    } catch (e) {
      toast.fromError(e, '操作失败')
    } finally {
      setBusy(null)
    }
  }

  const doProbe = () =>
    run('probe', async () => {
      setExec(null)
      setProbe(await api.debugProbe(executionId, { target }))
    })

  const doExec = (label: string, step: Partial<Step>) =>
    run(label, async () => {
      setProbe(null)
      const r = await api.debugExec(executionId, { timeout_ms: 5000, ...step })
      setExec(r)
      onPageChanged()
    })

  const visibleFrames = [...frames].sort((a, b) => Number(b.visible === true) - Number(a.visible === true))

  return (
    <div className="card panel">
      <div className="panel-head">
        <h2>定位试验台</h2>
        <span className="sub">{live ? '在当前页面上试' : '执行暂停时可用'}</span>
      </div>

      {pick && (
        <div className="dbg-sec" style={{ marginTop: 0 }}>
          <h3>点选元素的推荐定位</h3>
          {pick.error && <div className="sub">{pick.error}</div>}
          {pick.candidates.map((c, i) => {
            const unique = c.probe.count === 1 && c.probe.visible === 1
            return (
              <div key={i} className="cand">
                <div>
                  <span className={`tag ${unique ? 'green' : 'amber'}`}>{unique ? '唯一' : `${c.probe.count ?? 0} 个`}</span>{' '}
                  <span className="mono">{describeTarget(c.target)}</span>
                  {c.target.frame && <div className="sub mono">frame {c.target.frame}</div>}
                  <div className="sub">{probeSummary(c.probe)}</div>
                </div>
                <button className="btn small" onClick={() => setTarget(c.target)}>
                  使用
                </button>
              </div>
            )
          })}
        </div>
      )}

      <TargetEditor label="定位" value={target} onChange={setTarget} />
      {visibleFrames.length > 0 && (
        <div className="field">
          <label>从页面的 iframe 里选 frame</label>
          <select
            value=""
            onChange={(e) => {
              const v = e.target.value
              setTarget({ ...target, frame: v === '__none' ? undefined : v })
            }}
          >
            <option value="">选择 iframe…</option>
            <option value="__none">不在 iframe 里（清空 frame）</option>
            {visibleFrames.map((f) => (
              <option key={f.index} value={frameSelector(f)}>
                {f.visible === false ? '（隐藏）' : ''}
                {frameSelector(f)}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="actions" style={{ flexWrap: 'wrap', gap: 8 }}>
        <button className="btn primary" disabled={!ready || !!busy} onClick={doProbe}>
          {busy === 'probe' ? '查找中…' : '试定位'}
        </button>
        <button
          className="btn"
          disabled={!ready || !!busy}
          onClick={() => doExec('wait', { type: 'wait_for', condition: { visible: target } })}
        >
          等待出现
        </button>
        <button className="btn" disabled={!ready || !!busy} onClick={() => doExec('click', { type: 'click', target })}>
          {busy === 'click' ? '点击中…' : '点击它'}
        </button>
        <button className="btn" disabled={!canUseInStep || !targetFilled(target)} onClick={() => onUseInStep(target)}>
          填入选中的步骤
        </button>
      </div>
      <div className="field">
        <label>填写测试值（只用测试数据，不要填真实卡号）</label>
        <div className="inline">
          <input value={fillValue} onChange={(e) => setFillValue(e.target.value)} placeholder="例如 4242 4242 4242 4242" />
          <button
            className="btn"
            style={{ flex: '0 0 auto' }}
            disabled={!ready || !!busy}
            onClick={() => doExec('fill', { type: 'fill', target, value: fillValue })}
          >
            填写
          </button>
        </div>
      </div>

      {probe && (
        <div className="dbg-result">
          <CheckTree node={probe} />
        </div>
      )}
      {exec && (
        <div className={`dbg-result ${exec.ok ? '' : 'bad'}`}>
          <b>{exec.ok ? '✓ 已执行' : '✗ 失败'}</b> {exec.message}
          <div className="sub">页面现场已更新，见左侧“当前页面快照”。</div>
        </div>
      )}
    </div>
  )
}
