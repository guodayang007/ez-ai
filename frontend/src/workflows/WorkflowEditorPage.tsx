import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useBlocker, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  api,
  ApiError,
  type Definition,
  type ExecutionInputs,
  type SimulateOptions,
  type SessionType,
  type Step,
  type StepType,
  type StepTypeMeta,
  type WorkflowDetail,
  type WorkflowInput,
  type WorkflowSaveBody,
} from '../api'
import { ConfirmModal, Modal } from '../components/Modal'
import { Empty, ErrorState, Loading } from '../components/States'
import { useToast } from '../components/Toast'
import { formatTime } from '../components/format'
import { PLATFORMS, WorkflowStatusTag } from '../components/tags'
import { InputsPicker, inputsReady, loadRememberedInputs, pickInputs, rememberInputs } from '../user/InputsPicker'
import { StepConfigForm } from './StepConfigForm'
import { Field } from './fields'
import {
  defaultStepFields,
  describeStep,
  LOCAL_STEP_TYPES,
  renameStepRefs,
  uniqueStepId,
} from './stepMeta'

const INPUT_OPTIONS: { value: WorkflowInput; label: string }[] = [
  { value: 'account_id', label: '平台账号（account_id）' },
  { value: 'payment_method_id', label: '付款银行卡（payment_method_id）' },
  { value: 'session', label: '登录 Session（session，免登录）' },
]

const SESSION_TYPE_OPTIONS: { value: SessionType; label: string }[] = [
  { value: 'chatgpt', label: 'ChatGPT（session JSON / token / cookie）' },
  { value: 'cookies', label: '通用 cookie（导出的 cookie 数组）' },
]

function toForm(w: WorkflowDetail): WorkflowSaveBody {
  const def = w.definition ?? { inputs: [], steps: [] }
  return {
    name: w.name,
    description: w.description ?? '',
    platform: w.platform,
    price: w.draft_price ?? 0,
    definition: { ...def, inputs: def.inputs ?? [], steps: def.steps ?? [] },
  }
}

function parseDefinition(text: string): { def?: Definition; error?: string } {
  let obj: unknown
  try {
    obj = JSON.parse(text)
  } catch (e) {
    return { error: `JSON 格式错误：${(e as Error).message}` }
  }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return { error: 'definition 必须是对象' }
  const o = obj as Record<string, unknown>
  if (!Array.isArray(o.steps)) return { error: 'definition.steps 必须是数组' }
  if (o.inputs !== undefined && !Array.isArray(o.inputs)) return { error: 'definition.inputs 必须是数组' }
  for (const s of o.steps) {
    if (!s || typeof s !== 'object' || typeof (s as Step).id !== 'string' || typeof (s as Step).type !== 'string') {
      return { error: '每个步骤都需要字符串类型的 id 与 type' }
    }
  }
  return { def: { ...(o as unknown as Definition), inputs: (o.inputs as WorkflowInput[]) ?? [] } }
}

