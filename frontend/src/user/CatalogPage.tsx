import { useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError, newIdempotencyKey, type CatalogItem, type ExecutionInputs, type Platform, type WorkflowInput } from '../api'
import { Modal } from '../components/Modal'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { useToast } from '../components/Toast'
import { formatNumber } from '../components/format'
import { PLATFORMS, PlatformIcon, platformLabel } from '../components/tags'
import { useAsync } from '../components/useAsync'
import { InputsPicker, inputsReady, loadRememberedInputs, pickInputs, rememberInputs } from './InputsPicker'
import { useUser } from './UserContext'

export function CatalogPage() {
  const { me } = useUser()
  const { data, loading, error, reload } = useAsync(() => api.catalog(), [])
  const [platform, setPlatform] = useState<Platform | ''>('')
  const [q, setQ] = useState('')
  const [target, setTarget] = useState<CatalogItem | null>(null)

  const items = useMemo(() => {
    const kw = q.trim().toLowerCase()
    return (data ?? []).filter(
      (c) => (!platform || c.platform === platform) && (!kw || c.name.toLowerCase().includes(kw)),
    )
  }, [data, platform, q])

  return (
    <>
      <PageTitle title="编排市场" desc="选择已发布的浏览器编排，按次执行并查看结果。" />
      <div className="card credit">
        <div className="stat-icon">✦</div>
        <div>
          <div className="credit-label">我的积分余额</div>
          <div className="credit-num">
            {me ? formatNumber(me.points) : '—'}{' '}
            <span style={{ fontSize: 12, fontWeight: 500, color: 'var(--muted)' }}>积分</span>
          </div>
        </div>
        <Link className="btn" style={{ marginLeft: 'auto' }} to="/points">
          查看流水
        </Link>
      </div>
      <div className="filters">
        <input className="search" placeholder="⌕　搜索可用编排" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="select" value={platform} onChange={(e) => setPlatform(e.target.value as Platform | '')}>
          <option value="">全部平台</option>
          {PLATFORMS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </div>
      {loading && !data ? (
        <Loading />
      ) : error ? (
        <div className="card">
          <ErrorState message={error} onRetry={reload} />
        </div>
      ) : items.length === 0 ? (
        <div className="card">
          <Empty>{(data?.length ?? 0) === 0 ? '暂无已发布的编排' : '没有符合筛选条件的编排'}</Empty>
        </div>
      ) : (
        <div className="consumer">
          {items.map((c) => (
            <div className="card flow-card" key={c.version_id}>
              <PlatformIcon platform={c.platform} />
              <h3>{c.name}</h3>
              <p>{c.description || '暂无说明'}</p>
              <div className="sub">
                版本 v{c.version} · {platformLabel(c.platform)}
                {c.inputs.length > 0 &&
                  ` · 需要${c.inputs.map((i) => INPUT_NAMES[i]).join('、')}`}
              </div>
              <div className="flow-meta">
                <b>{formatNumber(c.price)} 积分</b>
                <button className="btn primary small" onClick={() => setTarget(c)}>
                  开始执行
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
      {target && <StartModal item={target} onClose={() => setTarget(null)} />}
    </>
  )
}

const INPUT_NAMES: Record<WorkflowInput, string> = { account_id: '账号', payment_method_id: '银行卡', session: 'Session' }

function StartModal({ item, onClose }: { item: CatalogItem; onClose: () => void }) {
  const { me, refreshMe } = useUser()
  const toast = useToast()
  const navigate = useNavigate()
  const [value, setValue] = useState<ExecutionInputs>(() => loadRememberedInputs(item.platform))
  const [busy, setBusy] = useState(false)
  const [insufficient, setInsufficient] = useState<string | null>(null)
  // 同一次弹窗内重复点击复用同一个幂等键，避免重复扣分
  const idemKey = useRef<string>(newIdempotencyKey())

  const ready = inputsReady(item.inputs, value)
  const lowBalance = me ? me.points < item.price : false

  const submit = async () => {
    setBusy(true)
    setInsufficient(null)
    try {
      const picked = pickInputs(item.inputs, value, true)
      const ex = await api.createExecution(item.version_id, picked, idemKey.current)
      rememberInputs(item.platform, picked)
      toast.success('执行已创建')
      void refreshMe()
      navigate(`/executions/${ex.id}`)
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setInsufficient(e.message || '积分余额不足')
        void refreshMe()
      } else {
        toast.fromError(e, '创建执行失败')
      }
      setBusy(false)
    }
  }

  return (
    <Modal
      title="确认执行"
      size="mid"
      onClose={() => !busy && onClose()}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button className="btn primary" onClick={submit} disabled={busy || !ready}>
            {busy ? '提交中…' : `确认执行（${formatNumber(item.price)} 积分）`}
          </button>
        </>
      }
    >
      <p>
        「{item.name}」v{item.version}。本次执行将消耗 <b>{formatNumber(item.price)}</b> 积分
        {me && `，当前余额 ${formatNumber(me.points)} 积分`}。执行期间如付款结果不明确，系统会停止并等待人工核实，不会自动重试付款。
      </p>
      {(insufficient || lowBalance) && (
        <div className="alert red">
          <strong>积分余额不足</strong>
          {insufficient ?? `本次需要 ${formatNumber(item.price)} 积分，请联系管理员补充积分。`}
        </div>
      )}
      <InputsPicker
        inputs={item.inputs}
        platform={item.platform}
        sessionType={item.session_type}
        value={value}
        onChange={setValue}
        allowBackups
      />
    </Modal>
  )
}
