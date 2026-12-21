import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  api,
  errorMessage,
  type DebugState,
  type Definition,
  type Evidence,
  type ExecutionDetail,
  type PickResult,
  type StepTypeMeta,
  type Target,
} from '../../api'
import { Modal } from '../../components/Modal'
import { ErrorState, Loading, PageTitle } from '../../components/States'
import { useToast } from '../../components/Toast'
import { ACTIVE_STATUSES, ExecutionStatusTag, SimulateTag } from '../../components/tags'
import { LOCAL_STEP_TYPES } from '../../workflows/stepMeta'
import { LiveBrowser, novncUrl } from '../LiveBrowser'
import { EvidenceView } from './EvidenceView'
import { LocatorBench } from './LocatorBench'
import { StepsBench } from './StepsBench'
import { aiPrompt, copyText, defaultEvidence, evidenceLabel } from './debugUtil'

const POLL_MS = 2000

export function DebugPage() {
  const { id = '' } = useParams()
  const toast = useToast()
  const navigate = useNavigate()
  const [ex, setEx] = useState<ExecutionDetail | null>(null)
  const [state, setState] = useState<DebugState | null>(null)
  const [evidence, setEvidence] = useState<Evidence[]>([])
  const [error, setError] = useState<string | null>(null)
  const [selectedFile, setSelectedFile] = useState<string | null>(null) // null：自动跟随最新现场
  const [definition, setDefinition] = useState<Definition | null>(null)
  const [baseline, setBaseline] = useState<string>('')
  const [selectedStep, setSelectedStep] = useState<string | null>(null)
  const [breakpoints, setBreakpoints] = useState<Set<string>>(new Set())
  const [stepTypes, setStepTypes] = useState<StepTypeMeta[]>(LOCAL_STEP_TYPES)
  const [target, setTarget] = useState<Target>({ role: 'button', name: '' })
  const [pick, setPick] = useState<PickResult | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [report, setReport] = useState<string | null>(null)
  const dirty = !!definition && JSON.stringify(definition) !== baseline
  const dirtyRef = useRef(dirty)
  dirtyRef.current = dirty

  const loadDefinition = useCallback(async () => {
    const d = await api.debugDefinition(id)
    setDefinition(d)
    setBaseline(JSON.stringify(d))
  }, [id])

  const load = useCallback(async () => {
    try {
      const [e, s, ev] = await Promise.all([api.execution(id), api.debugState(id), api.debugEvidence(id)])
      setEx(e)
      setState(s)
      setEvidence(ev)
      setError(null)
    } catch (err) {
      setError(errorMessage(err))
    }
  }, [id])

  useEffect(() => {
    void load()
    void loadDefinition().catch(() => undefined)
    api.stepTypes().then(setStepTypes).catch(() => undefined)
  }, [load, loadDefinition])

  const active = !!ex && ACTIVE_STATUSES.includes(ex.status)
  useEffect(() => {
    if (!active) return
    const t = window.setInterval(() => void load(), POLL_MS)
    return () => window.clearInterval(t)
  }, [active, load])

  // 每次进入暂停：同步断点；没有未应用的修改时刷新定义
  const pausedKey = `${ex?.status}-${state?.paused_step}`
  useEffect(() => {
    if (!state) return
    setBreakpoints(new Set(state.breakpoints))
    if (!dirtyRef.current) void loadDefinition().catch(() => undefined)
    if (state.paused_step) setSelectedStep((cur) => cur ?? state.paused_step)
  }, [pausedKey]) // eslint-disable-line react-hooks/exhaustive-deps

  const latest = useMemo(() => defaultEvidence(evidence), [evidence])
  const shown = evidence.find((e) => e.file === selectedFile) ?? latest
  const live = !!state?.live
  const canContinue = live && !!ex?.debug
  // ARIA 里的 ref 只对最近一次抓取的页面结构有效
  const latestFull = useMemo(
    () => [...evidence].filter((e) => e.aria_file).sort((a, b) => a.started_at.localeCompare(b.started_at)).at(-1),
    [evidence],
  )
  const pickable = live && !!shown && shown.file === latestFull?.file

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

  const followLatest = async () => {
    setSelectedFile(null)
    await load()
  }

  const snapshot = () =>
    run('snapshot', async () => {
      await api.debugSnapshot(id)
      setPick(null)
      await followLatest()
    })

  const onPick = (ref: string, role: string, name?: string) =>
    run('pick', async () => {
      setPick(await api.debugPick(id, { ref, role, name }))
    })

  const onContinue = (fromStep: string | null, stepMode = false) =>
    run('continue', async () => {
      if (!definition) return
      // 单步：加上“*”断点，下一步执行前再次暂停；连续运行时去掉
      const bps = [...breakpoints].filter((b) => b !== '*')
      await api.debugContinue(id, {
        from_step: fromStep,
        definition: dirty ? definition : undefined,
        breakpoints: stepMode ? [...bps, '*'] : bps,
      })
      setBaseline(JSON.stringify(definition))
      setPick(null)
      toast.success(stepMode ? '执行一步后暂停' : fromStep ? `从 ${fromStep} 继续执行` : '正在重试暂停的步骤')
      await followLatest()
    })

  const onSaveDraft = () =>
    run('save', async () => {
      if (!definition) return
      await api.debugSaveDraft(id, definition)
      toast.success('已保存到编排草稿')
    })

  const stop = () =>
    run('stop', async () => {
      await api.cancelExecution(id)
      toast.success('已结束调试')
      await load()
    })

  const useInStep = (t: Target) => {
    if (!definition || !selectedStep) return
    const step = definition.steps.find((s) => s.id === selectedStep)
    if (!step) return
    const next = { ...step }
    if (step.type === 'wait_for' || step.type === 'assert' || step.type === 'branch') next.condition = { visible: t }
    else next.target = t
    setDefinition({ ...definition, steps: definition.steps.map((s) => (s.id === step.id ? next : s)) })
    toast.success(`已填入步骤 ${step.id}${step.condition?.any ? '（原来的“任一”条件被替换，可在下方调整）' : ''}`)
  }

  if (!ex) {
    return error ? (
      <div className="card">
        <ErrorState message={error} onRetry={load} />
      </div>
    ) : (
      <Loading />
    )
  }

  const selectedStepObj = definition?.steps.find((s) => s.id === selectedStep)
  const canUseInStep =
    !!selectedStepObj &&
    ['click', 'fill', 'wait_for', 'assert', 'branch', 'payment_submit', 'payment_method_remove'].includes(selectedStepObj.type)

  return (
    <>
      <div className="crumb" style={{ marginBottom: 8 }}>
        <Link to={`/executions/${ex.id}`}>← 返回执行详情</Link>
      </div>
      <PageTitle
        title={
          <>
            调试台 · {ex.workflow_name} <ExecutionStatusTag status={ex.status} /> {ex.mode === 'simulate' && <SimulateTag />}
          </>
        }
        desc={
          <>
            <span className="mono">{ex.code}</span>
            {active && ' · 自动刷新中'}
          </>
        }
      >
        <div className="actions" style={{ flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          {live && (
            <>
              <a className="btn" href={novncUrl()} target="_blank" rel="noreferrer">
                打开浏览器画面
              </a>
              <button className="btn" onClick={snapshot} disabled={!!busy}>
                {busy === 'snapshot' ? '抓取中…' : '抓取当前页面'}
              </button>
            </>
          )}
          <button className="btn" onClick={() => run('report', async () => setReport(await api.debugReport(id)))} disabled={!!busy}>
            调试报告
          </button>
          <button
            className="btn"
            onClick={() =>
              run('prompt', async () => {
                if (!(await copyText(aiPrompt(ex, state?.report_path, live)))) throw new Error('浏览器不允许写入剪贴板')
                toast.success('已复制给 AI 的提示')
              })
            }
          >
            复制给 AI
          </button>
          {ex.status === 'waiting_for_user' || ex.status === 'queued' ? (
            <button className="btn danger" onClick={stop} disabled={!!busy}>
              结束调试
            </button>
          ) : (
            !active && (
              <button className="btn primary" onClick={() => navigate(`/workflows/${ex.workflow_id}?simulate=1&break=${[...breakpoints].join(',')}`)}>
                重新调试运行
              </button>
            )
          )}
        </div>
      </PageTitle>

      {ex.status === 'waiting_for_user' ? (
        <div className="alert amber">
          <strong>{live ? '已暂停，浏览器保持打开' : '已暂停'}</strong>
          {ex.message}
          {canContinue && '。可以在下方试定位、改步骤，然后重试、单步或从任意一步继续。'}
        </div>
      ) : active ? (
        <div className="alert green">
          <strong>执行中</strong>
          {ex.current_step ? `当前步骤：${ex.current_step}` : '等待执行器开始…'}
        </div>
      ) : (
        <div className="alert">
          <strong>执行已结束（{ex.status}）</strong>
          {ex.error || ex.message} 浏览器已关闭，只能查看证据、修改步骤并保存到草稿。
        </div>
      )}

      <LiveBrowser
        active={active && ex.status !== 'queued'}
        note={live ? '暂停中：可勾选“允许操作”后直接在画面里处理验证码或手动点击，然后回到下方继续。' : undefined}
      />

      <div className="debug-layout">
        <div className="card panel debug-side">
          <div className="panel-head">
            <h2>执行轨迹</h2>
            <button className={`btn small${selectedFile === null ? ' primary' : ''}`} onClick={() => setSelectedFile(null)}>
              跟随最新
            </button>
          </div>
          {evidence.length === 0 && <div className="sub">还没有证据</div>}
          {evidence.map((e) => (
            <div
              key={e.file}
              className={`ev-item${shown?.file === e.file ? ' sel' : ''} st-${e.status}`}
              onClick={() => setSelectedFile(e.file)}
            >
              <span className="dot" />
              <div>
                <div>{evidenceLabel(e)}</div>
                <div className="sub">
                  {e.status}
                  {e.full && ' · 完整现场'}
                  {e.duration_ms !== undefined && ` · ${(e.duration_ms / 1000).toFixed(1)}s`}
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="card panel debug-main">
          {shown ? (
            <EvidenceView
              executionId={id}
              ev={shown}
              pickable={pickable}
              onPick={onPick}
              onUseFrame={live ? (frame) => setTarget({ ...target, frame }) : undefined}
            />
          ) : (
            <div className="sub">选择左侧的一步查看现场</div>
          )}
        </div>

        <div className="debug-tools">
          <LocatorBench
            executionId={id}
            live={live}
            frames={latestFull?.frames ?? []}
            target={target}
            setTarget={setTarget}
            pick={pick}
            canUseInStep={canUseInStep}
            onUseInStep={useInStep}
            onPageChanged={followLatest}
          />
          {definition && (
            <StepsBench
              definition={definition}
              setDefinition={setDefinition}
              dirty={dirty}
              stepTypes={stepTypes}
              runs={ex.steps}
              pausedStep={live ? (state?.paused_step ?? null) : null}
              canContinue={canContinue}
              breakpoints={breakpoints}
              setBreakpoints={setBreakpoints}
              selectedId={selectedStep}
              setSelectedId={setSelectedStep}
              busy={busy}
              onContinue={onContinue}
              onSaveDraft={onSaveDraft}
              onReset={() => setDefinition(JSON.parse(baseline))}
            />
          )}
        </div>
      </div>

      {report !== null && (
        <Modal
          title="调试报告"
          size="wide"
          onClose={() => setReport(null)}
          footer={
            <>
              <button
                className="btn"
                onClick={() =>
                  run('copy', async () => {
                    if (!(await copyText(report))) throw new Error('浏览器不允许写入剪贴板')
                    toast.success('已复制报告')
                  })
                }
              >
                复制报告
              </button>
              <button className="btn primary" onClick={() => setReport(null)}>
                关闭
              </button>
            </>
          }
        >
          <pre className="debug-pre tall">{report}</pre>
        </Modal>
      )}
    </>
  )
}
