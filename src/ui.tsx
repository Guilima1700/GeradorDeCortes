import {useEffect, useId, useRef, type ReactNode} from 'react'
import {CircleAlert, Film, LoaderCircle, X} from 'lucide-react'

export function Busy({children}: {children?: ReactNode}) {
  return <><LoaderCircle className="spin" size={16}/>{children}</>
}

export function ErrorMessage({children}: {children?: ReactNode}) {
  return children ? <div className="error-message" role="alert"><CircleAlert size={16}/><span>{children}</span></div> : null
}

export function Progress({value}: {value: number}) {
  return <progress className="progress" value={Math.max(0, Math.min(100, value))} max={100} aria-label="Andamento"/>
}

export function Empty({icon = <Film size={21}/>, title, children}: {icon?: ReactNode; title: string; children?: ReactNode}) {
  return <div className="empty"><div className="empty-icon">{icon}</div><div><strong>{title}</strong>{children && <p>{children}</p>}</div></div>
}

export function Dialog({title, onClose, children, wide = false}: {title: string; onClose: () => void; children: ReactNode; wide?: boolean}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return <dialog ref={ref} aria-labelledby={titleId} className={wide ? 'dialog wide' : 'dialog'} onCancel={event => {event.preventDefault(); onClose()}}>
    <div className="dialog-header"><h2 id={titleId}>{title}</h2><button className="icon-button" aria-label="Fechar" onClick={onClose}><X size={19}/></button></div>
    {children}
  </dialog>
}
