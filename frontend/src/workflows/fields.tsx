import type { ReactNode } from 'react'
import type { Condition, Step, Target } from '../api'
import { CONDITION_KINDS, TARGET_KINDS, targetKind, type ConditionKind, type TargetKind } from './stepMeta'

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="field">
      <label>{label}</label>
      {children}
      {hint && <small>{hint}</small>}
    </div>
  )
}

/** 元素定位：定位方式下拉 + 值输入 + 可选 frame */
export function TargetEditor({
  label,
  value,
  onChange,
}: {
  label: ReactNode
  value: Target | undefined
  onChange: (t: Target) => void
}) {
  const t = value ?? {}
  const kind = targetKind(t)

  const changeKind = (k: TargetKind) => {
    const current = (kind === 'role' ? t.role : t[kind]) ?? ''
    const next: Target = { [k]: k === 'role' ? 'button' : current }
    if (k === 'role') next.name = kind === 'role' ? t.name : current
    if (t.frame) next.frame = t.frame
    onChange(next)
  }

  return (
    <div className="field">
      <label>{label}</label>
      <div className="inline">
        <select value={kind} onChange={(e) => changeKind(e.target.value as TargetKind)}>
          {TARGET_KINDS.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </select>
        {kind === 'role' ? (
          <input
            value={t.role ?? ''}
            placeholder="button / link / textbox…"
            onChange={(e) => onChange({ ...t, role: e.target.value })}
          />
        ) : (
          <input
            value={t[kind] ?? ''}
            placeholder={kind === 'css' ? '#submit, .btn-primary' : '页面上显示的内容'}
            onChange={(e) => onChange({ ...t, [kind]: e.target.value })}
          />
        )}
      </div>
      {kind === 'role' && (
        <input
          style={{ marginTop: 6 }}
          value={t.name ?? ''}
          placeholder="可访问名称 name，例如 Renew"
          onChange={(e) => onChange({ ...t, name: e.target.value || undefined })}
        />
      )}
      <input
        style={{ marginTop: 6 }}
        value={t.frame ?? ''}
        placeholder="iframe 选择器（可选，例如 Stripe 卡号输入框）"
        onChange={(e) => onChange({ ...t, frame: e.target.value || undefined })}
      />
    </div>
  )
}

const MAX_ANY = 6

function conditionKind(c: Condition): ConditionKind {
  if (c.any) return 'any'
  if (c.visible) return 'visible'
  if (c.url_contains !== undefined) return 'url_contains'
  return 'text'
}

/** 把条件转换成另一种类型，尽量保留已填写的值 */
function convertCondition(c: Condition, to: ConditionKind): Condition {
  const from = conditionKind(c)
  if (to === from) return c
  if (to === 'any') return { any: [c] }
  if (from === 'any') return convertCondition(c.any?.[0] ?? { text: '' }, to)
  const plain = from === 'visible' ? '' : (c.text ?? c.url_contains ?? '')
  if (to === 'visible') return { visible: { text: plain || (c.visible?.text ?? '') } }
  return { [to]: plain }
}

/** 条件：类型下拉 + 值，可勾选“取反（not）”；any 类型可嵌套多个子条件 */
export function ConditionEditor({
  label,
  value,
  onChange,
  depth = 0,
}: {
  label: ReactNode
  value: Condition | undefined
  onChange: (c: Condition) => void
  /** 嵌套层级（后端限制最多 3 层） */
  depth?: number
}) {
  const negated = !!value?.not
  const inner: Condition = (negated ? value?.not : value) ?? { text: '' }
  const kind = conditionKind(inner)
  const emit = (c: Condition, neg = negated) => onChange(neg ? { not: c } : c)
  const kinds = depth >= 2 ? CONDITION_KINDS.filter((k) => k.value !== 'any' || kind === 'any') : CONDITION_KINDS

  const subs = inner.any ?? []
  const setSub = (i: number, c: Condition) => emit({ any: subs.map((s, j) => (j === i ? c : s)) })

  return (
    <div className="field-group">
      <div className="group-title">
        <span>{label}</span>
        <label className="checkbox">
          <input type="checkbox" checked={negated} onChange={(e) => emit(inner, e.target.checked)} />
          取反（not）
        </label>
      </div>
      <div className="field">
        <label>条件类型</label>
        <select value={kind} onChange={(e) => emit(convertCondition(inner, e.target.value as ConditionKind))}>
          {kinds.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </select>
      </div>
      {kind === 'any' ? (
        <>
          {subs.map((sub, i) => (
            <div key={i}>
              <ConditionEditor label={`子条件 ${i + 1}`} value={sub} depth={depth + 1} onChange={(c) => setSub(i, c)} />
              {subs.length > 1 && (
                <button
                  type="button"
                  className="btn ghost small"
                  style={{ marginTop: -6 }}
                  onClick={() => emit({ any: subs.filter((_, j) => j !== i) })}
                >
                  删除子条件 {i + 1}
                </button>
              )}
            </div>
          ))}
          {subs.length < MAX_ANY && (
            <button type="button" className="btn small" style={{ marginTop: 8 }} onClick={() => emit({ any: [...subs, { text: '' }] })}>
              + 添加子条件
            </button>
          )}
        </>
      ) : kind === 'visible' ? (
        <TargetEditor label="可见的元素" value={inner.visible} onChange={(t) => emit({ visible: t })} />
      ) : (
        <Field label={kind === 'text' ? '页面包含的文字' : '网址包含'}>
          <input value={inner[kind] ?? ''} onChange={(e) => emit({ [kind]: e.target.value })} />
        </Field>
      )}
    </div>
  )
}

/** 步骤 id 下拉（跳转字段） */
export function StepSelect({
  value,
  steps,
  excludeId,
  emptyLabel = '顺序下一步',
  onChange,
}: {
  value: string | undefined
  steps: Step[]
  excludeId?: string
  emptyLabel?: string
  onChange: (id: string | undefined) => void
}) {
  const missing = value && !steps.some((s) => s.id === value)
  return (
    <select value={value ?? ''} onChange={(e) => onChange(e.target.value || undefined)}>
      <option value="">{emptyLabel}</option>
      {steps.map((s, i) =>
        s.id === excludeId ? null : (
          <option key={s.id} value={s.id}>
            {i + 1}. {s.name || s.id}（{s.id}）
          </option>
        ),
      )}
      {missing && <option value={value}>{value}（不存在）</option>}
    </select>
  )
}
