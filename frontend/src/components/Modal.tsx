import { useEffect, type ReactNode } from 'react'

interface ModalProps {
  title: ReactNode
  children?: ReactNode
  onClose: () => void
  footer?: ReactNode
  size?: 'normal' | 'mid' | 'wide'
}

export function Modal({ title, children, onClose, footer, size = 'normal' }: ModalProps) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="modal-bg show" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${size === 'normal' ? '' : size}`} role="dialog" aria-modal="true">
        <h3>{title}</h3>
        {children}
        {footer !== undefined && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  )
}

interface ConfirmProps {
  title: ReactNode
  message: ReactNode
  confirmText?: string
  danger?: boolean
  busy?: boolean
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmModal({ title, message, confirmText = '确认', danger, busy, onConfirm, onClose }: ConfirmProps) {
  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button className={`btn primary ${danger ? 'danger' : ''}`} onClick={onConfirm} disabled={busy}>
            {busy ? '处理中…' : confirmText}
          </button>
        </>
      }
    >
      <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.7 }}>{message}</div>
    </Modal>
  )
}
