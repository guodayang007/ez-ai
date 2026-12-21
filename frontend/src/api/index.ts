import { http, requestBlob, requestText } from './client'
import type {
  Account,
  AccountBody,
  CatalogItem,
  CheckNode,
  Condition,
  DebugState,
  Evidence,
  ExecResult,
  PickResult,
  Step,
  Target,
  Definition,
  ExecutionDetail,
  ExecutionInputs,
  ExecutionSummary,
  LedgerEntry,
  Overview,
  PaymentMethod,
  PaymentMethodBody,
  Platform,
  PublishResult,
  Settings,
  SimulateOptions,
  StepTypeMeta,
  User,
  ValidateResult,
  WorkflowDetail,
  WorkflowListItem,
  WorkflowSaveBody,
} from './types'

export * from './types'
export { ApiError, errorMessage, getUserId, newIdempotencyKey, storeUserId, USER_IDS } from './client'

const enc = encodeURIComponent

export const api = {
  // 通用
  me: () => http.get<User>('/me'),
  users: () => http.get<User[]>('/users'),
  adjustPoints: (userId: string, delta: number, note: string) =>
    http.post<User>(`/users/${enc(userId)}/points`, { delta, note }),
  ledger: () => http.get<LedgerEntry[]>('/points/ledger'),
  overview: () => http.get<Overview>('/overview'),
  settings: () => http.get<Settings>('/settings'),
  stepTypes: () => http.get<StepTypeMeta[]>('/step-types'),

  // 编排管理
  workflows: () => http.get<WorkflowListItem[]>('/workflows'),
  createWorkflow: (body: { name: string; description?: string; platform?: Platform }) =>
    http.post<WorkflowDetail>('/workflows', body),
  workflow: (id: string) => http.get<WorkflowDetail>(`/workflows/${enc(id)}`),
  saveWorkflow: (id: string, body: WorkflowSaveBody) => http.put<WorkflowDetail>(`/workflows/${enc(id)}`, body),
  validateWorkflow: (id: string, definition: Definition) =>
    http.post<ValidateResult>(`/workflows/${enc(id)}/validate`, { definition }),
  simulateWorkflow: (id: string, inputs: ExecutionInputs, options?: SimulateOptions) =>
    http.post<ExecutionDetail>(`/workflows/${enc(id)}/simulate`, { inputs, ...options }),
  publishWorkflow: (id: string) => http.post<PublishResult>(`/workflows/${enc(id)}/publish`),
  deactivateWorkflow: (id: string) => http.post<unknown>(`/workflows/${enc(id)}/deactivate`),
  activateWorkflow: (id: string) => http.post<unknown>(`/workflows/${enc(id)}/activate`),

  // 市场与执行
  catalog: () => http.get<CatalogItem[]>('/catalog'),
  createExecution: (workflowVersionId: string, inputs: ExecutionInputs, idempotencyKey: string) =>
    http.post<ExecutionDetail>(
      '/executions',
      { workflow_version_id: workflowVersionId, inputs },
      { 'Idempotency-Key': idempotencyKey },
    ),
  executions: (params: { status?: string; q?: string }) => {
    const qs = new URLSearchParams()
    if (params.status) qs.set('status', params.status)
    if (params.q) qs.set('q', params.q)
    const s = qs.toString()
    return http.get<ExecutionSummary[]>(`/executions${s ? `?${s}` : ''}`)
  },
  execution: (id: string) => http.get<ExecutionDetail>(`/executions/${enc(id)}`),
  resumeExecution: (id: string) => http.post<ExecutionDetail>(`/executions/${enc(id)}/resume`),
  cancelExecution: (id: string) => http.post<ExecutionDetail>(`/executions/${enc(id)}/cancel`),
  /** 截图需要 X-User-Id 头，故以 blob 方式获取后生成 object URL */
  screenshot: (id: string, name: string, signal?: AbortSignal) =>
    requestBlob(`/executions/${enc(id)}/screenshots/${enc(name)}`, signal),

  // 执行调试（管理员）
  debugState: (id: string) => http.get<DebugState>(`/executions/${enc(id)}/debug/state`),
  debugReport: (id: string) => requestText(`/executions/${enc(id)}/debug/report`),
  debugEvidence: (id: string) => http.get<Evidence[]>(`/executions/${enc(id)}/debug/evidence`),
  debugFile: (id: string, name: string) => requestText(`/executions/${enc(id)}/debug/files/${enc(name)}`),
  debugDefinition: (id: string) => http.get<Definition>(`/executions/${enc(id)}/debug/definition`),
  debugSnapshot: (id: string) => http.post<Evidence>(`/executions/${enc(id)}/debug/snapshot`),
  debugProbe: (id: string, body: { target?: Target; condition?: Condition }) =>
    http.post<CheckNode>(`/executions/${enc(id)}/debug/probe`, body),
  debugPick: (id: string, body: { ref: string; role?: string; name?: string }) =>
    http.post<PickResult>(`/executions/${enc(id)}/debug/pick`, body),
  debugExec: (id: string, step: Partial<Step>) => http.post<ExecResult>(`/executions/${enc(id)}/debug/exec`, { step }),
  debugContinue: (
    id: string,
    body: { from_step?: string | null; definition?: Definition; breakpoints?: string[] | null },
  ) => http.post<ExecutionDetail>(`/executions/${enc(id)}/debug/continue`, body),
  debugSaveDraft: (id: string, definition?: Definition) =>
    http.post<{ workflow_id: string; steps: number }>(`/executions/${enc(id)}/debug/save-draft`, { definition }),

  // 支付资料
  accounts: () => http.get<Account[]>('/accounts'),
  createAccount: (body: AccountBody) => http.post<Account>('/accounts', body),
  updateAccount: (id: string, body: AccountBody) => http.put<Account>(`/accounts/${enc(id)}`, body),
  deleteAccount: (id: string) => http.del(`/accounts/${enc(id)}`),
  paymentMethods: () => http.get<PaymentMethod[]>('/payment-methods'),
  createPaymentMethod: (body: PaymentMethodBody) => http.post<PaymentMethod>('/payment-methods', body),
  updatePaymentMethod: (id: string, body: PaymentMethodBody) =>
    http.put<PaymentMethod>(`/payment-methods/${enc(id)}`, body),
  deletePaymentMethod: (id: string) => http.del(`/payment-methods/${enc(id)}`),
}
