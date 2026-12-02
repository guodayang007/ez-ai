import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type ExecutionStatus, type ExecutionSummary } from '../api'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { formatTime } from '../components/format'
import { EXECUTION_STATUS, ExecutionStatusTag, SimulateTag } from '../components/tags'
import { useAsync } from '../components/useAsync'
import { useUser } from '../user/UserContext'

export function pointsCell(e: ExecutionSummary) {
  if (e.mode === 'simulate') return <span className="muted">不扣积分</span>
  if (e.refunded) return <span className="muted">已退回</span>
  return e.points_charged ? `−${e.points_charged}` : '—'
}

export function ExecutionListPage() {
  const { isAdmin } = useUser()
  const [status, setStatus] = useState<ExecutionStatus | ''>('')
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')

  // 搜索输入防抖
  useEffect(() => {
    const t = window.setTimeout(() => setQ(qInput.trim()), 350)
    return () => window.clearTimeout(t)
  }, [qInput])

  const { data, loading, error, reload } = useAsync(() => api.executions({ status, q }), [status, q])

  return (
    <>
      <PageTitle
        title="执行记录"
        desc={isAdmin ? '查看所有用户的编排运行状态、步骤证据和积分扣除结果。' : '查看你触发的执行状态、步骤证据和积分扣除结果。'}
      >
        <button className="btn" onClick={reload} disabled={loading}>
          刷新
        </button>
      </PageTitle>
      <div className="filters">
        <input
          className="search"
          placeholder={isAdmin ? '⌕　搜索执行 ID / 编排 / 用户' : '⌕　搜索执行 ID / 编排'}
          value={qInput}
          onChange={(e) => setQInput(e.target.value)}
        />
        <select className="select" value={status} onChange={(e) => setStatus(e.target.value as ExecutionStatus | '')}>
          <option value="">所有状态</option>
          {(Object.keys(EXECUTION_STATUS) as ExecutionStatus[]).map((s) => (
            <option key={s} value={s}>
              {EXECUTION_STATUS[s][0]}
            </option>
          ))}
        </select>
      </div>
      <div className="card table-wrap">
        {loading && !data ? (
          <Loading />
        ) : error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : !data || data.length === 0 ? (
          <Empty
            action={
              !status && !q ? (
                <Link className="btn primary small" to="/catalog">
                  去编排市场
                </Link>
              ) : undefined
            }
          >
            {status || q ? '没有符合筛选条件的执行' : '还没有执行记录'}
          </Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>执行 ID</th>
                <th>编排</th>
                {isAdmin && <th>用户</th>}
                <th>状态</th>
                <th>当前步骤</th>
                <th>创建时间</th>
                <th>积分</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {data.map((e) => (
                <tr key={e.id}>
                  <td className="mono">{e.code}</td>
                  <td>
                    {e.workflow_name} {e.version ? <span className="sub">v{e.version}</span> : null}{' '}
                    {e.mode === 'simulate' && <SimulateTag />}
                  </td>
                  {isAdmin && <td>{e.user_name}</td>}
                  <td>
                    <ExecutionStatusTag status={e.status} />
                  </td>
                  <td>{e.current_step ?? (e.status === 'succeeded' ? '流程完成' : '—')}</td>
                  <td>{formatTime(e.created_at)}</td>
                  <td>{pointsCell(e)}</td>
                  <td>
                    <Link className="btn small" to={`/executions/${e.id}`}>
                      {e.status === 'waiting_for_user' ? '处理' : e.status === 'payment_unknown' ? '核实结果' : '查看'}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
