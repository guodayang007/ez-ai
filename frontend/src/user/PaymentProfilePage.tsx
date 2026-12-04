import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Account, type AccountBody, type PaymentMethod, type PaymentMethodBody, type Platform } from '../api'
import { ConfirmModal, Modal } from '../components/Modal'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { useToast } from '../components/Toast'
import { formatTime } from '../components/format'
import { PLATFORMS, PlatformIcon, platformLabel } from '../components/tags'
import { useAsync } from '../components/useAsync'
import { Field } from '../workflows/fields'
import { makeTestCard } from './testCard'

type Tab = 'accounts' | 'cards'

export function PaymentProfilePage() {
  const [params, setParams] = useSearchParams()
  const tab: Tab = params.get('tab') === 'cards' ? 'cards' : 'accounts'

  return (
    <>
      <PageTitle title="支付资料" desc="管理执行编排时使用的平台账号与银行卡。敏感字段加密保存，明文不会出现在任何页面或记录中。" />
      <div className="subtabs">
        <span className={tab === 'accounts' ? 'active' : ''} onClick={() => setParams({ tab: 'accounts' })}>
          平台账号
        </span>
        <span className={tab === 'cards' ? 'active' : ''} onClick={() => setParams({ tab: 'cards' })}>
          银行卡
        </span>
      </div>
      {tab === 'accounts' ? <AccountsTab /> : <CardsTab />}
    </>
  )
}

// ---------------- 平台账号 ----------------