export function WorkflowEditorPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const toast = useToast()

  const [wf, setWf] = useState<WorkflowDetail | null>(null)
  const [form, setForm] = useState<WorkflowSaveBody | null>(null)
  const [savedJson, setSavedJson] = useState('')
  const [loadError, setLoadError] = useState<string | null>(null)
  const [stepTypes, setStepTypes] = useState<StepTypeMeta[]>(LOCAL_STEP_TYPES)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [newType, setNewType] = useState<StepType>('navigate')
  const [jsonMode, setJsonMode] = useState(false)
  const [jsonText, setJsonText] = useState('')
  const [jsonError, setJsonError] = useState<string | null>(null)
  const [busy, setBusy] = useState<null | 'save' | 'validate' | 'simulate' | 'publish'>(null)
  const [validation, setValidation] = useState<{ valid: boolean; errors: string[] } | null>(null)
  const [showSimulate, setShowSimulate] = useState(false)
  // 调试台“重新调试运行”跳过来：?simulate=1&break=步骤id,…
  const [searchParams, setSearchParams] = useSearchParams()
  const [initialBreakpoints] = useState(() => searchParams.get('break') ?? '')
  const wantSimulate = searchParams.get('simulate') === '1'
  const formLoaded = !!form
  useEffect(() => {
    if (!wantSimulate || !formLoaded) return
    setShowSimulate(true)
    setSearchParams({}, { replace: true })
  }, [wantSimulate, formLoaded, setSearchParams])
  const [showPublish, setShowPublish] = useState(false)
  const [publishErrors, setPublishErrors] = useState<string[] | null>(null)
  const [deleteId, setDeleteId] = useState<string | null>(null)
  const allowNav = useRef(false)

  const dirty = !!form && JSON.stringify(form) !== savedJson

  const applyLoaded = useCallback((w: WorkflowDetail) => {
    const f = toForm(w)
    setWf(w)
    setForm(f)
    setSavedJson(JSON.stringify(f))
    setJsonText(JSON.stringify(f.definition, null, 2))
    setJsonError(null)
    setSelectedId((cur) => (cur && f.definition.steps.some((s) => s.id === cur) ? cur : (f.definition.steps[0]?.id ?? null)))
  }, [])

  const load = useCallback(async () => {
    setLoadError(null)
    try {
      applyLoaded(await api.workflow(id))
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : '加载失败')
    }
  }, [id, applyLoaded])

  useEffect(() => {
    void load()
    api
      .stepTypes()
      .then((list) => {
        if (Array.isArray(list) && list.length) {
          // 以接口返回为准，保留本地兜底中接口未返回的类型
          const known = new Set(list.map((t) => t.type))
          setStepTypes([...list, ...LOCAL_STEP_TYPES.filter((t) => !known.has(t.type))])
        }
      })
      .catch(() => {
        /* 使用本地兜底元数据 */
      })
  }, [load])

  // 未保存修改离开提示
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      !allowNav.current && dirty && currentLocation.pathname !== nextLocation.pathname,
  )
  useEffect(() => {
    if (!dirty) return
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [dirty])

  const steps = form?.definition.steps ?? []
  const selected = steps.find((s) => s.id === selectedId) ?? null
  const metaOf = useCallback((t: string) => stepTypes.find((m) => m.type === t), [stepTypes])
  const nextVersion = (wf?.latest_version ?? 0) + 1

  // ---------- 定义修改 ----------
  const updateDefinition = (fn: (d: Definition) => Definition) => {
    setForm((f) => (f ? { ...f, definition: fn(f.definition) } : f))
    setValidation(null)
  }
  const updateSteps = (fn: (s: Step[]) => Step[]) => updateDefinition((d) => ({ ...d, steps: fn(d.steps) }))

  const patchStep = (stepId: string, patch: Partial<Step>) =>
    updateSteps((list) =>
      list.map((s) => {
        if (s.id !== stepId) return s
        const n = { ...s, ...patch } as Record<string, unknown>
        for (const k of Object.keys(patch)) if (n[k] === undefined) delete n[k]
        return n as unknown as Step
      }),
    )

  const renameStep = (oldId: string, newId: string): boolean => {
    if (!newId) {
      toast.error('步骤 ID 不能为空')
      return false
    }
    if (steps.some((s) => s.id === newId)) {
      toast.error(`步骤 ID “${newId}” 已存在`)
      return false
    }
    updateSteps((list) => renameStepRefs(list, oldId, newId))
    setSelectedId(newId)
    return true
  }

  const addStep = () => {
    const meta = metaOf(newType)
    const step: Step = {
      id: uniqueStepId(newType, steps),
      type: newType,
      name: meta?.label ?? newType,
      ...defaultStepFields(newType),
    }
    updateSteps((list) => {
      const idx = list.findIndex((s) => s.id === selectedId)
      const copy = [...list]
      copy.splice(idx >= 0 ? idx + 1 : copy.length, 0, step)
      return copy
    })
    setSelectedId(step.id)
  }

  const moveStep = (stepId: string, delta: number) =>
    updateSteps((list) => {
      const i = list.findIndex((s) => s.id === stepId)
      const j = i + delta
      if (i < 0 || j < 0 || j >= list.length) return list
      const copy = [...list]
      ;[copy[i], copy[j]] = [copy[j], copy[i]]
      return copy
    })

  const removeStep = (stepId: string) => {
    const idx = steps.findIndex((s) => s.id === stepId)
    updateSteps((list) => list.filter((s) => s.id !== stepId))
    if (selectedId === stepId) {
      const rest = steps.filter((s) => s.id !== stepId)
      setSelectedId(rest[Math.min(idx, rest.length - 1)]?.id ?? null)
    }
  }

  const toggleInput = (input: WorkflowInput, on: boolean) =>
    updateDefinition((d) => {
      const set = new Set(d.inputs)
      if (on) set.add(input)
      else set.delete(input)
      const next: Definition = { ...d, inputs: INPUT_OPTIONS.map((o) => o.value).filter((v) => set.has(v)) }
      // 后端要求 session 与 session_type 同时出现
      if (set.has('session')) next.session_type = d.session_type ?? (form?.platform === 'chatgpt' ? 'chatgpt' : 'cookies')
      else delete next.session_type
      return next
    })

  // ---------- JSON 视图 ----------
  const enterJson = () => {
    if (!form) return
    setJsonText(JSON.stringify(form.definition, null, 2))
    setJsonError(null)
    setJsonMode(true)
  }
  const leaveJson = () => {
    if (jsonError) {
      toast.error('JSON 有错误，请修正后再切换', [jsonError])
      return
    }
    setJsonMode(false)
    if (!steps.some((s) => s.id === selectedId)) setSelectedId(steps[0]?.id ?? null)
  }
  const onJsonChange = (text: string) => {
    setJsonText(text)
    const { def, error } = parseDefinition(text)
    setJsonError(error ?? null)
    if (def) updateDefinition(() => def)
  }

  // ---------- 服务端操作 ----------
  const guardJson = () => {
    if (jsonMode && jsonError) {
      toast.error('JSON 有错误，无法提交', [jsonError])
      return false
    }
    return true
  }

  const save = async (silent = false): Promise<boolean> => {
    if (!form || !guardJson()) return false
    if (!form.name.trim()) {
      toast.error('编排名称不能为空')
      return false
    }
    try {
      const w = await api.saveWorkflow(id, { ...form, name: form.name.trim() })
      applyLoaded(w)
      if (!silent) toast.success('草稿已保存')
      return true
    } catch (e) {
      toast.fromError(e, '保存失败')
      return false
    }
  }

  const onSave = async () => {
    setBusy('save')
    await save()
    setBusy(null)
  }

  const onValidate = async () => {
    if (!form || !guardJson()) return
    setBusy('validate')
    try {
      const r = await api.validateWorkflow(id, form.definition)
      setValidation({ valid: r.valid, errors: r.errors ?? [] })
      if (r.valid) toast.success('静态校验通过')
      else toast.error(`静态校验发现 ${r.errors.length} 个问题`)
    } catch (e) {
      toast.fromError(e, '检查失败')
    } finally {
      setBusy(null)
    }
  }

  const onSimulate = async (inputs: ExecutionInputs, options: SimulateOptions) => {
    if (!form) return
    setBusy('simulate')
    try {
      if (dirty && !(await save(true))) return
      const picked = pickInputs(form.definition.inputs, inputs, false)
      const ex = await api.simulateWorkflow(id, picked, options)
      rememberInputs(form.platform, picked)
      toast.success('模拟运行已启动，可在执行页查看浏览器实时画面')
      allowNav.current = true
      navigate(`/executions/${ex.id}`)
    } catch (e) {
      toast.fromError(e, '模拟运行失败')
    } finally {
      setBusy(null)
    }
  }

  const onPublish = async () => {
    setBusy('publish')
    setPublishErrors(null)
    try {
      if (dirty && !(await save(true))) return
      const r = await api.publishWorkflow(id)
      toast.success(`已发布版本 v${r.version}`)
      setShowPublish(false)
      await load()
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) {
        setPublishErrors(e.errors.length ? e.errors : [e.message])
      } else {
        toast.fromError(e, '发布失败')
      }
    } finally {
      setBusy(null)
    }
  }

  const stepIndex = useMemo(() => new Map(steps.map((s, i) => [s.id, i])), [steps])

  if (loadError) {
    return (
      <div className="card">
        <ErrorState message={loadError} onRetry={load} />
        <div style={{ textAlign: 'center', paddingBottom: 30 }}>
          <Link className="link" to="/workflows">
            ← 返回编排列表
          </Link>
        </div>
      </div>
    )
  }
  if (!wf || !form) return <Loading />

  return (
    <>
      <div className="page-title">
        <div className="title">
          <div className="crumb" style={{ marginBottom: 8 }}>
            <Link to="/workflows">← 返回编排列表</Link>
          </div>
          <h1>
            {form.name || '未命名编排'} <WorkflowStatusTag status={wf.status} />
            {dirty && <span className="unsaved">未保存</span>}
          </h1>
          <p>
            编辑草稿 · {wf.latest_version ? `当前已发布 v${wf.latest_version}` : '尚未发布'} · 发布版本将固定流程快照
          </p>
        </div>
        <div className="actions toolbar">
          <button className="btn" onClick={onSave} disabled={!!busy || !dirty}>
            {busy === 'save' ? '保存中…' : '保存草稿'}
          </button>
          <button className="btn" onClick={onValidate} disabled={!!busy}>
            {busy === 'validate' ? '检查中…' : '检查流程'}
          </button>
          <button className="btn" onClick={() => guardJson() && setShowSimulate(true)} disabled={!!busy}>
            ▷ 模拟运行
          </button>
          <button
            className="btn primary"
            onClick={() => {
              if (!guardJson()) return
              setPublishErrors(null)
              setShowPublish(true)
            }}
            disabled={!!busy}
          >
            发布版本
          </button>
        </div>
      </div>

      {validation && (
        <div className={`alert ${validation.valid ? 'green' : 'red'}`}>
          <strong>{validation.valid ? '静态校验通过：步骤完整，安全规则有效' : '静态校验未通过'}</strong>
          {!validation.valid && (
            <ul className="errors">
              {validation.errors.map((e, i) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="editor-layout">
        <div className="card editor-card">
          <div className="panel-head">
            <div>
              <h2 style={{ margin: 0 }}>执行步骤</h2>
              <div className="sub">
                共 {steps.length} 步 · {jsonMode ? '直接编辑整个 definition' : '点击步骤进行配置'}
              </div>
            </div>
            <div className="toolbar">
              {!jsonMode && (
                <div className="add-step">
                  <select className="select" value={newType} onChange={(e) => setNewType(e.target.value as StepType)}>
                    {stepTypes.map((t) => (
                      <option key={t.type} value={t.type}>
                        {t.label}（{t.type}）
                      </option>
                    ))}
                  </select>
                  <button className="btn small" onClick={addStep}>
                    ＋ 添加步骤
                  </button>
                </div>
              )}
              <button className="btn small" onClick={jsonMode ? leaveJson : enterJson}>
                {jsonMode ? '返回可视化编辑' : '查看 JSON'}
              </button>
            </div>
          </div>

          {jsonMode ? (
            <>
              <textarea
                className="json-editor"
                spellCheck={false}
                value={jsonText}
                onChange={(e) => onJsonChange(e.target.value)}
              />
              {jsonError ? (
                <div className="errors" style={{ listStyle: 'none', paddingLeft: 0 }}>
                  {jsonError}
                </div>
              ) : (
                <div className="sub">JSON 有效，修改已同步到草稿（尚未保存）。</div>
              )}
            </>
          ) : steps.length === 0 ? (
            <Empty>还没有步骤，从右上角选择类型添加第一个步骤。</Empty>
          ) : (
            steps.map((s, i) => {
              const meta = metaOf(s.type)
              return (
                <div
                  key={s.id}
                  className={`step clickable ${s.id === selectedId ? 'selected' : ''}`}
                  onClick={() => setSelectedId(s.id)}
                >
                  <div className="stepnum">{i + 1}</div>
                  <div className="stepbody">
                    <div className="step-title">
                      <span>
                        <i className="step-type">{s.type}</i>
                        {s.name || meta?.label || s.id}
                        {(s.type === 'payment_submit' || meta?.protected) && (
                          <span className="tag red" style={{ marginLeft: 8 }}>
                            受保护步骤
                          </span>
                        )}
                      </span>
                      <span className="step-tools" onClick={(e) => e.stopPropagation()}>
                        <button className="btn" title="上移" disabled={i === 0} onClick={() => moveStep(s.id, -1)}>
                          ↑
                        </button>
                        <button
                          className="btn"
                          title="下移"
                          disabled={i === steps.length - 1}
                          onClick={() => moveStep(s.id, 1)}
                        >
                          ↓
                        </button>
                        <button className="btn danger" title="删除" onClick={() => setDeleteId(s.id)}>
                          ✕
                        </button>
                      </span>
                    </div>
                    <div className="step-desc">
                      <span className="mono">{s.id}</span> · {describeStep(s)}
                      {s.next && stepIndex.has(s.next) && ` · 完成后跳转到第 ${(stepIndex.get(s.next) ?? 0) + 1} 步`}
                    </div>
                  </div>
                </div>
              )
            })
          )}
        </div>

        <div>
          <div className="card sidepanel">
            {jsonMode ? (
              <>
                <h3>步骤配置</h3>
                <div className="sub">JSON 模式下请直接编辑左侧定义，返回可视化编辑后可逐步配置。</div>
              </>
            ) : selected ? (
              <>
                <h3>
                  步骤配置 · {selected.name || selected.id}{' '}
                  {(selected.type === 'payment_submit' || metaOf(selected.type)?.protected) && <span className="tag red">受保护步骤</span>}
                </h3>
                <StepConfigForm
                  key={selected.id}
                  step={selected}
                  steps={steps}
                  inputs={form.definition.inputs}
                  meta={metaOf(selected.type)}
                  onChange={(patch) => patchStep(selected.id, patch)}
                  onRename={(newId) => renameStep(selected.id, newId)}
                />
              </>
            ) : (
              <>
                <h3>步骤配置</h3>
                <div className="sub">选择左侧的步骤以编辑配置。</div>
              </>
            )}
          </div>

          <div className="card sidepanel" style={{ marginTop: 14 }}>
            <h3>发布配置</h3>
            <Field label="编排名称">
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            <Field label="说明">
              <textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </Field>
            <Field label="平台">
              <select
                value={form.platform}
                onChange={(e) => setForm({ ...form, platform: e.target.value as WorkflowSaveBody['platform'] })}
              >
                {PLATFORMS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="用户触发积分" hint="每次执行扣除的积分，发布时写入版本快照">
              <input
                type="number"
                min={0}
                step={1}
                value={Number.isFinite(form.price) ? form.price : ''}
                onChange={(e) => setForm({ ...form, price: e.target.value === '' ? 0 : Math.max(0, Math.floor(Number(e.target.value))) })}
              />
            </Field>
            <div className="field">
              <label>输入参数</label>
              {INPUT_OPTIONS.map((o) => (
                <div key={o.value} style={{ margin: '4px 0' }}>
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={form.definition.inputs.includes(o.value)}
                      onChange={(e) => toggleInput(o.value, e.target.checked)}
                    />
                    {o.label}
                  </label>
                </div>
              ))}
            </div>
            {form.definition.inputs.includes('session') && (
              <Field label="Session 格式" hint="用户触发时粘贴的 Session 按此格式解析，执行器启动浏览器前写入登录状态">
                <select
                  value={form.definition.session_type ?? ''}
                  onChange={(e) =>
                    updateDefinition((d) => ({ ...d, session_type: (e.target.value || undefined) as SessionType | undefined }))
                  }
                >
                  {!form.definition.session_type && <option value="">请选择</option>}
                  {SESSION_TYPE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {wf.versions.length > 0 && (
              <>
                <div className="checkline">
                  <b>历史版本</b>
                  <span className="sub">共 {wf.versions.length} 个</span>
                </div>
                {[...wf.versions]
                  .sort((a, b) => b.version - a.version)
                  .slice(0, 5)
                  .map((v) => (
                    <div className="checkline" key={v.id}>
                      <span>
                        v{v.version} · {v.price} 积分
                      </span>
                      <span className="sub">{formatTime(v.created_at)}</span>
                    </div>
                  ))}
              </>
            )}
          </div>
        </div>
      </div>

      {deleteId && (
        <ConfirmModal
          title="删除步骤"
          message={`确定删除步骤「${steps.find((s) => s.id === deleteId)?.name || deleteId}」吗？引用它的跳转需要重新设置。`}
          confirmText="删除"
          danger
          onConfirm={() => {
            removeStep(deleteId)
            setDeleteId(null)
          }}
          onClose={() => setDeleteId(null)}
        />
      )}

      {showSimulate && (
        <SimulateModal
          initialBreakpoints={initialBreakpoints}
          inputs={form.definition.inputs}
          sessionType={form.definition.session_type}
          platform={form.platform}
          dirty={dirty}
          busy={busy === 'simulate'}
          onClose={() => setShowSimulate(false)}
          onConfirm={onSimulate}
        />
      )}

      {showPublish && (
        <Modal
          title="发布新版本"
          onClose={() => busy !== 'publish' && setShowPublish(false)}
          footer={
            <>
              <button className="btn" onClick={() => setShowPublish(false)} disabled={busy === 'publish'}>
                取消
              </button>
              <button className="btn primary" onClick={onPublish} disabled={busy === 'publish'}>
                {busy === 'publish' ? '发布中…' : `发布 v${nextVersion}`}
              </button>
            </>
          }
        >
          <p>
            发布后将创建不可变版本 <b>v{nextVersion}</b>，积分价格 <b>{form.price}</b> 积分。用户新触发的执行将使用此版本，
            正在运行或已完成的执行不受影响。
          </p>
          {dirty && <div className="alert amber">当前有未保存的修改，发布前会先自动保存草稿。</div>}
          {publishErrors && (
            <div className="alert red" style={{ marginBottom: 0 }}>
              <strong>校验未通过，无法发布</strong>
              <ul className="errors">
                {publishErrors.map((e, i) => (
                  <li key={i}>{e}</li>
                ))}
              </ul>
            </div>
          )}
        </Modal>
      )}

      {blocker.state === 'blocked' && (
        <ConfirmModal
          title="有未保存的修改"
          message="离开后当前草稿的修改将丢失，确定离开吗？"
          confirmText="放弃修改并离开"
          danger
          onConfirm={() => blocker.proceed()}
          onClose={() => blocker.reset()}
        />
      )}
    </>
  )
}

function SimulateModal({
  initialBreakpoints = '',
  inputs,
  sessionType,
  platform,
  dirty,
  busy,
  onClose,
  onConfirm,
}: {
  initialBreakpoints?: string
  inputs: WorkflowInput[]
  sessionType?: SessionType
  platform: WorkflowSaveBody['platform']
  dirty: boolean
  busy: boolean
  onClose: () => void
  onConfirm: (v: ExecutionInputs, options: SimulateOptions) => void
}) {
  const [value, setValue] = useState<ExecutionInputs>(() => loadRememberedInputs(platform))
  const [debug, setDebug] = useState(true)
  const [breakpoints, setBreakpoints] = useState(initialBreakpoints)
  const [observeMs, setObserveMs] = useState(1500)
  const [holdAtEnd, setHoldAtEnd] = useState(true)
  const [prefilled] = useState(() => Object.keys(value).length > 0)
  const ready = inputsReady(inputs, value)
  return (
    <Modal
      title="模拟运行"
      size="mid"
      onClose={() => !busy && onClose()}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button
            className="btn primary"
            onClick={() =>
              onConfirm(value, {
                debug,
                breakpoints: debug ? breakpoints.split(/[,，\s]+/).filter(Boolean) : [],
                observe_ms: debug ? observeMs : 0,
                hold_at_end: debug && holdAtEnd,
              })
            }
            disabled={busy || !ready}
          >
            {busy ? '启动中…' : '开始模拟'}
          </button>
        </>
      }
    >
      <p>
        使用当前保存的草稿运行，不扣积分；执行器遇到“提交付款”步骤会拒绝并停止，不会真实扣款。
        {dirty && ' 当前未保存的修改会先自动保存。'}
        {prefilled && ' 已自动带出上次填写的内容，可直接修改。'}
      </p>
      <InputsPicker inputs={inputs} sessionType={sessionType} platform={platform} value={value} onChange={setValue} />
      <div className="field">
        <label className="checkbox">
          <input type="checkbox" checked={debug} onChange={(e) => setDebug(e.target.checked)} />
          调试模式：步骤失败时暂停并保持浏览器打开，可探测页面、改步骤后从失败处继续
        </label>
      </div>
      {debug && (
        <div className="field">
          <label>观察模式：每步执行前在浏览器里高亮要操作的元素，并停留一会儿，方便跟着看</label>
          <select value={observeMs} onChange={(e) => setObserveMs(Number(e.target.value))}>
            <option value={0}>关闭（全速运行）</option>
            <option value={800}>每步停 0.8 秒</option>
            <option value={1500}>每步停 1.5 秒</option>
            <option value={3000}>每步停 3 秒</option>
          </select>
        </div>
      )}
      {debug && (
        <div className="field">
          <label className="checkbox">
            <input type="checkbox" checked={holdAtEnd} onChange={(e) => setHoldAtEnd(e.target.checked)} />
            走完后保持浏览器打开（可以继续查看页面，或选一步重新执行）
          </label>
        </div>
      )}
      {debug && (
        <div className="field">
          <label>断点（可选）：在这些步骤执行前暂停，步骤 id 用逗号分隔，* 表示每一步</label>
          <input className="mono" value={breakpoints} onChange={(e) => setBreakpoints(e.target.value)} placeholder="例如 change-form" />
        </div>
      )}
    </Modal>
  )
}
