import { useEffect, useState } from 'react'
import type { OnFalseAction, Step, StepTypeMeta, WorkflowInput } from '../api'
import { ConditionEditor, Field, StepSelect, TargetEditor } from './fields'
import { VALUE_FROM_OPTIONS } from './stepMeta'

interface Props {
  step: Step
  steps: Step[]
  inputs: WorkflowInput[]
  meta: StepTypeMeta | undefined
  onChange: (patch: Partial<Step>) => void
  onRename: (newId: string) => boolean
}

export function StepConfigForm({ step, steps, inputs, meta, onChange, onRename }: Props) {
  const [idDraft, setIdDraft] = useState(step.id)
  useEffect(() => setIdDraft(step.id), [step.id])

  const commitId = () => {
    const v = idDraft.trim()
    if (v === step.id) return
    if (!onRename(v)) setIdDraft(step.id)
  }

  return (
    <>
      {meta && (
        <div className="sub" style={{ marginTop: -8, marginBottom: 6 }}>
          <i className="step-type">{step.type}</i>
          {meta.label} · {meta.description}
        </div>
      )}
      <Field label="步骤名称">
        <input value={step.name} onChange={(e) => onChange({ name: e.target.value })} />
      </Field>
      <Field label="步骤 ID" hint="用于跳转引用，修改后其它步骤中的引用会同步更新">
        <input
          value={idDraft}
          onChange={(e) => setIdDraft(e.target.value)}
          onBlur={commitId}
          onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
        />
      </Field>

      <TypeFields step={step} steps={steps} inputs={inputs} onChange={onChange} />

      <Field label="超时（毫秒）" hint="留空使用系统默认超时">
        <input
          type="number"
          min={0}
          step={1000}
          value={step.timeout_ms ?? ''}
          onChange={(e) => onChange({ timeout_ms: e.target.value === '' ? undefined : Number(e.target.value) })}
        />
      </Field>
      {step.type !== 'branch' && (
        <Field label="完成后跳转到">
          <StepSelect value={step.next} steps={steps} excludeId={step.id} onChange={(next) => onChange({ next })} />
        </Field>
      )}
    </>
  )
}