function AccountsTab() {
  const toast = useToast()
  const { data, loading, error, reload } = useAsync(() => api.accounts(), [])
  const [editing, setEditing] = useState<Account | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Account | null>(null)
  const [busy, setBusy] = useState(false)

  const doDelete = async () => {
    if (!deleting) return
    setBusy(true)
    try {
      await api.deleteAccount(deleting.id)
      toast.success('账号已删除')
      setDeleting(null)
      await reload()
    } catch (e) {
      toast.fromError(e, '删除失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="filters" style={{ justifyContent: 'flex-end' }}>
        <button className="btn primary" onClick={() => setEditing('new')}>
          ＋ 添加账号
        </button>
      </div>
      <div className="card table-wrap">
        {loading && !data ? (
          <Loading />
        ) : error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : !data || data.length === 0 ? (
          <Empty
            action={
              <button className="btn primary small" onClick={() => setEditing('new')}>
                ＋ 添加账号
              </button>
            }
          >
            还没有保存平台账号
          </Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>账号</th>
                <th>邮箱</th>
                <th>密码</th>
                <th>添加时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.id}>
                  <td>
                    <div className="platform">
                      <PlatformIcon platform={a.platform} />
                      <div>
                        <b>{a.label}</b>
                        <div className="sub">{platformLabel(a.platform)}</div>
                      </div>
                    </div>
                  </td>
                  <td>{a.email}</td>
                  <td>{a.has_password ? <span className="tag green">已保存</span> : <span className="tag gray">未设置</span>}</td>
                  <td>{formatTime(a.created_at)}</td>
                  <td>
                    <div className="actions">
                      <button className="btn small" onClick={() => setEditing(a)}>
                        编辑
                      </button>
                      <button className="btn small danger" onClick={() => setDeleting(a)}>
                        删除
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editing && (
        <AccountModal
          account={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void reload()
          }}
        />
      )}
      {deleting && (
        <ConfirmModal
          title="删除账号"
          message={`确定删除账号「${deleting.label}」（${deleting.email}）吗？已有执行记录不受影响。`}
          confirmText="删除"
          danger
          busy={busy}
          onConfirm={doDelete}
          onClose={() => setDeleting(null)}
        />
      )}
    </>
  )
}

function AccountModal({ account, onClose, onSaved }: { account: Account | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [platform, setPlatform] = useState<Platform>(account?.platform ?? 'chatgpt')
  const [label, setLabel] = useState(account?.label ?? '')
  const [email, setEmail] = useState(account?.email ?? '')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!label.trim() || !email.trim()) {
      toast.error('请填写名称和邮箱')
      return
    }
    const body: AccountBody = { platform, label: label.trim(), email: email.trim() }
    if (password) body.password = password
    setBusy(true)
    try {
      if (account) await api.updateAccount(account.id, body)
      else await api.createAccount(body)
      toast.success(account ? '账号已更新' : '账号已添加')
      onSaved()
    } catch (e) {
      toast.fromError(e, '保存失败')
      setBusy(false)
    }
  }

  return (
    <Modal
      title={account ? '编辑账号' : '添加账号'}
      onClose={() => !busy && onClose()}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button className="btn primary" onClick={submit} disabled={busy}>
            {busy ? '保存中…' : '保存'}
          </button>
        </>
      }
    >
      <form autoComplete="off" onSubmit={(e) => (e.preventDefault(), void submit())}>
        <Field label="平台">
          <select value={platform} onChange={(e) => setPlatform(e.target.value as Platform)}>
            {PLATFORMS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="名称">
          <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="例如：个人 ChatGPT 账号" />
        </Field>
        <Field label="登录邮箱">
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="登录密码（可选）" hint={account ? '留空表示不修改' : '加密保存，仅在执行时按需解密'}>
          <input
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={account ? (account.has_password ? '已保存，留空不修改' : '未设置') : ''}
          />
        </Field>
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}

// ---------------- 银行卡 ----------------

function CardsTab() {
  const toast = useToast()
  const { data, loading, error, reload } = useAsync(() => api.paymentMethods(), [])
  const [editing, setEditing] = useState<PaymentMethod | 'new' | null>(null)
  const [deleting, setDeleting] = useState<PaymentMethod | null>(null)
  const [busy, setBusy] = useState(false)

  const [addingTest, setAddingTest] = useState(false)
  const addTestCard = async () => {
    setAddingTest(true)
    try {
      const body = makeTestCard()
      await api.createPaymentMethod(body)
      toast.success(`已添加${body.label}（尾号 ${body.number.slice(-4)}）`)
      await reload()
    } catch (e) {
      toast.fromError(e, '添加测试银行卡失败')
    } finally {
      setAddingTest(false)
    }
  }
  const testButton = (small?: boolean) => (
    <button
      className={small ? 'btn small' : 'btn'}
      onClick={addTestCard}
      disabled={addingTest}
      title="使用支付网关公开的测试卡号自动填写，不是真实银行卡"
    >
      {addingTest ? '添加中…' : '添加测试银行卡'}
    </button>
  )

  const doDelete = async () => {
    if (!deleting) return
    setBusy(true)
    try {
      await api.deletePaymentMethod(deleting.id)
      toast.success('银行卡已删除')
      setDeleting(null)
      await reload()
    } catch (e) {
      toast.fromError(e, '删除失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="filters" style={{ justifyContent: 'flex-end' }}>
        {testButton()}
        <button className="btn primary" onClick={() => setEditing('new')}>
          ＋ 添加银行卡
        </button>
      </div>
      <div className="card table-wrap">
        {loading && !data ? (
          <Loading />
        ) : error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : !data || data.length === 0 ? (
          <Empty
            action={
              <>
                {testButton(true)}{' '}
                <button className="btn primary small" onClick={() => setEditing('new')}>
                  ＋ 添加银行卡
                </button>
              </>
            }
          >
            还没有保存银行卡
          </Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>名称</th>
                <th>卡号</th>
                <th>持卡人</th>
                <th>有效期</th>
                <th>状态</th>
                <th>添加时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {data.map((c) => (
                <tr key={c.id}>
                  <td>
                    <b>{c.label}</b>
                  </td>
                  <td className="mono">•••• •••• •••• {c.last4}</td>
                  <td>{c.holder}</td>
                  <td>
                    {String(c.exp_month).padStart(2, '0')}/{String(c.exp_year).slice(-2)}
                  </td>
                  <td>{c.enabled ? <span className="tag green">可用</span> : <span className="tag gray">已停用</span>}</td>
                  <td>{formatTime(c.created_at)}</td>
                  <td>
                    <div className="actions">
                      <button className="btn small" onClick={() => setEditing(c)}>
                        编辑
                      </button>
                      <button className="btn small danger" onClick={() => setDeleting(c)}>
                        删除
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editing && (
        <CardModal
          card={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void reload()
          }}
        />
      )}
      {deleting && (
        <ConfirmModal
          title="删除银行卡"
          message={`确定删除银行卡「${deleting.label}」（尾号 ${deleting.last4}）吗？已有执行记录不受影响。`}
          confirmText="删除"
          danger
          busy={busy}
          onConfirm={doDelete}
          onClose={() => setDeleting(null)}
        />
      )}
    </>
  )
}

function CardModal({ card, onClose, onSaved }: { card: PaymentMethod | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [f, setF] = useState({
    label: card?.label ?? '',
    holder: card?.holder ?? '',
    number: '',
    exp_month: card ? String(card.exp_month) : '',
    exp_year: card ? String(card.exp_year) : '',
    cvv: '',
    postal_code: '',
    country: '',
    address_line1: '',
    city: '',
  })
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value })

  const submit = async () => {
    const month = Number(f.exp_month)
    let year = Number(f.exp_year)
    if (year > 0 && year < 100) year += 2000
    const errors: string[] = []
    if (!f.label.trim()) errors.push('请填写名称')
    if (!f.holder.trim()) errors.push('请填写持卡人')
    if (!card && !f.number.trim()) errors.push('请填写卡号')
    if (f.number && !/^\d{12,19}$/.test(f.number.replace(/\s/g, ''))) errors.push('卡号应为 12–19 位数字')
    if (!Number.isInteger(month) || month < 1 || month > 12) errors.push('到期月份应为 1–12')
    if (!Number.isInteger(year) || year < 2000) errors.push('请填写有效的到期年份')
    if (!card && !f.cvv.trim()) errors.push('请填写 CVV')
    if (f.cvv && !/^\d{3,4}$/.test(f.cvv)) errors.push('CVV 应为 3–4 位数字')
    if (errors.length) {
      toast.error('请检查填写内容', errors)
      return
    }
    const body: PaymentMethodBody = {
      label: f.label.trim(),
      holder: f.holder.trim(),
      exp_month: month,
      exp_year: year,
    }
    if (f.number) body.number = f.number.replace(/\s/g, '')
    if (f.cvv) body.cvv = f.cvv
    for (const k of ['postal_code', 'country', 'address_line1', 'city'] as const) {
      if (f[k].trim()) body[k] = f[k].trim()
    }
    setBusy(true)
    try {
      if (card) await api.updatePaymentMethod(card.id, body)
      else await api.createPaymentMethod(body)
      toast.success(card ? '银行卡已更新' : '银行卡已添加')
      onSaved()
    } catch (e) {
      toast.fromError(e, '保存失败')
      setBusy(false)
    }
  }

  return (
    <Modal
      title={card ? `编辑银行卡 · 尾号 ${card.last4}` : '添加银行卡'}
      size="mid"
      onClose={() => !busy && onClose()}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button className="btn primary" onClick={submit} disabled={busy}>
            {busy ? '保存中…' : '保存'}
          </button>
        </>
      }
    >
      <form autoComplete="off" onSubmit={(e) => (e.preventDefault(), void submit())}>
        <Field label="名称">
          <input value={f.label} onChange={set('label')} placeholder="例如：招行 Visa" />
        </Field>
        <Field label="持卡人">
          <input value={f.holder} onChange={set('holder')} />
        </Field>
        <Field label="卡号" hint={card ? '留空表示不修改' : '加密保存，列表仅显示后四位'}>
          <input
            type="password"
            autoComplete="off"
            inputMode="numeric"
            value={f.number}
            onChange={set('number')}
            placeholder={card ? `•••• ${card.last4}（留空不修改）` : ''}
          />
        </Field>
        <div className="field">
          <label>有效期（月 / 年）</label>
          <div className="inline">
            <input inputMode="numeric" value={f.exp_month} onChange={set('exp_month')} placeholder="MM" />
            <input inputMode="numeric" value={f.exp_year} onChange={set('exp_year')} placeholder="YYYY" />
          </div>
        </div>
        <Field label="CVV" hint={card ? '留空表示不修改' : undefined}>
          <input
            type="password"
            autoComplete="off"
            inputMode="numeric"
            value={f.cvv}
            onChange={set('cvv')}
            placeholder={card ? '留空不修改' : ''}
          />
        </Field>
        <div className="field-group">
          <div className="group-title">账单地址（可选）{card && <span className="sub">留空表示不修改</span>}</div>
          <Field label="地址">
            <input value={f.address_line1} onChange={set('address_line1')} />
          </Field>
          <div className="field">
            <div className="inline">
              <input value={f.city} onChange={set('city')} placeholder="城市" />
              <input value={f.postal_code} onChange={set('postal_code')} placeholder="邮编" />
              <input value={f.country} onChange={set('country')} placeholder="国家（如 US）" />
            </div>
          </div>
        </div>
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}
