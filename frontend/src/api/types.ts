// 依据 docs/api.md（v1）定义的接口类型

export type Role = 'admin' | 'user'
export type Platform = 'chatgpt' | 'claude' | 'gemini' | 'other'

export interface User {
  id: string
  display_name: string
  role: Role
  points: number
}

export type LedgerReason = 'execution' | 'refund' | 'admin_adjust'

export interface LedgerEntry {
  id: string
  delta: number
  balance_after: number
  reason: LedgerReason
  note: string | null
  execution_id: string | null
  workflow_name: string | null
  created_at: string
}

export type WorkflowStatus = 'draft' | 'published' | 'inactive'

export interface PopularWorkflow {
  id: string
  name: string
  platform: Platform
  status: WorkflowStatus
  latest_version: number | null
  execution_count: number
  last_executed_at: string | null
}

export interface Overview {
  published_count: number
  today: { total: number; succeeded: number; active: number; failed: number; attention: number }
  points_consumed_today: number
  user_count: number
  popular_workflows: PopularWorkflow[]
  recent_executions: ExecutionSummary[]
}

export interface Settings {
  driver: 'camoufox' | 'unavailable'
  driver_detail: string
  headless: boolean
  concurrency: number
  default_step_timeout_ms: number
  policies: { simulate_blocks_payment: boolean; stop_on_unknown: boolean; secret_refs: boolean }
}

export interface StepTypeMeta {
  type: StepType
  label: string
  description: string
  protected: boolean
}

// ---------- 编排定义 ----------

export type StepType =
  | 'navigate'
  | 'click'
  | 'fill'
  | 'wait_for'
  | 'assert'
  | 'branch'
  | 'screenshot'
  | 'human_checkpoint'
  | 'payment_submit'
  | 'payment_method_remove'

export interface Target {
  role?: string
  name?: string
  label?: string
  placeholder?: string
  text?: string
  css?: string
  frame?: string
}

export interface Condition {
  visible?: Target
  text?: string
  url_contains?: string
  not?: Condition
  /** 任一子条件满足即为真（1–6 个） */
  any?: Condition[]
}

export type OnFalseAction = 'fail' | 'finish' | 'goto'

export interface Step {
  id: string
  type: StepType
  name: string
  timeout_ms?: number
  next?: string
  // navigate
  url?: string
  // click / fill / payment_submit / payment_method_remove
  target?: Target
  // fill
  value?: string
  value_from?: string
  // wait_for / assert / branch
  condition?: Condition
  // assert
  on_false?: { action: OnFalseAction; step?: string }
  // assert / human_checkpoint
  message?: string
  // branch
  then?: string
  else?: string
  // screenshot
  mask?: Target[]
  // payment_submit
  success?: Condition
  declined?: Condition
  on_declined?: string
  // payment_method_remove
  confirm_target?: Target
  verify_removed?: Condition
}

export type WorkflowInput = 'account_id' | 'payment_method_id' | 'session'

/** Session 格式：chatgpt = ChatGPT 登录态；cookies = 浏览器导出的通用 cookie 数组 */
export type SessionType = 'chatgpt' | 'cookies'

export interface Definition {
  inputs: WorkflowInput[]
  /** 声明 session 输入时必填 */
  session_type?: SessionType
  steps: Step[]
}

export interface WorkflowListItem {
  id: string
  name: string
  description: string | null
  platform: Platform
  status: WorkflowStatus
  draft_price: number
  latest_version: number | null
  latest_version_id: string | null
  latest_price: number | null
  execution_count: number
  has_unpublished_changes: boolean
  updated_at: string
}

export interface WorkflowVersion {
  id: string
  version: number
  price: number
  created_at: string
}

export interface WorkflowDetail extends WorkflowListItem {
  definition: Definition
  versions: WorkflowVersion[]
}

export interface WorkflowSaveBody {
  name: string
  description: string
  platform: Platform
  definition: Definition
  price: number
}

export interface ValidateResult {
  valid: boolean
  errors: string[]
}

export interface PublishResult {
  id: string
  workflow_id: string
  version: number
  price: number
  status: 'published'
}

// ---------- 市场与执行 ----------

export interface CatalogItem {
  workflow_id: string
  name: string
  description: string | null
  platform: Platform
  version_id: string
  version: number
  price: number
  inputs: WorkflowInput[]
  session_type: SessionType | null
}

