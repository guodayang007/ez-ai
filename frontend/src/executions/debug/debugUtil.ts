import type { Evidence, ExecutionDetail, FrameInfo, Target } from '../../api'


export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

/** 给 AI 的提示：读调试报告并给出修改建议。 */
export function aiPrompt(ex: ExecutionDetail, reportPath: string | undefined, live: boolean): string {
  return [
    `编排“${ex.workflow_name}”的模拟运行 ${ex.code}（执行 ID ${ex.id}）${ex.error ? `失败：${ex.error}` : `状态 ${ex.status}`}。`,
    `请读调试报告 ${reportPath ?? `backend/data/artifacts/${ex.id}/debug/report.md`}，结合条件逐项结果、iframe 清单和 ARIA 页面结构找出原因，给出要修改的步骤和新的定位。`,
    live
      ? `执行目前暂停中、浏览器保持打开，可以用 ./debug.sh probe / exec ${ex.id} 在当前页面上验证。`
      : '执行已结束，浏览器已关闭。',
  ].join('\n')
}

/** iframe 的 CSS 选择器：优先 title，其次 name、id、src */
export function frameSelector(f: FrameInfo): string {
  if (f.title) return `iframe[title="${f.title}"]`
  if (f.name) return `iframe[name="${f.name}"]`
  if (f.id) return `iframe#${f.id}`
  const src = f.url.replace(/^https?:\/\//, '')
  return src ? `iframe[src*="${src}"]` : 'iframe'
}

export function targetFilled(t: Target): boolean {
  const v = t.role ?? t.label ?? t.placeholder ?? t.text ?? t.css
  return !!v && !!v.trim()
}

/** 默认展示的证据：最近一次完整现场（失败、暂停、手动抓取），没有则最后一条 */
export function defaultEvidence(list: Evidence[]): Evidence | undefined {
  const full = list.filter((e) => e.full)
  const pool = full.length ? full : list
  return [...pool].sort((a, b) => a.started_at.localeCompare(b.started_at)).at(-1)
}

export function evidenceLabel(e: Evidence): string {
  if (e.seq === null) return '当前页面快照'
  return `${e.seq}. ${e.name || e.step_id}`
}
