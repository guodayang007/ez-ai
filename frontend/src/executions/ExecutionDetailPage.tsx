import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, errorMessage, type ExecutionDetail, type StepStatus } from '../api'
import { ConfirmModal } from '../components/Modal'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { useToast } from '../components/Toast'
import { formatDuration, formatFullTime, formatTime } from '../components/format'
import {
  ACTIVE_STATUSES,
  ExecutionStatusTag,
  PaymentStatusTag,
  SimulateTag,
  StepStatusTag,
  UnbindStatusTag,
} from '../components/tags'
import { useUser } from '../user/UserContext'
import { pointsCell } from './ExecutionListPage'
import { DebugPanel } from './DebugPanel'
import { LiveBrowser } from './LiveBrowser'
import { ScreenshotThumb } from './Screenshot'

const POLL_MS = 2000

function stepNumClass(s: StepStatus): string {
  switch (s) {
    case 'succeeded':
      return 'done'
    case 'failed':
    case 'declined':
    case 'unknown':
      return 'fail'
    case 'waiting':
    case 'blocked':
      return 'warn'
    case 'running':
    case 'submitting':
      return 'run'
    default:
      return ''
  }
}

function stepNumContent(s: StepStatus, seq: number) {
  if (s === 'succeeded') return '✓'
  if (s === 'failed' || s === 'declined' || s === 'unknown') return '!'
  if (s === 'skipped') return '–'
  return seq
}

