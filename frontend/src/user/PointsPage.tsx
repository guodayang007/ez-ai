import { useState } from 'react'
import { api, type LedgerReason, type User } from '../api'
import { Modal } from '../components/Modal'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { useToast } from '../components/Toast'
import { formatNumber, formatTime } from '../components/format'
import { useAsync } from '../components/useAsync'
import { Link } from 'react-router-dom'
import { useUser } from './UserContext'

const REASON: Record<LedgerReason, string> = {
  execution: '执行消费',
  refund: '退回',
  admin_adjust: '管理员调整',
}

export function PointsPage() {
  const { me, isAdmin, refreshMe } = useUser()
  const { data, loading, error, reload } = useAsync(() => api.ledger(), [])
  const [showAdjust, setShowAdjust] = useState(false)

  return (
    <>
      <PageTitle title="积分流水" desc="积分余额和执行扣分明细。">
        {isAdmin && (
          <button className="btn primary" onClick={() => setShowAdjust(true)}>
            调整积分
          </button>
        )}
      </PageTitle>
      <div className="card credit">
        <div className="stat-icon">✦</div>
        <div>
          <div className="credit-label">当前余额</div>
          <div className="credit-num">{me ? `${formatNumber(me.points)} 积分` : '—'}</div>
        </div>
      </div>
      <div className="card table-wrap">
        {loading && !data ? (
          <Loading />
        ) : error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : !data || data.length === 0 ? (
          <Empty>暂无积分流水</Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>时间</th>
                <th>类型</th>
                <th>说明</th>
                <th>变动</th>
                <th>余额</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id}>
                  <td>{formatTime(r.created_at)}</td>
                  <td>{REASON[r.reason] ?? r.reason}</td>
                  <td>
                    {r.execution_id ? (
                      <Link className="inline-link" to={`/executions/${r.execution_id}`}>
                        {r.workflow_name ?? '查看执行'}
                      </Link>
                    ) : (
                      (r.workflow_name ?? '')
                    )}
                    {r.note && <div className="sub">{r.note}</div>}
                    {!r.execution_id && !r.workflow_name && !r.note && '—'}
                  </td>
                  <td className={r.delta < 0 ? 'neg' : 'pos'}>
                    {r.delta > 0 ? '+' : '−'}
                    {formatNumber(Math.abs(r.delta))}
                  </td>
                  <td>{formatNumber(r.balance_after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {showAdjust && (
        <AdjustModal
          selfId={me?.id}
          onClose={() => setShowAdjust(false)}
          onDone={(u) => {
            setShowAdjust(false)
            if (u.id === me?.id) {
              void refreshMe()
              void reload()
            }
          }}
        />
      )}
    </>
  )
}

function AdjustModal({
  selfId,
  onClose,
  onDone,
}: {
  selfId?: string
  onClose: () => void
  onDone: (u: User) => void
}) {
  const toast = useToast()
  const users = useAsync(() => api.users(), [])
  const [userId, setUserId] = useState('')
  const [delta, setDelta] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const list = users.data ?? []
  const effectiveId = userId || list.find((u) => u.id !== selfId)?.id || list[0]?.id || ''
  const selected = list.find((u) => u.id === effectiveId)
  const n = Number(delta)
  const valid = !!effectiveId && delta.trim() !== '' && Number.isInteger(n) && n !== 0 && note.trim() !== ''
  const negativeResult = selected ? selected.points + (Number.isFinite(n) ? n : 0) < 0 : false

  const submit = async () => {
    if (!valid) return
    setBusy(true)
    try {
      const u = await api.adjustPoints(effectiveId, n, note.trim())
      toast.success(`已为 ${u.display_name} 调整 ${n > 0 ? '+' : ''}${n} 积分，当前余额 ${formatNumber(u.points)}`)
      onDone(u)
    } catch (e) {
      toast.fromError(e, '调整失败')
      setBusy(false)
    }
  }

  return (
    <Modal
      title="调整积分"
      onClose={() => !busy && onClose()}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button className="btn primary" onClick={submit} disabled={busy || !valid || negativeResult}>
            {busy ? '提交中…' : '确认调整'}
          </button>
        </>
      }
    >
      {users.loading ? (
        <Loading text="读取用户…" />
      ) : users.error ? (
        <div className="errors">读取用户失败：{users.error}</div>
      ) : (
        <>
          <div className="field">
            <label>用户</label>
            <select value={effectiveId} onChange={(e) => setUserId(e.target.value)}>
              {list.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.display_name}（{u.id}）· 余额 {formatNumber(u.points)}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>调整数量（正数增加，负数扣减）</label>
            <input type="number" step={1} value={delta} onChange={(e) => setDelta(e.target.value)} placeholder="例如 500 或 -100" />
            {delta !== '' && (!Number.isInteger(n) || n === 0) && <small style={{ color: '#bd5646' }}>请输入非 0 的整数</small>}
            {negativeResult && <small style={{ color: '#bd5646' }}>调整后余额不能为负</small>}
          </div>
          <div className="field">
            <label>备注</label>
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="例如：活动补充积分" />
          </div>
        </>
      )}
    </Modal>
  )
}
