import {useEffect, useRef, useState} from 'react'
import {Archive, ArrowDownToLine, ArrowLeft, Clapperboard, Clock3, Film, Pencil, Scissors, Sparkles, Video} from 'lucide-react'
import {activeJob, api, asTime, editPayload, jobFile, mediaUrl, message, projectRoute, sizeLabel, type Clip, type Job, type Mode, type ProjectDetail, type Word} from './api'
import {ManualForm, SmartForm} from './configuration'
import Inspector, {type InspectorTab} from './inspector'
import {JobOutcome, type JobAction} from './jobs'
import {Player, Timeline} from './player'
import {Busy, Dialog, Empty, ErrorMessage} from './ui'

const modes = [{id:'smart', title:'Cortes com IA', icon:Sparkles}, {id:'manual',title:'Cortes personalizados',icon:Scissors}, {id:'edit',title:'Editor',icon:Pencil}] as const

function ClipList({clips, selected, choose}: {clips: Clip[]; selected?: string; choose: (clip: Clip) => void}) {
  return <section className="clip-section">
    <div className="section-title"><h2>Cortes do projeto</h2><span className="quiet mono">{clips.length} {clips.length === 1 ? 'CORTE' : 'CORTES'}</span></div>
    {clips.length === 0 ? <Empty icon={<Scissors size={19}/>} title="Nenhum corte criado">Os trechos criados aparecerão aqui para revisão e exportação.</Empty> : <div className="clip-list">{clips.map((clip, index) => <button key={clip.id} className={`clip-row ${selected === clip.id ? 'selected' : ''}`} onClick={() => choose(clip)}>
      <span className="clip-index mono">{String(index+1).padStart(2,'0')}</span><span className="clip-row-title"><strong className="truncate">{clip.title}</strong><small className="mono">{asTime(clip.start, true)} — {asTime(clip.end, true)}</small></span>
      {clip.score !== null && <span className="score" title="Relevância editorial"><Sparkles size={12}/> {clip.score}</span>}<span className="clip-duration mono">{asTime(clip.end-clip.start)}</span><Pencil size={14}/>
    </button>)}</div>}
  </section>
}

function ExportDialog({clips, current, close, submit}: {clips: Clip[]; current?: string; close: () => void; submit: (options: Record<string, unknown>, selected: string[]) => Promise<void>}) {
  const [selected, setSelected] = useState(() => new Set(clips.map(clip => clip.id)))
  const [resolution, setResolution] = useState('1080')
  const [quality, setQuality] = useState('high')
  const [captions, setCaptions] = useState(true)
  const [zip, setZip] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Dialog title="Exportar cortes" onClose={close}>
    <form className="dialog-body" onSubmit={async event => {
      event.preventDefault();setBusy(true);setError('')
      try {await submit({resolution,quality,captions:captions ? 'clip' : 'off',zip}, [...selected])}
      catch (failure) {setError(message(failure));setBusy(false)}
    }}>
      <div className="inline-title"><strong>Arquivos MP4 · {selected.size} selecionados</strong><div className="inline-actions">
        {current && <button type="button" className="text-button" onClick={() => setSelected(new Set([current]))}>Só o atual</button>}
        <button type="button" className="text-button" onClick={() => setSelected(new Set(selected.size === clips.length ? [] : clips.map(clip => clip.id)))}>{selected.size === clips.length ? 'Desmarcar todos' : 'Marcar todos'}</button>
      </div></div>
      <div className="export-select">{clips.map(clip => <label key={clip.id}><input type="checkbox" checked={selected.has(clip.id)} onChange={event => {const next = new Set(selected);if (event.target.checked) next.add(clip.id);else next.delete(clip.id);setSelected(next)}}/><span className="truncate">{clip.title}</span><span className="mono">{asTime(clip.end - clip.start)}</span></label>)}</div>
      <div className="field-row"><label className="field">Resolução<select value={resolution} onChange={event => setResolution(event.target.value)}><option value="original">Original</option><option value="480">Até 480p</option><option value="720">Até 720p</option><option value="1080">Até 1080p</option><option value="2160">Até 2160p</option></select></label><label className="field">Qualidade<select value={quality} onChange={event => setQuality(event.target.value)}><option value="high">Alta</option><option value="balanced">Equilibrada</option><option value="small">Arquivo menor</option></select></label></div>
      <label className="switch-line"><span><strong>Incluir legendas</strong><small>Onde estiverem ativadas no editor</small></span><input type="checkbox" checked={captions} onChange={event => setCaptions(event.target.checked)}/></label>
      <label className="switch-line"><span><strong>Também gerar ZIP</strong><small>Agrupa os MP4 para download</small></span><input type="checkbox" checked={zip} onChange={event => setZip(event.target.checked)}/></label>
      <ErrorMessage>{error}</ErrorMessage><button className="button primary full" disabled={!selected.size || busy}>{busy ? <Busy>Iniciando</Busy> : <><ArrowDownToLine size={17}/> Exportar {selected.size} {selected.size === 1 ? 'corte' : 'cortes'}</>}</button>
    </form>
  </Dialog>
}

