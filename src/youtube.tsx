import {useState, type FormEvent} from 'react'
import {ArrowDownToLine, Film, Search} from 'lucide-react'
import {api, asTime, message, type Job} from './api'
import {Busy, Dialog, ErrorMessage} from './ui'

type Preview = {id: string; title: string; thumbnail: string | null; notice?: string}
type Options = {duration: number | null; qualities: number[]}

export function YouTubeImport({close, queued}: {close: () => void; queued: (id: string) => void}) {
  const [url, setUrl] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [options, setOptions] = useState<Options | null>(null)
  const [authorized, setAuthorized] = useState(false)
  const [height, setHeight] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [imageFailed, setImageFailed] = useState(false)

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {await action()} catch (failure) {setError(message(failure))} finally {setBusy(false)}
  }

  function findPreview(event: FormEvent) {
    event.preventDefault()
    if (busy || !url.trim()) return
    setImageFailed(false)
    setOptions(null)
    void run(async () => setPreview(await api<Preview>('/youtube/preview', 'POST', {url})))
  }

  function findOptions() {
    void run(async () => {
      const found = await api<Options>('/youtube/options', 'POST', {url, authorized})
      setOptions(found)
      setHeight(found.qualities[0] ?? 0)
    })
  }

  function startImport() {
    if (!preview || !height || !authorized) return
    void run(async () => {
      const job = await api<Job>('/youtube/import', 'POST', {url, authorized, height, title: preview.title})
      queued(job.id)
    })
  }

  return <Dialog title="Importar do YouTube" onClose={close}>
    <div className="dialog-body youtube-dialog">
      <form onSubmit={findPreview}>
        <label className="field">Link do vídeo<input type="text" inputMode="url" autoComplete="off" placeholder="https://www.youtube.com/watch?v=…" value={url} disabled={busy} maxLength={2048} onChange={event => {
          setUrl(event.target.value);setPreview(null);setOptions(null);setAuthorized(false);setError('')
        }}/></label>
        <button className="button secondary" disabled={busy || !url.trim()}><Search size={16}/> Ver prévia</button>
      </form>
      {preview && <>
        <div className="youtube-preview">
          {preview.thumbnail && !imageFailed ? <img src={preview.thumbnail} alt="" referrerPolicy="no-referrer" onError={() => setImageFailed(true)}/> : <span className="youtube-thumbnail-empty"><Film size={20}/></span>}
          <div><strong>{preview.title}</strong>{options?.duration != null && <small className="quiet mono">{asTime(options.duration)}</small>}</div>
        </div>
        {preview.notice && <p className="form-help">{preview.notice}</p>}
        <label className="youtube-permission"><input type="checkbox" checked={authorized} disabled={busy} onChange={event => setAuthorized(event.target.checked)}/><span>Tenho autorização prévia por escrito do YouTube para usar este método de importação e do titular para baixar e editar o vídeo, quando aplicável.</span></label>
        {options && options.qualities.length > 0 && <label className="field">Qualidade<select value={height} disabled={busy} onChange={event => setHeight(Number(event.target.value))}>{options.qualities.map(quality => <option key={quality} value={quality}>{quality}p</option>)}</select></label>}
        {options?.qualities.length === 0 && <p className="form-help">O YouTube não ofereceu uma qualidade compatível para importação direta.</p>}
        <div className="youtube-actions">
          {!options?.qualities.length ? <button type="button" className="button primary" disabled={busy || !authorized} onClick={findOptions}>Consultar qualidades</button>
            : <button type="button" className="button primary" disabled={busy || !authorized || !height} onClick={startImport}><ArrowDownToLine size={16}/> Importar vídeo</button>}
        </div>
      </>}
      {busy && <p className="form-help" role="status"><Busy>Consultando…</Busy></p>}
      <ErrorMessage>{error}</ErrorMessage>
      <p className="form-help">Para vídeos do seu canal, você também pode baixar o arquivo pelo <a className="text-button" href="https://support.google.com/youtube/answer/56100?hl=pt-BR" target="_blank" rel="noreferrer">YouTube Studio</a> e enviá-lo pelo computador.</p>
    </div>
  </Dialog>
}
