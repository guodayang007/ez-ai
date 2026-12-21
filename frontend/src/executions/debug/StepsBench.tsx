import { useState } from 'react'
import type { Definition, ExecutionStep, Step, StepStatus, StepType, StepTypeMeta } from '../../api'
import { useToast } from '../../components/Toast'
import { StepStatusTag } from '../../components/tags'
import { StepConfigForm } from '../../workflows/StepConfigForm'
import { defaultStepFields, describeStep, renameStepRefs, uniqueStepId } from '../../workflows/stepMeta'

/** 编排步骤：改步骤、设断点、从任意一步继续、保存为编排草稿。 */
export function StepsBench({
  definition,
  setDefinition,
  dirty,
  stepTypes,
  runs,
  pausedStep,
  canContinue,
  breakpoints,
  setBreakpoints,
  selectedId,
  setSelectedId,
  busy,
  onContinue,
  onSaveDraft,
  onReset,
}: {
  definition: Definition
  setDefinition: (d: Definition) => void
  dirty: boolean
  stepTypes: StepTypeMeta[]
  runs: ExecutionStep[]
  pausedStep: string | null
  canContinue: boolean
  breakpoints: Set<string>
  setBreakpoints: (b: Set<string>) => void
  selectedId: string | null
  setSelectedId: (id: string | null) => void
  busy: string | null
  onContinue: (fromStep: string | null, stepMode?: boolean) => void
  onSaveDraft: () => void
  onReset: () => void
}) {
  const toast = useToast()
  const [newType, setNewType] = useState<StepType>('click')
  const steps = definition.steps
  const selected = steps.find((s) => s.id === selectedId) ?? null
  const lastRun = (id: string) => [...runs].reverse().find((r) => r.step_id === id)
  const metaOf = (t: string) => stepTypes.find((m) => m.type === t)

  const updateSteps = (fn: (s: Step[]) => Step[]) => setDefinition({ ...definition, steps: fn(steps) })
  const patch = (id: string, p: Partial<Step>) =>
    updateSteps((list) =>
      list.map((s) => {
        if (s.id !== id) return s
        const n = { ...s, ...p } as Step
        for (const k of Object.keys(p) as (keyof Step)[]) if (p[k] === undefined) delete n[k]
        return n
      }),
    )
  const rename = (oldId: string, newId: string) => {
    if (!newId || steps.some((s) => s.id === newId)) {
      toast.error(newId ? `步骤 ID “${newId}” 已存在` : '步骤 ID 不能为空')
      return false
    }
    updateSteps((list) => renameStepRefs(list, oldId, newId))
    setSelectedId(newId)
    return true
  }
  const insert = () => {
    const step: Step = { id: uniqueStepId(newType, steps), type: newType, name: metaOf(newType)?.label ?? newType, ...defaultStepFields(newType) }
    updateSteps((list) => {
      const i = list.findIndex((s) => s.id === selectedId)
      const copy = [...list]
      copy.splice(i >= 0 ? i + 1 : copy.length, 0, step)
      return copy
    })
    setSelectedId(step.id)
  }
  const remove = (id: string) => {
    updateSteps((list) => list.filter((s) => s.id !== id))
    setSelectedId(null)
  }
  const toggleBp = (id: string, on: boolean) => {
    const next = new Set(breakpoints)
    if (on) next.add(id)
    else next.delete(id)
    setBreakpoints(next)
  }

  return (
    <div className="card panel">
      <div className="panel-head">
        <h2>编排步骤{dirty && <span className="tag amber" style={{ marginLeft: 8 }}>有未应用的修改</span>}</h2>
        <span className="sub">勾选“断”在该步执行前暂停</span>
      </div>

      <div className="dbg-steps">
        {steps.map((s, i) => {
          const run = lastRun(s.id)
          return (
            <div
              key={s.id}
              className={`dbg-step${s.id === selectedId ? ' sel' : ''}${s.id === pausedStep ? ' paused' : ''}`}
              onClick={() => setSelectedId(s.id)}
            >
              <label className="checkbox" onClick={(e) => e.stopPropagation()} title="断点：执行前暂停">
                <input type="checkbox" checked={breakpoints.has(s.id)} onChange={(e) => toggleBp(s.id, e.target.checked)} />断
              </label>
              <span className="idx">{i + 1}</span>
              <div className="body">
                <div>
                  {s.id === pausedStep && <span className="tag amber">暂停在此</span>} {s.name || s.id}{' '}
                  <i className="step-type">{s.type}</i>
                </div>
                <div className="sub">{s.id} · {describeStep(s)}</div>
              </div>
              {run && <StepStatusTag status={run.status as StepStatus} />}
            </div>
          )
        })}
      </div>

      <div className="actions" style={{ flexWrap: 'wrap', gap: 8, marginTop: 12 }}>
        {canContinue && (
          <>
            <button className="btn primary" disabled={!!busy || !pausedStep} onClick={() => onContinue(null)}>
              {busy === 'continue' ? '提交中…' : dirty ? '应用修改并重试暂停的步骤' : '重试暂停的步骤'}
            </button>
            <button
              className="btn"
              disabled={!!busy || !pausedStep}
              title="执行暂停的这一步，然后在下一步之前再次暂停"
              onClick={() => onContinue(null, true)}
            >
              只执行一步
            </button>
            <button className="btn" disabled={!!busy || !selected} onClick={() => selected && onContinue(selected.id)}>
              从选中步骤继续{dirty ? '（应用修改）' : ''}
            </button>
            <button
              className="btn"
              disabled={!!busy || !selected}
              title="从选中步骤开始，每执行一步暂停一次"
              onClick={() => selected && onContinue(selected.id, true)}
            >
              从选中步骤单步
            </button>
          </>
        )}
        <button className="btn" disabled={!!busy} onClick={onSaveDraft}>
          {busy === 'save' ? '保存中…' : '保存到编排草稿'}
        </button>
        {dirty && (
          <button className="btn ghost" disabled={!!busy} onClick={onReset}>
            撤销修改
          </button>
        )}
      </div>
      {canContinue && !pausedStep && (
        <div className="sub" style={{ marginTop: 8 }}>
          流程已走完，浏览器保持打开。选中一步后点“从选中步骤继续”可以重新执行；点上方“结束调试”关闭浏览器。
        </div>
      )}
      {!canContinue && (
        <div className="sub" style={{ marginTop: 8 }}>
          浏览器已关闭。修改后点“保存到编排草稿”，再点上方“重新调试运行”验证。
        </div>
      )}

      {selected ? (
        <div className="dbg-sec">
          <h3 style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span>编辑步骤：{selected.name || selected.id}</span>
            <button className="btn danger small" onClick={() => remove(selected.id)}>
              删除此步
            </button>
          </h3>
          <StepConfigForm
            key={selected.id}
            step={selected}
            steps={steps}
            inputs={definition.inputs}
            meta={metaOf(selected.type)}
            onChange={(p) => patch(selected.id, p)}
            onRename={(id) => rename(selected.id, id)}
          />
        </div>
      ) : (
        <div className="sub" style={{ marginTop: 12 }}>点击步骤进行编辑。</div>
      )}
      <div className="field">
        <label>在{selected ? '选中步骤之后' : '末尾'}插入新步骤</label>
        <div className="inline">
          <select value={newType} onChange={(e) => setNewType(e.target.value as StepType)}>
            {stepTypes.map((t) => (
              <option key={t.type} value={t.type}>
                {t.label}（{t.type}）
              </option>
            ))}
          </select>
          <button className="btn" style={{ flex: '0 0 auto' }} onClick={insert}>
            插入
          </button>
        </div>
      </div>
    </div>
  )
}
