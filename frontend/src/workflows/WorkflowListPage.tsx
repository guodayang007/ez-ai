import { useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Platform, type WorkflowListItem, type WorkflowStatus } from '../api'
import { ConfirmModal, Modal } from '../components/Modal'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { useToast } from '../components/Toast'
import { formatNumber, formatTime } from '../components/format'
import { PLATFORMS, PlatformIcon, platformLabel, WorkflowStatusTag } from '../components/tags'
import { useAsync } from '../components/useAsync'

const TABS: { key: WorkflowStatus | 'all'; label: string }[] = [
  { key: 'all', label: '全部编排' },
  { key: 'published', label: '已发布' },
  { key: 'draft', label: '草稿' },
  { key: 'inactive', label: '已停用' },
]

export function WorkflowListPage() {
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const { data, loading, error, reload } = useAsync(() => api.workflows(), [])
  const [tab, setTab] = useState<WorkflowStatus | 'all'>('all')
  const [q, setQ] = useState('')
  const [platform, setPlatform] = useState<Platform | ''>('')
  const [toggleTarget, setToggleTarget] = useState<WorkflowListItem | null>(null)
  const [busy, setBusy] = useState(false)
  const showCreate = params.get('new') === '1'

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: 0, published: 0, draft: 0, inactive: 0 }
    for (const w of data ?? []) {
      c.all++
      c[w.status]++
    }
    return c
  }, [data])

  const rows = useMemo(() => {
    const kw = q.trim().toLowerCase()
    return (data ?? []).filter(
      (w) =>
        (tab === 'all' || w.status === tab) &&
        (!platform || w.platform === platform) &&
        (!kw || w.name.toLowerCase().includes(kw)),
    )
  }, [data, tab, q, platform])

  const doToggle = async () => {
    if (!toggleTarget) return
    setBusy(true)
    try {
      if (toggleTarget.status === 'inactive') {
        await api.activateWorkflow(toggleTarget.id)
        toast.success('编排已重新启用')
      } else {
        await api.deactivateWorkflow(toggleTarget.id)
        toast.success('编排已停用，用户将无法再触发')
      }
      setToggleTarget(null)
      await reload()
    } catch (e) {
      toast.fromError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageTitle title="编排管理" desc="设计、验证并发布可复用的浏览器执行流程。">
        <button className="btn primary" onClick={() => setParams({ new: '1' })}>
          ＋ 新建编排
        </button>
      </PageTitle>
      <div className="subtabs">
        {TABS.map((t) => (
          <span key={t.key} className={tab === t.key ? 'active' : ''} onClick={() => setTab(t.key)}>
            {t.label}　{counts[t.key] ?? 0}
          </span>
        ))}
      </div>
      <div className="filters">
        <input className="search" placeholder="⌕　搜索编排名称" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="select" value={platform} onChange={(e) => setPlatform(e.target.value as Platform | '')}>
          <option value="">所有平台</option>
          {PLATFORMS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </div>
      <div className="card table-wrap">
        {loading && !data ? (
          <Loading />
        ) : error && !data ? (
          <ErrorState message={error} onRetry={reload} />
        ) : rows.length === 0 ? (
          <Empty
            action={
              (data?.length ?? 0) === 0 ? (
                <button className="btn primary small" onClick={() => setParams({ new: '1' })}>
                  ＋ 新建编排
                </button>
              ) : undefined
            }
          >
            {(data?.length ?? 0) === 0 ? '还没有任何编排' : '没有符合筛选条件的编排'}
          </Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>编排名称</th>
                <th>版本</th>
                <th>状态</th>
                <th>积分价格</th>
                <th>最近更新</th>
                <th>执行次数</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((w) => (
                <tr key={w.id}>
                  <td>
                    <div className="platform">
                      <PlatformIcon platform={w.platform} />
                      <div>
                        <b>{w.name}</b>
                        <div className="sub">
                          {w.description || '暂无说明'} · {platformLabel(w.platform)}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td>
                    {w.latest_version ? `v${w.latest_version}` : '—'}
                    {w.has_unpublished_changes && w.latest_version ? (
                      <div className="sub">有未发布修改</div>
                    ) : null}
                  </td>
                  <td>
                    <WorkflowStatusTag status={w.status} />
                  </td>
                  <td>
                    {w.latest_price ?? w.draft_price} 积分
                    {w.latest_price !== null && w.latest_price !== w.draft_price && (
                      <div className="sub">草稿 {w.draft_price} 积分</div>
                    )}
                  </td>
                  <td>{formatTime(w.updated_at)}</td>
                  <td>{w.execution_count ? formatNumber(w.execution_count) : '—'}</td>
                  <td>
                    <div className="actions">
                      <button className="btn small" onClick={() => navigate(`/workflows/${w.id}`)}>
                        {w.status === 'draft' ? '继续编辑' : '编辑草稿'}
                      </button>
                      {w.status === 'published' && (
                        <button className="btn small danger" onClick={() => setToggleTarget(w)}>
                          停用
                        </button>
                      )}
                      {w.status === 'inactive' && w.latest_version ? (
                        <button className="btn small" onClick={() => setToggleTarget(w)}>
                          启用
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && <CreateWorkflowModal onClose={() => setParams({})} onCreated={(id) => navigate(`/workflows/${id}`)} />}

      {toggleTarget && (
        <ConfirmModal
          title={toggleTarget.status === 'inactive' ? '启用编排' : '停用编排'}
          message={
            toggleTarget.status === 'inactive'
              ? `启用后「${toggleTarget.name}」的最新版本 v${toggleTarget.latest_version} 将重新出现在编排市场。`
              : `停用后「${toggleTarget.name}」不再接受新的执行，已在运行或已完成的执行不受影响。`
          }
          confirmText={toggleTarget.status === 'inactive' ? '启用' : '停用'}
          danger={toggleTarget.status !== 'inactive'}
          busy={busy}
          onConfirm={doToggle}
          onClose={() => setToggleTarget(null)}
        />
      )}
    </>
  )
}

function CreateWorkflowModal({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const toast = useToast()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [platform, setPlatform] = useState<Platform>('chatgpt')
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!name.trim()) {
      toast.error('请填写编排名称')
      return
    }
    setBusy(true)
    try {
      const w = await api.createWorkflow({ name: name.trim(), description: description.trim(), platform })
      toast.success('编排已创建')
      onCreated(w.id)
    } catch (e) {
      toast.fromError(e, '创建失败')
      setBusy(false)
    }
  }

  return (
    <Modal
      title="新建编排"
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button className="btn primary" onClick={submit} disabled={busy}>
            {busy ? '创建中…' : '创建并编辑'}
          </button>
        </>
      }
    >
      <div className="field">
        <label>编排名称</label>
        <input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="例如：ChatGPT Plus 订阅续费" />
      </div>
      <div className="field">
        <label>说明</label>
        <textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="让用户知道该编排的用途和适用场景" />
      </div>
      <div className="field">
        <label>平台</label>
        <select value={platform} onChange={(e) => setPlatform(e.target.value as Platform)}>
          {PLATFORMS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </div>
    </Modal>
  )
}