export function ExecutionDetailPage() {
  const { id = '' } = useParams()
  const toast = useToast()
  const { refreshMe, isAdmin } = useUser()
  const [ex, setEx] = useState<ExecutionDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<null | 'resume' | 'cancel'>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)

  const load = useCallback(async () => {
    try {
      const d = await api.execution(id)
      setEx(d)
      setError(null)
    } catch (e) {
      setError(errorMessage(e))
    }
  }, [id])

  useEffect(() => {
    setEx(null)
    void load()
  }, [load])

  const active = !!ex && ACTIVE_STATUSES.includes(ex.status)

  // 进行中时每 2 秒轮询
  useEffect(() => {
    if (!active) return
    const t = window.setInterval(() => void load(), POLL_MS)
    return () => window.clearInterval(t)
  }, [active, load])

  // 执行结束后刷新余额（可能有退款）
  useEffect(() => {
    if (ex && !active) void refreshMe()
  }, [ex?.status, active, refreshMe]) // eslint-disable-line react-hooks/exhaustive-deps

  const resume = async () => {
    setBusy('resume')
    try {
      const d = await api.resumeExecution(id)
      if (d && typeof d === 'object' && 'steps' in d) setEx(d)
      else await load()
      toast.success('已通知继续执行')
    } catch (e) {
      toast.fromError(e, '继续执行失败')
    } finally {
      setBusy(null)
    }
  }

  const cancel = async () => {
    setBusy('cancel')
    try {
      const d = await api.cancelExecution(id)
      if (d && typeof d === 'object' && 'steps' in d) setEx(d)
      else await load()
      setConfirmCancel(false)
      toast.success('执行已取消')
      void refreshMe()
    } catch (e) {
      toast.fromError(e, '取消失败')
    } finally {
      setBusy(null)
    }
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

  const canCancel = ex.status === 'queued' || ex.status === 'waiting_for_user'
  const isSim = ex.mode === 'simulate'
  const debugPaused = ex.debug && ex.status === 'waiting_for_user' && !!ex.message?.match(/^(调试暂停|断点|流程走完)/)
  const heldAtEnd = debugPaused && !!ex.message?.startsWith('流程走完')

  return (
    <>
      <div className="crumb" style={{ marginBottom: 8 }}>
        <Link to="/executions">← 返回执行记录</Link>
      </div>
      <PageTitle
        title={
          <>
            {ex.workflow_name} <ExecutionStatusTag status={ex.status} /> {isSim && <SimulateTag />}
          </>
        }
        desc={
          <>
            <span className="mono">{ex.code}</span>
            {ex.version ? ` · 版本 v${ex.version}` : ''}
            {active && ' · 自动刷新中'}
          </>
        }
      >
        <div className="actions">
          {ex.status === 'waiting_for_user' && (
            <button className="btn primary" onClick={resume} disabled={!!busy}>
              {busy === 'resume' ? '提交中…' : heldAtEnd ? '结束并关闭浏览器' : debugPaused ? '继续（重试当前步骤）' : '我已处理，继续执行'}
            </button>
          )}
          {canCancel && (
            <button className="btn danger" onClick={() => setConfirmCancel(true)} disabled={!!busy}>
              {debugPaused ? '结束调试' : '取消执行'}
            </button>
          )}
        </div>
      </PageTitle>

      {error && <div className="alert amber">刷新失败：{error}（显示的是最近一次获取的数据）</div>}

      {ex.status === 'payment_unknown' && (
        <div className="alert red">
          <strong>付款结果不明</strong>
          系统不会自动重试付款，请先到支付平台核实扣款状态。
          {ex.message && <div style={{ marginTop: 6 }}>{ex.message}</div>}
        </div>
      )}
      {ex.status === 'waiting_for_user' && (
        <div className="alert amber">
          <strong>{debugPaused ? '调试暂停（浏览器保持打开）' : '等待用户处理'}</strong>
          {ex.message || '执行已暂停在人工检查点，请在浏览器中完成验证或处理后点击“我已处理，继续执行”。'}
        </div>
      )}
      {isSim && (
        <div className="alert green">
          <strong>模拟运行</strong>
          本次为模拟执行，不扣积分；执行器会在“提交付款”步骤前拒绝并停止，不会真实扣款。
        </div>
      )}
      {ex.payment_status === 'paid' && ex.unbind_status === 'failed' && (
        <div className="alert amber">
          <strong>已付款，但支付方式解绑失败</strong>
          请到平台手动删除已保存的银行卡。系统不会回到付款步骤。
        </div>
      )}

      {isAdmin && (active || ex.debug) && <LiveBrowser active={active && ex.status !== 'queued'} />}

      <div className="grid cols">
        <div className="card panel">
          <div className="panel-head">
            <h2>基本信息</h2>
          </div>
          <div className="kv">
            <div>
              <span>执行 ID</span>
              <b className="mono">{ex.code}</b>
            </div>
            <div>
              <span>编排</span>
              <b>
                {ex.workflow_name}
                {ex.version ? ` v${ex.version}` : ''}
              </b>
            </div>
            <div>
              <span>用户</span>
              <b>{ex.user_name}</b>
            </div>
            <div>
              <span>模式</span>
              <b>{isSim ? '模拟运行' : '正式执行'}</b>
            </div>
            <div>
              <span>创建时间</span>
              <b>{formatFullTime(ex.created_at)}</b>
            </div>
            <div>
              <span>开始时间</span>
              <b>{formatFullTime(ex.started_at)}</b>
            </div>
            <div>
              <span>完成时间</span>
              <b>{formatFullTime(ex.finished_at)}</b>
            </div>
            <div>
              <span>耗时</span>
              <b>{formatDuration(ex.started_at, ex.finished_at)}</b>
            </div>
            <div>
              <span>积分</span>
              <b>{pointsCell(ex)}</b>
            </div>
            <div>
              <span>当前步骤</span>
              <b>{ex.current_step ?? '—'}</b>
            </div>
            <div>
              <span>账号资料 ID</span>
              <b className="mono">{ex.inputs?.account_id ?? '—'}</b>
            </div>
            <div>
              <span>银行卡资料 ID</span>
              <b className="mono">{ex.inputs?.payment_method_id ?? '—'}</b>
            </div>
            {ex.inputs?.session && (
              <div>
                <span>登录 Session</span>
                <b>已提供（执行结束后清除）</b>
              </div>
            )}
            {ex.inputs?.backup_payment_method_ids && ex.inputs.backup_payment_method_ids.length > 0 && (
              <div>
                <span>备用卡资料 ID</span>
                <b className="mono">{ex.inputs.backup_payment_method_ids.join('、')}</b>
              </div>
            )}
          </div>
          {ex.error && (
            <div className="alert red" style={{ marginTop: 16, marginBottom: 0 }}>
              <strong>错误信息</strong>
              {ex.error}
            </div>
          )}
          {ex.message && ex.status !== 'payment_unknown' && ex.status !== 'waiting_for_user' && (
            <div className="sub" style={{ marginTop: 12, fontSize: 12 }}>
              {ex.message}
            </div>
          )}
        </div>
        <div className="card panel">
          <div className="panel-head">
            <h2>付款与解绑</h2>
          </div>
          <div className="checkline" style={{ borderTop: 0 }}>
            <span>付款状态</span>
            <PaymentStatusTag status={ex.payment_status} />
          </div>
          <div className="checkline">
            <span>解绑状态</span>
            <UnbindStatusTag status={ex.unbind_status} />
          </div>
          <div className="checkline">
            <span>积分退回</span>
            <b>{ex.refunded ? '已退回' : '否'}</b>
          </div>
          <div className="sub" style={{ marginTop: 10 }}>
            只有明确付款成功后才会解绑支付方式；付款结果不明时停止执行、不自动重试。
          </div>
        </div>
      </div>

      {isAdmin && <DebugPanel ex={ex} />}

      <div className="card panel">
        <div className="panel-head">
          <h2>步骤时间线</h2>
          <span className="sub">共 {ex.steps.length} 步</span>
        </div>
        {ex.steps.length === 0 ? (
          <Empty>{active ? '等待执行器开始…' : '没有步骤记录'}</Empty>
        ) : (
          [...ex.steps]
            .sort((a, b) => a.seq - b.seq)
            .map((s) => (
              <div className="step" key={`${s.seq}-${s.step_id}`}>
                <div className={`stepnum ${stepNumClass(s.status)}`}>{stepNumContent(s.status, s.seq)}</div>
                <div className="stepbody">
                  <div className="step-title">
                    <span>
                      <i className="step-type">{s.type}</i>
                      {s.name || s.step_id}
                      {s.type === 'payment_submit' && (
                        <span className="tag red" style={{ marginLeft: 8 }}>
                          受保护步骤
                        </span>
                      )}
                    </span>
                    <StepStatusTag status={s.status} />
                  </div>
                  <div className="step-desc">
                    开始 {formatTime(s.started_at)}
                    {s.finished_at && ` · 结束 ${formatTime(s.finished_at)} · 耗时 ${formatDuration(s.started_at, s.finished_at)}`}
                  </div>
                  {s.message && <div className="step-msg">{s.message}</div>}
                  {s.screenshot && <ScreenshotThumb executionId={ex.id} name={s.screenshot} title={s.name || s.step_id} />}
                </div>
              </div>
            ))
        )}
      </div>

      {confirmCancel && (
        <ConfirmModal
          title="取消执行"
          message={
            ex.status === 'queued'
              ? '执行尚未启动浏览器，取消后将退回本次扣除的积分。'
              : '取消后执行将停止。若浏览器已启动，积分不会退回。'
          }
          confirmText="确认取消"
          danger
          busy={busy === 'cancel'}
          onConfirm={cancel}
          onClose={() => setConfirmCancel(false)}
        />
      )}
    </>
  )
}
