import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { ErrorState, Loading, Empty, PageTitle } from '../components/States'
import { formatNumber, formatTime } from '../components/format'
import { ExecutionStatusTag, PlatformIcon, SimulateTag, WorkflowStatusTag } from '../components/tags'
import { useAsync } from '../components/useAsync'
import { useUser } from '../user/UserContext'

export function OverviewPage() {
  const { me } = useUser()
  const navigate = useNavigate()
  const { data, loading, error, reload } = useAsync(() => api.overview(), [])

  return (
    <>
      <PageTitle title={`你好，${me?.display_name ?? '管理员'}`} desc="这里是浏览器编排平台的运行概况。">
        <button className="btn primary" onClick={() => navigate('/workflows?new=1')}>
          ＋ 创建编排
        </button>
      </PageTitle>

      {loading && !data ? (
        <Loading />
      ) : error && !data ? (
        <div className="card">
          <ErrorState message={error} onRetry={reload} />
        </div>
      ) : data ? (
        <>
          {data.today.attention > 0 ? (
            <div className="banner" style={{ background: 'var(--amber)', borderColor: '#f3dfb8' }}>
              <div className="banner-icon">!</div>
              <div>
                <strong>今日有 {data.today.attention} 个执行需要关注</strong>
                <span>包括等待用户处理与付款结果不明的执行，请及时核实。</span>
              </div>
              <div className="right">
                <Link className="link" to="/executions">
                  去处理 →
                </Link>
              </div>
            </div>
          ) : (
            <div className="banner">
              <div className="banner-icon">✦</div>
              <div>
                <strong>暂无待处理异常</strong>
                <span>今日没有等待用户处理或付款结果不明的执行。</span>
              </div>
            </div>
          )}

          <div className="grid stats">
            <div className="card stat">
              <div className="stat-top">
                已发布编排<div className="stat-icon">⌘</div>
              </div>
              <div className="value">{formatNumber(data.published_count)}</div>
              <div className="hint">平台用户 {formatNumber(data.user_count)} 人</div>
            </div>
            <div className="card stat">
              <div className="stat-top">
                今日执行<div className="stat-icon">↗</div>
              </div>
              <div className="value">{formatNumber(data.today.total)}</div>
              <div className="hint">
                <span className="positive">{data.today.succeeded} 成功</span> · {data.today.active} 进行中 ·{' '}
                {data.today.failed} 失败
              </div>
            </div>
            <div className="card stat">
              <div className="stat-top">
                需要关注<div className="stat-icon">!</div>
              </div>
              <div className="value">{formatNumber(data.today.attention)}</div>
              <div className="hint">等待用户 + 付款结果不明</div>
            </div>
            <div className="card stat">
              <div className="stat-top">
                积分消耗<div className="stat-icon">✦</div>
              </div>
              <div className="value">{formatNumber(data.points_consumed_today)}</div>
              <div className="hint">今日累计消耗</div>
            </div>
          </div>

          <div className="grid cols">
            <div className="card panel">
              <div className="panel-head">
                <h2>热门编排</h2>
                <Link className="link" to="/workflows">
                  查看全部 →
                </Link>
              </div>
              {data.popular_workflows.length === 0 ? (
                <Empty>暂无编排</Empty>
              ) : (
                data.popular_workflows.map((w) => (
                  <div className="row" key={w.id}>
                    <div className="flow-left">
                      <span style={{ marginRight: 11 }}>
                        <PlatformIcon platform={w.platform} />
                      </span>
                      <div>
                        <Link className="flowname" to={`/workflows/${w.id}`}>
                          {w.name}
                        </Link>
                        <div className="sub">
                          {w.latest_version ? `v${w.latest_version}` : '未发布'} · 执行 {formatNumber(w.execution_count)} 次
                          {w.last_executed_at ? ` · 最近执行 ${formatTime(w.last_executed_at)}` : ''}
                        </div>
                      </div>
                    </div>
                    <WorkflowStatusTag status={w.status} />
                  </div>
                ))
              )}
            </div>
            <div className="card panel">
              <div className="panel-head">
                <h2>今日概况</h2>
              </div>
              <div className="checkline" style={{ borderTop: 0 }}>
                <span>成功</span>
                <b>{data.today.succeeded}</b>
              </div>
              <div className="checkline">
                <span>进行中（排队 / 执行中 / 等待用户）</span>
                <b>{data.today.active}</b>
              </div>
              <div className="checkline">
                <span>失败</span>
                <b>{data.today.failed}</b>
              </div>
              <div className="checkline">
                <span>需要关注</span>
                <b>{data.today.attention}</b>
              </div>
              <div className="checkline">
                <span>积分消耗</span>
                <b>{formatNumber(data.points_consumed_today)}</b>
              </div>
            </div>
          </div>

          <div className="card panel">
            <div className="panel-head">
              <h2>最近执行</h2>
              <Link className="link" to="/executions">
                查看记录 →
              </Link>
            </div>
            {data.recent_executions.length === 0 ? (
              <Empty>暂无执行记录</Empty>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>执行任务</th>
                      <th>用户</th>
                      <th>状态</th>
                      <th>时间</th>
                      <th>积分</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_executions.map((e) => (
                      <tr key={e.id}>
                        <td>
                          {e.workflow_name} {e.mode === 'simulate' && <SimulateTag />}
                        </td>
                        <td>{e.user_name}</td>
                        <td>
                          <ExecutionStatusTag status={e.status} />
                        </td>
                        <td>{formatTime(e.created_at)}</td>
                        <td>{e.points_charged ? `−${e.points_charged}` : '—'}</td>
                        <td>
                          <Link className="btn small" to={`/executions/${e.id}`}>
                            查看
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      ) : null}
    </>
  )
}
