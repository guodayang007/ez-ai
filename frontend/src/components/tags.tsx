import type { ExecutionStatus, PaymentStatus, Platform, StepStatus, UnbindStatus, WorkflowStatus } from '../api'

type Color = 'green' | 'amber' | 'red' | 'gray' | 'blue' | 'sky'

export const EXECUTION_STATUS: Record<ExecutionStatus, [string, Color]> = {
  succeeded: ['成功', 'green'],
  running: ['执行中', 'blue'],
  queued: ['排队中', 'sky'],
  waiting_for_user: ['等待用户', 'amber'],
  payment_unknown: ['付款结果不明', 'red'],
  failed: ['失败', 'gray'],
  cancelled: ['已取消', 'gray'],
}

export const WORKFLOW_STATUS: Record<WorkflowStatus, [string, Color]> = {
  draft: ['草稿', 'gray'],
  published: ['已发布', 'green'],
  inactive: ['已停用', 'amber'],
}

export const STEP_STATUS: Record<StepStatus, [string, Color]> = {
  running: ['执行中', 'blue'],
  succeeded: ['成功', 'green'],
  failed: ['失败', 'gray'],
  skipped: ['已跳过', 'gray'],
  waiting: ['等待用户', 'amber'],
  submitting: ['提交中', 'blue'],
  declined: ['已拒付', 'red'],
  unknown: ['结果不明', 'red'],
  blocked: ['模拟已拦截', 'amber'],
}

export const PAYMENT_STATUS: Record<PaymentStatus, [string, Color]> = {
  none: ['未付款', 'gray'],
  submitting: ['提交中', 'blue'],
  paid: ['已付款', 'green'],
  declined: ['已拒付', 'amber'],
  unknown: ['结果不明', 'red'],
}

export const UNBIND_STATUS: Record<UnbindStatus, [string, Color]> = {
  none: ['未解绑', 'gray'],
  removed: ['已解绑', 'green'],
  failed: ['解绑失败', 'red'],
}

export const ACTIVE_STATUSES: ExecutionStatus[] = ['queued', 'running', 'waiting_for_user']

function MappedTag<K extends string>({ map, value }: { map: Record<K, [string, Color]>; value: K }) {
  const entry = map[value]
  if (!entry) return <span className="tag gray">{value}</span>
  return <span className={`tag ${entry[1]}`}>{entry[0]}</span>
}

export const ExecutionStatusTag = ({ status }: { status: ExecutionStatus }) => (
  <MappedTag map={EXECUTION_STATUS} value={status} />
)
export const WorkflowStatusTag = ({ status }: { status: WorkflowStatus }) => (
  <MappedTag map={WORKFLOW_STATUS} value={status} />
)
export const StepStatusTag = ({ status }: { status: StepStatus }) => <MappedTag map={STEP_STATUS} value={status} />
export const PaymentStatusTag = ({ status }: { status: PaymentStatus }) => (
  <MappedTag map={PAYMENT_STATUS} value={status} />
)
export const UnbindStatusTag = ({ status }: { status: UnbindStatus }) => (
  <MappedTag map={UNBIND_STATUS} value={status} />
)

export const SimulateTag = () => <span className="tag amber">模拟</span>

export const PLATFORMS: { value: Platform; label: string }[] = [
  { value: 'chatgpt', label: 'ChatGPT' },
  { value: 'claude', label: 'Claude' },
  { value: 'gemini', label: 'Gemini' },
  { value: 'other', label: '其他' },
]

export function platformLabel(p: Platform | string | null | undefined): string {
  return PLATFORMS.find((x) => x.value === p)?.label ?? '其他'
}

const PLATFORM_ICON: Record<string, [string, string]> = {
  chatgpt: ['openai', '◎'],
  claude: ['claude', '✳'],
  gemini: ['google', 'G'],
}

export function PlatformIcon({ platform }: { platform: Platform | string }) {
  const [cls, ch] = PLATFORM_ICON[platform] ?? ['', '◇']
  return <span className={`plat ${cls}`}>{ch}</span>
}
