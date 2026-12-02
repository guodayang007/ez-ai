import { api } from '../api'
import { ErrorState, Loading, PageTitle } from '../components/States'
import { useAsync } from '../components/useAsync'

const Enabled = ({ on }: { on: boolean }) =>
  on ? <span className="tag green">已启用</span> : <span className="tag gray">未启用</span>

export function SettingsPage() {
  const { data, loading, error, reload } = useAsync(() => api.settings(), [])

  return (
    <>
      <PageTitle title="设置" desc="查看执行服务、安全策略和默认参数（只读）。" />
      <div className="card panel" style={{ maxWidth: 760 }}>
        {loading && !data ? (
          <Loading />
        ) : error && !data ? (
          <ErrorState message={error} onRetry={reload} />
        ) : data ? (
          <>
            <div className="panel-head">
              <h2>执行器</h2>
              {data.driver === 'camoufox' ? (
                <span className="tag green">可用</span>
              ) : (
                <span className="tag red">不可用</span>
              )}
            </div>
            <div className="checkline">
              <div>
                <b>{data.driver === 'camoufox' ? 'Camoufox 执行器' : '浏览器执行器'}</b>
                <div className="sub">{data.driver_detail || '—'}</div>
              </div>
              {data.driver === 'camoufox' ? (
                <span className="tag green">就绪</span>
              ) : (
                <span className="tag red">未就绪</span>
              )}
            </div>
            <div className="checkline">
              <div>
                <b>无头模式</b>
                <div className="sub">浏览器是否在后台运行、不显示窗口</div>
              </div>
              <b>{data.headless ? '是' : '否'}</b>
            </div>
            <div className="checkline">
              <div>
                <b>并发执行数</b>
                <div className="sub">首版按顺序执行，保护账号和付款状态</div>
              </div>
              <b>{data.concurrency}</b>
            </div>
            <div className="checkline">
              <div>
                <b>默认步骤超时</b>
                <div className="sub">单步骤最长等待时间</div>
              </div>
              <b>{Math.round(data.default_step_timeout_ms / 1000)} 秒</b>
            </div>
            <div className="panel-head" style={{ marginTop: 20 }}>
              <h2>安全策略</h2>
            </div>
            <div className="checkline">
              <div>
                <b>模拟运行付款保护</b>
                <div className="sub">模拟执行器拒绝 payment_submit</div>
              </div>
              <Enabled on={data.policies.simulate_blocks_payment} />
            </div>
            <div className="checkline">
              <div>
                <b>结果不明时停止重试</b>
                <div className="sub">执行需人工核实，不重复提交付款</div>
              </div>
              <Enabled on={data.policies.stop_on_unknown} />
            </div>
            <div className="checkline">
              <div>
                <b>敏感资料引用</b>
                <div className="sub">运行时解密，执行记录只保存资料 ID</div>
              </div>
              <Enabled on={data.policies.secret_refs} />
            </div>
          </>
        ) : null}
      </div>
    </>
  )
}