export default function Workspace({project, mode, setMode, refresh, action, back, afterExport, visible}: {
  project: ProjectDetail; mode: Mode; setMode: (mode: Mode) => void; refresh: () => Promise<void>;
  action: JobAction; back: () => void; afterExport: () => void; visible: boolean;
}) {
  const route = projectRoute(project.id)
  const video = useRef<HTMLVideoElement>(null)
  const [currentTime, setCurrentTime] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, Clip>>({})
  const [tab, setTab] = useState<InspectorTab>('cut')
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [discarding, setDiscarding] = useState(false)
  const [previewId, setPreviewId] = useState<string | null>(null)
  const [wordResult, setWordResult] = useState<{key: string; words: Word[]; error: string}>({key:'',words:[],error:''})
  const [wordRetry, setWordRetry] = useState(0)
  const saved = project.clips.find(clip => clip.id === selected) ?? project.clips[0]
  const clip = saved ? drafts[saved.id] ?? saved : null
  const editing = mode === 'edit' ? clip : null
  const pending = Object.keys(drafts).length > 0
  const capturedSmart = project.jobs.find(job => job.kind === 'smart')
  const sourceJob = project.jobs.find(job => job.kind === 'source')
  const captionJob = project.jobs.find(job => job.kind === 'transcribe' || job.kind === 'smart')
  const trackJob = project.jobs.find(job => job.kind === 'tracking')
  const previewJob = project.jobs.find(job => job.id === previewId)
  const wordStart = editing ? Math.max(0, Math.floor(editing.start/30)*30-30) : 0
  const wordEnd = editing ? Math.ceil(editing.end/30)*30+30 : 0
  const wordKey = `${wordStart}/${wordEnd}/${wordRetry}`
  const loadWords = !!editing && project.transcribed && (editing.captions || tab === 'captions')
  const words = loadWords && wordResult.key === wordKey ? wordResult.words : []

  useEffect(() => {
    if (!loadWords) return
    let live = true
    void api<{ready:boolean;words:Word[]}>(`${route}/words?start=${wordStart}&end=${wordEnd}`).then(data => {
      if (live) setWordResult({key:wordKey, words:data.words, error:''})
    }).catch(failure => {if (live) setWordResult({key:wordKey,words:[],error:message(failure)})})
    return () => {live = false}
  }, [route,loadWords,wordStart,wordEnd,wordKey])

  useEffect(() => {
    if (visible) return
    video.current?.pause()
  }, [visible])

  useEffect(() => {
    if (!pending) return
    const warning = (event: BeforeUnloadEvent) => {event.preventDefault();event.returnValue = ''}
    window.addEventListener('beforeunload', warning)
    return () => window.removeEventListener('beforeunload', warning)
  }, [pending])

  function cursor() {return Math.min(project.media.duration, video.current?.currentTime ?? currentTime)}
  function seek(value: number) {
    const clamped = Math.max(0,Math.min(project.media.duration,value))
    if (video.current) {
      if (editing && (clamped < editing.start || clamped >= editing.end)) video.current.pause()
      video.current.currentTime = clamped
    }
    setCurrentTime(clamped)
  }
  function chooseClip(option: Clip) {
    video.current?.pause()
    setSelected(option.id)
    setMode('edit')
    setTab('cut')
    setError('')
    seek(drafts[option.id]?.start ?? option.start)
  }
  function change(patch: Partial<Clip>) {
    if (!clip) return
    setDrafts(previous => ({...previous,[clip.id]:{...(previous[clip.id] ?? clip),...patch}}))
  }
  function trim(part: 'start' | 'end', time: number) {
    if (!clip) return
    const clamped = part === 'start' ? Math.max(0,Math.min(clip.end-0.1,time)) : Math.min(project.media.duration,Math.max(clip.start+0.1,time))
    change({[part]:clamped})
    if (part === 'start' && cursor() < clamped) seek(clamped)
    if (part === 'end' && cursor() > clamped) seek(Math.max(clip.start, clamped - 0.001))
  }
  function clearDraft(id: string) {
    setDrafts(previous => {const next = {...previous};delete next[id];return next})
  }
  async function persist(id: string, reload = true) {
    const unsaved = drafts[id]
    if (!unsaved) return
    const updated = await api<Clip>(`${route}/clips/${id}`, 'PUT', editPayload(unsaved))
    setDrafts(previous => {
      const next = {...previous}
      if (previous[id] === unsaved) delete next[id]
      else if (previous[id]) next[id] = {...previous[id],revision:updated.revision}
      return next
    })
    if (reload) await refresh()
  }
  async function task(operation: () => Promise<void>) {
    setError('');setWorking(true)
    try {await operation()}
    catch (failure) {setError(message(failure))}
    finally {setWorking(false)}
  }
  function generate(kind: 'manual' | 'smart', data: () => unknown) {
    void task(async () => {
      if (kind === 'manual') {
        const added = await api<Clip[]>(`${route}/manual`, 'POST', data())
        await refresh()
        if (added[0]) chooseClip(added[0])
      } else {
        await api<Job>(`${route}/smart`, 'POST', data())
        await refresh()
      }
    })
  }
  function prepare(kind: 'transcribe' | 'tracking') {
    void task(async () => {await api(`${route}/prepare/${kind}`,'POST');await refresh()})
  }
  function renderPreview() {
    if (!clip) return
    video.current?.pause()
    void task(async () => {
      await persist(clip.id)
      const job = await api<Job>(`${route}/clips/${clip.id}/preview`,'POST')
      setPreviewId(job.id)
      await refresh()
    })
  }
  const poster = project.poster ? mediaUrl(project.id,'poster') : undefined
  const currentClipJobs = [captionJob && captionJob.kind === 'transcribe' ? captionJob : null, trackJob].filter((job): job is Job => !!job && job.status !== 'done')

  return <main className="workspace" hidden={!visible}>
    <header className="workspace-heading">
      <button className="icon-button back-button" onClick={back} title="Voltar aos projetos" aria-label="Voltar aos projetos"><ArrowLeft size={20}/></button>
      <div className="workspace-title"><div className="eyebrow"><span/> ÁREA DE EDIÇÃO</div><h1 className="truncate" title={project.name}>{project.name.replace(/\.[^.]+$/, '')}<span className="accent">.</span></h1></div>
      <button className="button primary" disabled={!project.clips.length || working} onClick={() => setExporting(true)}><ArrowDownToLine size={17}/> <span>Exportar</span></button>
    </header>
    <div className="workspace-tabs" aria-label="Etapas de edição">{modes.map(({id,title,icon:Icon}) => <button key={id} className={mode === id ? 'selected' : ''} aria-pressed={mode === id} onClick={() => {setMode(id);setError('');video.current?.pause();if(id==='edit' && clip) seek(clip.start)}}><Icon size={16}/>{title}</button>)}</div>
    <div className="workspace-grid">
      <div className="workspace-media">
        <div className="monitor-card">
          <div className="monitor-heading"><span><Video size={15}/>{editing ? 'Prévia do corte' : 'Vídeo original'}</span><span className="mono quiet">{editing?.ratio !== undefined && editing.ratio !== 'original' ? editing.ratio : project.media.aspect}</span></div>
          <Player project={project} clip={editing} words={words} refVideo={video} onTime={setCurrentTime} onError={setError}/>
          <Timeline duration={project.media.duration} clip={editing} cursor={currentTime} seek={seek} change={trim} poster={poster}/>
        </div>
        <div className="media-info"><span><Clock3 size={14}/> {asTime(project.media.duration)}</span><span><Film size={14}/> {project.media.width} × {project.media.height}</span><span><Archive size={14}/> {sizeLabel(project.media.size)}</span>{project.media.fps > 0 && <span>{Number(project.media.fps.toFixed(2))} fps</span>}</div>
        {!project.playable && sourceJob && <div className="source-job"><JobOutcome job={sourceJob} action={action}/></div>}
        <ClipList clips={project.clips} selected={editing?.id} choose={chooseClip}/>
      </div>
      <aside className="inspector">
        {mode === 'smart' && <><SmartForm run={data => generate('smart',data)} busy={working || (capturedSmart ? activeJob(capturedSmart) : false)} audio={project.media.audio_stream !== null}/>
          {capturedSmart && <JobOutcome job={capturedSmart} action={action}/>}</>}
        {mode === 'manual' && <ManualForm run={data => generate('manual',data)} busy={working} current={cursor} duration={project.media.duration}/>}
        {mode === 'edit' && (clip ? <><Inspector clip={clip} tab={tab} setTab={setTab} change={change} trim={trim} seek={seek} cursor={cursor}
          save={() => void task(() => persist(clip.id))} preview={renderPreview} remove={() => setDiscarding(true)} dirty={!!drafts[clip.id]} working={working}
          words={words} transcribed={project.transcribed} loadingWords={loadWords && wordResult.key !== wordKey} audio={project.media.audio_stream !== null}
          transcribe={() => prepare('transcribe')} preparing={working || (!!captionJob && activeJob(captionJob))}
          people={project.people} projectId={project.id} prepareTracking={() => prepare('tracking')} tracking={working || (!!trackJob && activeJob(trackJob))} wordsError={wordResult.key === wordKey ? wordResult.error : ''}/>
          {wordResult.key === wordKey && wordResult.error && tab === 'captions' && <button className="text-button" onClick={() => setWordRetry(wordRetry+1)}>Carregar palavras novamente</button>}
          {currentClipJobs.map(job => <JobOutcome key={job.id} job={job} action={action}/>)}</>
          : <Empty icon={<Clapperboard size={20}/>} title="Selecione um corte">Crie cortes personalizados ou peça sugestões à IA.</Empty>)}
        <ErrorMessage>{error}</ErrorMessage>
        {error && clip && drafts[clip.id] && saved && drafts[clip.id].revision !== saved.revision && <button className="text-button" onClick={() => {clearDraft(clip.id);setError('')}}>Carregar versão salva</button>}
      </aside>
    </div>
    {exporting && <ExportDialog clips={project.clips} current={clip?.id} close={() => setExporting(false)} submit={async (options, ids) => {
      await Promise.all(ids.map(id => persist(id,false)))
      await api(`${route}/export`,'POST',{...options,clips:ids})
      setExporting(false)
      afterExport()
      await refresh()
    }}/>}
    {discarding && clip && <Dialog title="Descartar este corte?" onClose={() => setDiscarding(false)}><div className="dialog-body"><p>O corte sairá da lista de edição. Arquivos já exportados continuarão disponíveis.</p><div className="dialog-buttons"><button className="button secondary" onClick={() => setDiscarding(false)}>Voltar</button><button className="button danger-button" disabled={working} onClick={() => void task(async () => {await api(`${route}/clips/${clip.id}`,'DELETE');clearDraft(clip.id);setDiscarding(false);setSelected(null);await refresh()})}>Descartar corte</button></div><ErrorMessage>{error}</ErrorMessage></div></Dialog>}
    {previewId && <Dialog title="Prévia renderizada" wide onClose={() => setPreviewId(null)}><div className="dialog-body">
      {previewJob ? previewJob.status === 'done' && previewJob.result.files?.[0] ? <><video controls playsInline autoPlay src={jobFile(previewJob.id,previewJob.result.files[0].name)} className="rendered-preview"/>{previewJob.result.warning && <p className="form-help">{previewJob.result.warning}</p>}</> : <JobOutcome job={previewJob} action={action}/> : <Busy>Consultando a fila</Busy>}
    </div></Dialog>}
  </main>
}