function TypeFields({
  step,
  steps,
  inputs,
  onChange,
}: {
  step: Step
  steps: Step[]
  inputs: WorkflowInput[]
  onChange: (patch: Partial<Step>) => void
}) {
  switch (step.type) {
    case 'navigate':
      return (
        <Field label="网址">
          <input value={step.url ?? ''} placeholder="https://" onChange={(e) => onChange({ url: e.target.value })} />
        </Field>
      )

    case 'click':
      return <TargetEditor label="页面元素定位" value={step.target} onChange={(target) => onChange({ target })} />

    case 'fill': {
      const useVar = step.value_from !== undefined
      const ns = step.value_from?.split('.')[0]
      const missingInput =
        (ns === 'account' && !inputs.includes('account_id')) ||
        (ns === 'payment_method' && !inputs.includes('payment_method_id'))
      return (
        <>
          <TargetEditor label="页面元素定位" value={step.target} onChange={(target) => onChange({ target })} />
          <div className="field">
            <label>填写内容</label>
            <div className="radio-line">
              <label className="checkbox">
                <input
                  type="radio"
                  checked={!useVar}
                  onChange={() => onChange({ value: '', value_from: undefined })}
                />
                固定值
              </label>
              <label className="checkbox">
                <input
                  type="radio"
                  checked={useVar}
                  onChange={() => onChange({ value: undefined, value_from: VALUE_FROM_OPTIONS[0].value })}
                />
                安全变量引用
              </label>
            </div>
            {useVar ? (
              <select value={step.value_from} onChange={(e) => onChange({ value_from: e.target.value })}>
                {VALUE_FROM_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}（{o.value}）
                  </option>
                ))}
              </select>
            ) : (
              <input value={step.value ?? ''} onChange={(e) => onChange({ value: e.target.value })} />
            )}
            {useVar && (
              <small style={missingInput ? { color: '#bd5646' } : undefined}>
                {missingInput
                  ? `需要在“发布配置”中勾选输入参数 ${ns === 'account' ? 'account_id' : 'payment_method_id'}`
                  : '敏感值运行时解密，不写入编排配置'}
              </small>
            )}
          </div>
        </>
      )
    }

    case 'wait_for':
      return <ConditionEditor label="等待条件" value={step.condition} onChange={(condition) => onChange({ condition })} />

    case 'assert': {
      const onFalse = step.on_false ?? { action: 'fail' as OnFalseAction }
      return (
        <>
          <ConditionEditor label="检查条件" value={step.condition} onChange={(condition) => onChange({ condition })} />
          <Field label="条件不满足时">
            <select
              value={onFalse.action}
              onChange={(e) => {
                const action = e.target.value as OnFalseAction
                onChange({ on_false: action === 'goto' ? { action, step: onFalse.step } : { action } })
              }}
            >
              <option value="fail">失败并停止（fail）</option>
              <option value="finish">正常结束（finish，例如订阅已有效）</option>
              <option value="goto">跳转到指定步骤（goto）</option>
            </select>
          </Field>
          {onFalse.action === 'goto' && (
            <Field label="跳转步骤">
              <StepSelect
                value={onFalse.step}
                steps={steps}
                excludeId={step.id}
                emptyLabel="请选择步骤"
                onChange={(id) => onChange({ on_false: { action: 'goto', step: id } })}
              />
            </Field>
          )}
          <Field label="提示信息（可选）">
            <input value={step.message ?? ''} onChange={(e) => onChange({ message: e.target.value || undefined })} />
          </Field>
        </>
      )
    }

    case 'branch':
      return (
        <>
          <ConditionEditor label="分支条件" value={step.condition} onChange={(condition) => onChange({ condition })} />
          <Field label="条件成立时（then）">
            <StepSelect value={step.then} steps={steps} excludeId={step.id} onChange={(then) => onChange({ then })} />
          </Field>
          <Field label="条件不成立时（else）">
            <StepSelect value={step.else} steps={steps} excludeId={step.id} onChange={(v) => onChange({ else: v })} />
          </Field>
        </>
      )

    case 'screenshot': {
      const mask = step.mask ?? []
      return (
        <div className="field-group">
          <div className="group-title">
            <span>截图时遮罩的元素</span>
            <button className="btn small" onClick={() => onChange({ mask: [...mask, { label: '' }] })}>
              ＋ 添加
            </button>
          </div>
          {mask.length === 0 && <div className="sub">未设置遮罩</div>}
          {mask.map((t, i) => (
            <div key={i}>
              <TargetEditor
                label={
                  <span style={{ display: 'flex', justifyContent: 'space-between' }}>
                    遮罩 {i + 1}
                    <span
                      className="inline-link"
                      onClick={() => {
                        const next = mask.filter((_, j) => j !== i)
                        onChange({ mask: next.length ? next : undefined })
                      }}
                    >
                      移除
                    </span>
                  </span>
                }
                value={t}
                onChange={(nt) => onChange({ mask: mask.map((m, j) => (j === i ? nt : m)) })}
              />
            </div>
          ))}
        </div>
      )
    }

    case 'human_checkpoint':
      return (
        <Field label="提示用户的信息">
          <textarea value={step.message ?? ''} onChange={(e) => onChange({ message: e.target.value })} />
        </Field>
      )

    case 'payment_submit':
      return (
        <>
          <TargetEditor label="付款提交按钮" value={step.target} onChange={(target) => onChange({ target })} />
          <ConditionEditor label="付款成功的判定" value={step.success} onChange={(success) => onChange({ success })} />
          <ConditionEditor label="明确拒付的判定" value={step.declined} onChange={(declined) => onChange({ declined })} />
          <Field label="拒付后换卡分支（可选）" hint="仅在页面明确拒付时进入；超时或识别失败按结果不明处理">
            <StepSelect
              value={step.on_declined}
              steps={steps}
              excludeId={step.id}
              emptyLabel="不换卡，直接失败"
              onChange={(on_declined) => onChange({ on_declined })}
            />
          </Field>
        </>
      )

    case 'payment_method_remove':
      return (
        <>
          <TargetEditor label="删除按钮" value={step.target} onChange={(target) => onChange({ target })} />
          <div className="field">
            <label className="checkbox">
              <input
                type="checkbox"
                checked={step.confirm_target !== undefined}
                onChange={(e) =>
                  onChange({ confirm_target: e.target.checked ? { role: 'button', name: '' } : undefined })
                }
              />
              删除后需要点击确认按钮
            </label>
          </div>
          {step.confirm_target !== undefined && (
            <TargetEditor
              label="确认按钮"
              value={step.confirm_target}
              onChange={(confirm_target) => onChange({ confirm_target })}
            />
          )}
          <ConditionEditor
            label="解绑完成的核验条件"
            value={step.verify_removed}
            onChange={(verify_removed) => onChange({ verify_removed })}
          />
        </>
      )

    default:
      return null
  }
}
