import { useEffect, useState } from 'react'
import { api } from '../api'
import { Modal } from '../components/Modal'

/** 截图需带 X-User-Id 头，因此用 fetch 取 blob 后生成 object URL */
export function ScreenshotThumb({ executionId, name, title }: { executionId: string; name: string; title: string }) {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const ctrl = new AbortController()
    let objectUrl: string | null = null
    setFailed(false)
    api
      .screenshot(executionId, name, ctrl.signal)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      })
      .catch((e) => {
        if (!(e instanceof DOMException && e.name === 'AbortError')) setFailed(true)
      })
    return () => {
      ctrl.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [executionId, name])

  if (failed) return <div className="sub">截图加载失败</div>
  if (!url) return <div className="thumb" />
  return (
    <>
      <img className="thumb" src={url} alt={title} onClick={() => setOpen(true)} />
      {open && (
        <Modal title={`截图 · ${title}`} size="wide" onClose={() => setOpen(false)} footer={<button className="btn" onClick={() => setOpen(false)}>关闭</button>}>
          <div className="lightbox">
            <img src={url} alt={title} />
          </div>
        </Modal>
      )}
    </>
  )
}