export interface ExecutionInputs {
  account_id?: string
  payment_method_id?: string
  backup_payment_method_ids?: string[]
  /** Session 原文，只在触发请求里发送，后端加密保存、执行结束即清除 */
  session?: string
}

/** 执行记录里保存的输入：只有资料 ID，Session 只记录“已提供” */
export type RecordedInputs = Omit<ExecutionInputs, 'session'> & { session?: boolean }

export type ExecutionStatus =
  | 'queued'
  | 'running'
  | 'waiting_for_user'
  | 'succeeded'
  | 'failed'
  | 'payment_unknown'
  | 'cancelled'

export type PaymentStatus = 'none' | 'submitting' | 'paid' | 'declined' | 'unknown'
export type UnbindStatus = 'none' | 'removed' | 'failed'

export interface ExecutionSummary {
  id: string
  code: string
  user_id: string
  user_name: string
  workflow_id: string
  workflow_name: string
  version: number | null
  mode: 'live' | 'simulate'
  /** 调试模式：失败时暂停并保持浏览器打开 */
  debug: boolean
  status: ExecutionStatus
  payment_status: PaymentStatus
  unbind_status: UnbindStatus
  current_step: string | null
  points_charged: number
  refunded: boolean
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export type StepStatus =
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'skipped'
  | 'waiting'
  | 'submitting'
  | 'declined'
  | 'unknown'
  | 'blocked'

export interface ExecutionStep {
  seq: number
  step_id: string
  type: StepType
  name: string
  status: StepStatus
  message: string | null
  screenshot: string | null
  started_at: string | null
  finished_at: string | null
}

export interface ExecutionDetail extends ExecutionSummary {
  inputs: RecordedInputs
  message: string | null
  steps: ExecutionStep[]
}

// ---------- 支付资料 ----------

export interface Account {
  id: string
  platform: Platform
  label: string
  email: string
  has_password: boolean
  created_at: string
}

export interface AccountBody {
  platform: Platform
  label: string
  email: string
  password?: string
}

export interface PaymentMethod {
  id: string
  label: string
  holder: string
  last4: string
  exp_month: number
  exp_year: number
  enabled: boolean
  created_at: string
}

export interface PaymentMethodBody {
  label: string
  holder: string
  number?: string
  exp_month: number
  exp_year: number
  cvv?: string
  postal_code?: string
  country?: string
  address_line1?: string
  city?: string
}

// ---------- 执行调试 ----------
export interface DebugState {
  /** 浏览器是否仍保持打开（暂停中），可以做现场操作 */
  live: boolean
  debug: boolean
  paused_step: string | null
  breakpoints: string[]
  steps: string[]
  report_path: string
}

export interface SimulateOptions {
  debug: boolean
  breakpoints: string[]
  /** 观察模式：每步执行前高亮元素并停留的毫秒数，0 为关闭 */
  observe_ms: number
  /** 流程走完后保持浏览器打开 */
  hold_at_end: boolean
}

export interface ProbeInfo {
  count?: number
  visible?: number
  /** target 带 frame 时：匹配到的 iframe 数量 */
  frames_matched?: number
  samples?: { visible: boolean; tag?: string; role?: string; text?: string; disabled?: boolean }[]
  error?: string
}

/** 条件逐项计算结果 */
export interface CheckNode {
  condition: string
  result: boolean
  children?: CheckNode[]
  probe?: ProbeInfo
  url?: string
  error?: string
}

export interface FrameInfo {
  index: number
  url: string
  name?: string | null
  title?: string
  id?: string
  visible: boolean | null
  parent: number | null
}

export interface DebugEvent {
  t: number
  kind: string
  text: string
}

/** 一条执行证据（每步一条；seq 为 null 的是手动抓取 / 单步试运行后的现场） */
export interface Evidence {
  file: string
  seq: number | null
  step_id?: string
  type?: string
  name?: string
  status: string
  error?: string | null
  started_at: string
  duration_ms?: number
  screenshot?: string | null
  full: boolean
  url?: string
  title?: string
  events?: DebugEvent[]
  frames?: FrameInfo[]
  checks?: Record<string, CheckNode>
  aria_file?: string
  aria_error?: string
  capture_error?: string
}

export interface PickResult {
  element: Record<string, string>
  frame: string | null
  candidates: { target: Target; probe: ProbeInfo }[]
  error?: string
}

export interface ExecResult {
  ok: boolean
  status?: string
  message?: string | null
  screenshot?: string | null
  evidence?: Evidence
}
