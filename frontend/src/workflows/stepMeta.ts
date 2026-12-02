import type { Condition, Step, StepType, StepTypeMeta, Target } from '../api'

/** 本地兜底的步骤类型元数据；若 GET /step-types 可用则以接口返回的 label/description 为准 */
export const LOCAL_STEP_TYPES: StepTypeMeta[] = [
  { type: 'navigate', label: '打开网址', description: '在浏览器中打开指定页面', protected: false },
  { type: 'click', label: '点击元素', description: '点击页面上的按钮或链接', protected: false },
  { type: 'fill', label: '填写输入框', description: '填写固定值或引用安全变量', protected: false },
  { type: 'wait_for', label: '等待条件', description: '等待页面元素或状态出现', protected: false },
  { type: 'assert', label: '检查页面状态', description: '条件不满足时失败、结束或跳转', protected: false },
  { type: 'branch', label: '条件分支', description: '按条件选择后续步骤', protected: false },
  { type: 'screenshot', label: '保存截图', description: '保存当前页面证据，可遮罩敏感元素', protected: false },
  { type: 'human_checkpoint', label: '人工检查点', description: '暂停执行，等待用户处理后继续', protected: false },
  { type: 'payment_submit', label: '提交付款', description: '受保护的付款提交动作', protected: true },
  { type: 'payment_method_remove', label: '解绑支付方式', description: '删除并核验平台保存的付款方式', protected: false },
]

export const VALUE_FROM_OPTIONS: { value: string; label: string }[] = [
  { value: 'account.email', label: '账号邮箱' },
  { value: 'account.password', label: '账号密码' },
  { value: 'payment_method.number', label: '卡号' },
  { value: 'payment_method.exp_month', label: '到期月份' },
  { value: 'payment_method.exp_year', label: '到期年份' },
  { value: 'payment_method.exp', label: '到期日（MM/YY）' },
  { value: 'payment_method.cvv', label: 'CVV 安全码' },
  { value: 'payment_method.holder', label: '持卡人' },
  { value: 'payment_method.postal_code', label: '邮编' },
  { value: 'payment_method.country', label: '国家' },
  { value: 'payment_method.address_line1', label: '账单地址' },
  { value: 'payment_method.city', label: '城市' },
]

export const TARGET_KINDS = [
  { value: 'role', label: '角色 role' },
  { value: 'label', label: '标签 label' },
  { value: 'placeholder', label: '占位符 placeholder' },
  { value: 'text', label: '文本 text' },
  { value: 'css', label: 'CSS 选择器' },
] as const
export type TargetKind = (typeof TARGET_KINDS)[number]['value']

export const CONDITION_KINDS = [
  { value: 'visible', label: '元素可见' },
  { value: 'text', label: '页面包含文字' },
  { value: 'url_contains', label: '网址包含' },
  { value: 'any', label: '任一条件满足（any）' },
] as const
export type ConditionKind = (typeof CONDITION_KINDS)[number]['value']

export function targetKind(t: Target | undefined): TargetKind {
  if (!t) return 'role'
  for (const k of ['role', 'label', 'placeholder', 'text', 'css'] as const) {
    if (t[k] !== undefined) return k
  }
  return 'role'
}

export function describeTarget(t: Target | undefined): string {
  if (!t) return '未设置元素'
  const k = targetKind(t)
  const base = k === 'role' ? `role=${t.role ?? ''}${t.name ? ` "${t.name}"` : ''}` : `${k}: ${t[k] ?? ''}`
  return t.frame ? `${base}（iframe ${t.frame}）` : base
}

export function describeCondition(c: Condition | undefined): string {
  if (!c) return '未设置条件'
  if (c.not) return `非（${describeCondition(c.not)}）`
  if (c.any) return c.any.map(describeCondition).join(' 或 ') || '未设置条件'
  if (c.visible) return `可见 ${describeTarget(c.visible)}`
  if (c.text !== undefined) return `页面包含 “${c.text}”`
  if (c.url_contains !== undefined) return `网址包含 “${c.url_contains}”`
  return '未设置条件'
}

export function describeStep(s: Step): string {
  switch (s.type) {
    case 'navigate':
      return s.url || '未填写网址'
    case 'click':
      return `点击 ${describeTarget(s.target)}`
    case 'fill':
      return s.value_from
        ? `${describeTarget(s.target)} ← 安全变量 ${s.value_from}`
        : `${describeTarget(s.target)} ← “${s.value ?? ''}”`
    case 'wait_for':
      return `等待 ${describeCondition(s.condition)}`
    case 'assert': {
      const a = s.on_false?.action ?? 'fail'
      const act = a === 'finish' ? '正常结束' : a === 'goto' ? `跳转到 ${s.on_false?.step ?? '?'}` : '失败'
      return `${describeCondition(s.condition)}；不满足 → ${act}`
    }
    case 'branch':
      return `${describeCondition(s.condition)} → ${s.then || '下一步'}；否则 → ${s.else || '下一步'}`
    case 'screenshot':
      return s.mask && s.mask.length ? `遮罩 ${s.mask.length} 个元素` : '保存当前页面'
    case 'human_checkpoint':
      return s.message || '等待用户处理'
    case 'payment_submit':
      return '提交前保存状态；结果不明时停止，不自动重试'
    case 'payment_method_remove':
      return `删除 ${describeTarget(s.target)} 并核验`
    default:
      return ''
  }
}

export function defaultStepFields(type: StepType): Partial<Step> {
  switch (type) {
    case 'navigate':
      return { url: 'https://' }
    case 'click':
      return { target: { role: 'button', name: '' } }
    case 'fill':
      return { target: { label: '' }, value: '' }
    case 'wait_for':
      return { condition: { visible: { text: '' } } }
    case 'assert':
      return { condition: { text: '' }, on_false: { action: 'fail' } }
    case 'branch':
      return { condition: { text: '' } }
    case 'screenshot':
      return {}
    case 'human_checkpoint':
      return { message: '请在浏览器中完成验证后继续' }
    case 'payment_submit':
      return { target: { role: 'button', name: '' }, success: { text: '' }, declined: { text: '' } }
    case 'payment_method_remove':
      return { target: { role: 'button', name: '' }, verify_removed: { not: { visible: { text: '' } } } }
  }
}

export function uniqueStepId(type: StepType, steps: Step[]): string {
  const base = type.replace(/_/g, '-')
  const ids = new Set(steps.map((s) => s.id))
  let n = 1
  while (ids.has(`${base}-${n}`)) n++
  return `${base}-${n}`
}

/** 重命名步骤 id 时同步更新其它步骤中的跳转引用 */
export function renameStepRefs(steps: Step[], oldId: string, newId: string): Step[] {
  const fix = (v: string | undefined) => (v === oldId ? newId : v)
  return steps.map((s) => {
    const n: Step = { ...s, id: s.id === oldId ? newId : s.id }
    if (n.next !== undefined) n.next = fix(n.next)
    if (n.then !== undefined) n.then = fix(n.then)
    if (n.else !== undefined) n.else = fix(n.else)
    if (n.on_declined !== undefined) n.on_declined = fix(n.on_declined)
    if (n.on_false?.step !== undefined) n.on_false = { ...n.on_false, step: fix(n.on_false.step) }
    return n
  })
}
