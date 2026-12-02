// 时间显示：本地时区；今天显示 HH:mm，其它显示 MM-DD HH:mm

const pad = (n: number) => String(n).padStart(2, '0')

export function parseTime(iso: string | null | undefined): Date | null {
  if (!iso) return null
  // 后端约定 UTC ISO 字符串；若缺少时区标记，按 UTC 处理
  const s = /[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : `${iso}Z`
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? null : d
}

export function formatTime(iso: string | null | undefined): string {
  const d = parseTime(iso)
  if (!d) return '—'
  const now = new Date()
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  const sameDay =
    d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()
  return sameDay ? hm : `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hm}`
}

/** 完整时间（详情页用），YYYY-MM-DD HH:mm:ss */
export function formatFullTime(iso: string | null | undefined): string {
  const d = parseTime(iso)
  if (!d) return '—'
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

export function formatDuration(start: string | null | undefined, end: string | null | undefined): string {
  const a = parseTime(start)
  const b = parseTime(end)
  if (!a || !b) return '—'
  const sec = Math.max(0, Math.round((b.getTime() - a.getTime()) / 1000))
  if (sec < 60) return `${sec} 秒`
  return `${Math.floor(sec / 60)} 分 ${sec % 60} 秒`
}

export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—'
  return n.toLocaleString('zh-CN')
}
