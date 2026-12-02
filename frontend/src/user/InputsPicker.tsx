import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { api, type ExecutionInputs, type Platform, type SessionType, type WorkflowInput } from '../api'
import { Loading } from '../components/States'
import { platformLabel } from '../components/tags'
import { useAsync } from '../components/useAsync'

const MAX_BACKUPS = 2

const SESSION_HELP: Record<SessionType, { label: string; placeholder: string; hint: string }> = {
  chatgpt: {
    label: 'ChatGPT Session',
    placeholder: '粘贴 https://chatgpt.com/api/auth/session 返回的整段 JSON，或 session-token / accessToken / 导出的 cookie',
    hint: '支持：/api/auth/session 的 JSON、__Secure-next-auth.session-token 的值、accessToken、Cookie-Editor 导出的 JSON 或 Cookie 头。',
  },
  cookies: {
    label: '登录 Cookie',
    placeholder: '[{"name": "...", "value": "...", "domain": ".example.com"}, ...]',
    hint: '浏览器插件（如 Cookie-Editor）导出的 cookie 数组 JSON，每项需要带 domain。',
  },
}

interface Props {
  inputs: WorkflowInput[]
  platform: Platform
  value: ExecutionInputs
  onChange: (v: ExecutionInputs) => void
  /** 编排声明的 Session 格式（inputs 含 session 时使用） */
  sessionType?: SessionType | null
  /** 是否允许选择备用卡（仅正式执行） */
  allowBackups?: boolean
}

/** 按编排 inputs 选择账号 / 银行卡，数据来自 /accounts、/payment-methods */
export function InputsPicker({ inputs, platform, value, onChange, allowBackups, sessionType }: Props) {
  const needSession = inputs.includes('session')
  const needAccount = inputs.includes('account_id')
  const needCard = inputs.includes('payment_method_id')
  const accounts = useAsync(() => (needAccount ? api.accounts() : Promise.resolve([])), [needAccount])
  const cards = useAsync(
    () => (needCard ? api.paymentMethods().then((l) => l.filter((c) => c.enabled)) : Promise.resolve([])),
    [needCard],
  )

  // 加载完成后给出默认选择：同平台的第一个账号、第一张可用卡
  useEffect(() => {
    const next = { ...value }
    let changed = false
    if (needAccount && !value.account_id && accounts.data && accounts.data.length) {
      next.account_id = (accounts.data.find((a) => a.platform === platform) ?? accounts.data[0]).id
      changed = true
    }
    if (needCard && !value.payment_method_id && cards.data && cards.data.length) {
      next.payment_method_id = cards.data[0].id
      changed = true
    }
    if (changed) onChange(next)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accounts.data, cards.data])

  const sessionField = needSession && (
    <SessionField type={sessionType ?? 'chatgpt'} value={value.session ?? ''} onChange={(session) => onChange({ ...value, session })} />
  )

  if (!needAccount && !needCard) {
    return sessionField || <div className="sub">该编排无需选择账号或银行卡。</div>
  }
  if ((needAccount && accounts.loading) || (needCard && cards.loading)) return <Loading text="读取支付资料…" />

  const loadError = accounts.error || cards.error
  if (loadError) return <div className="errors">读取支付资料失败：{loadError}</div>

  const backups = value.backup_payment_method_ids ?? []
  const toggleBackup = (id: string, on: boolean) => {
    const list = on ? [...backups, id] : backups.filter((x) => x !== id)
    onChange({ ...value, backup_payment_method_ids: list.length ? list : undefined })
  }

  return (
    <>
      {sessionField}
      {needAccount && (
        <div className="field">
          <label>平台账号</label>
          {accounts.data && accounts.data.length ? (
            <select value={value.account_id ?? ''} onChange={(e) => onChange({ ...value, account_id: e.target.value })}>
              {accounts.data.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.label} · {a.email}（{platformLabel(a.platform)}）
                </option>
              ))}
            </select>
          ) : (
            <div className="alert amber" style={{ margin: 0 }}>
              还没有保存平台账号。
              <Link className="inline-link" to="/payment-profile?tab=accounts">
                去支付资料添加 →
              </Link>
            </div>
          )}
        </div>
      )}
      {needCard && (
        <div className="field">
          <label>付款银行卡</label>
          {cards.data && cards.data.length ? (
            <select
              value={value.payment_method_id ?? ''}
              onChange={(e) => {
                const id = e.target.value
                const rest = backups.filter((x) => x !== id)
                onChange({ ...value, payment_method_id: id, backup_payment_method_ids: rest.length ? rest : undefined })
              }}
            >
              {cards.data.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} · •••• {c.last4}（{String(c.exp_month).padStart(2, '0')}/{String(c.exp_year).slice(-2)}）
                </option>
              ))}
            </select>
          ) : (
            <div className="alert amber" style={{ margin: 0 }}>
              还没有可用的银行卡。
              <Link className="inline-link" to="/payment-profile?tab=cards">
                去支付资料添加 →
              </Link>
            </div>
          )}
        </div>
      )}
      {needCard && allowBackups && cards.data && cards.data.length > 1 && (
        <div className="field">
          <label>备用卡（明确拒付时换卡，最多 {MAX_BACKUPS} 张）</label>
          <div className="multi-check">
            {cards.data
              .filter((c) => c.id !== value.payment_method_id)
              .map((c) => {
                const checked = backups.includes(c.id)
                const order = backups.indexOf(c.id)
                return (
                  <label key={c.id} className="checkbox">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={!checked && backups.length >= MAX_BACKUPS}
                      onChange={(e) => toggleBackup(c.id, e.target.checked)}
                    />
                    {c.label} · •••• {c.last4}
                    {checked && <span className="tag gray">第 {order + 1} 备用</span>}
                  </label>
                )
              })}
          </div>
          <small>仅在页面明确拒付且编排配置了换卡分支时按勾选顺序使用；超时或识别失败不会换卡。</small>
        </div>
      )}
    </>
  )
}

function SessionField({ type, value, onChange }: { type: SessionType; value: string; onChange: (v: string) => void }) {
  const help = SESSION_HELP[type]
  return (
    <div className="field">
      <label>{help.label}</label>
      <textarea
        className="mono"
        rows={4}
        spellCheck={false}
        autoComplete="off"
        value={value}
        placeholder={help.placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
      <small>{help.hint} 仅本次执行使用：加密保存，执行结束即清除，不会出现在执行记录与截图中。</small>
    </div>
  )
}

export function inputsReady(inputs: WorkflowInput[], v: ExecutionInputs): boolean {
  return (
    (!inputs.includes('account_id') || !!v.account_id) &&
    (!inputs.includes('payment_method_id') || !!v.payment_method_id) &&
    (!inputs.includes('session') || !!v.session?.trim())
  )
}

/** 仅保留编排声明的输入 */
export function pickInputs(inputs: WorkflowInput[], v: ExecutionInputs, allowBackups: boolean): ExecutionInputs {
  const out: ExecutionInputs = {}
  if (inputs.includes('session') && v.session?.trim()) out.session = v.session.trim()
  if (inputs.includes('account_id') && v.account_id) out.account_id = v.account_id
  if (inputs.includes('payment_method_id') && v.payment_method_id) {
    out.payment_method_id = v.payment_method_id
    if (allowBackups && v.backup_payment_method_ids?.length) {
      out.backup_payment_method_ids = v.backup_payment_method_ids.filter((x) => x !== v.payment_method_id).slice(0, MAX_BACKUPS)
    }
  }
  return out
}
