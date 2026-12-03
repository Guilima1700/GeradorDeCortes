import {useCallback, useEffect, useRef, useState, type ChangeEvent} from 'react'
import {createRoot} from 'react-dom/client'
import {Archive, ChevronRight, Clapperboard, Clock3, FolderOpen, HardDrive, Scissors, SquarePen} from 'lucide-react'
import '@fontsource-variable/geist'
import '@fontsource-variable/geist-mono'
import './studio.css'
import {activeJob, api, jobFile, message, projectRoute, uploadFile, type Job, type Mode, type Output, type Project, type ProjectDetail, type SystemStatus} from './api'
import Dashboard, {type UploadState} from './dashboard'
import {History, OutputList, type JobAction} from './jobs'
import {Busy, Dialog, Empty, ErrorMessage} from './ui'
import Workspace from './workspace'
import {YouTubeImport} from './youtube'

const pages = [{id:'projects',title:'Projetos',icon:FolderOpen},{id:'editor',title:'Editor',icon:SquarePen},{id:'exports',title:'Exportações',icon:Archive},{id:'history',title:'Histórico',icon:Clock3}] as const
type Page = typeof pages[number]['id']

function Studio() {
  const [page, setPage] = useState<Page>('projects')
  const [mode, setMode] = useState<Mode>('smart')
  const [projects, setProjects] = useState<Project[]>([])
  const [project, setProject] = useState<ProjectDetail | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [connectionError, setConnectionError] = useState('')
  const [error, setError] = useState('')
  const [upload, setUpload] = useState<UploadState | null>(null)
  const [youtubeOpen, setYoutubeOpen] = useState(false)
  const [importJobId, setImportJobId] = useState<string | null>(null)
  const [output, setOutput] = useState<{job: Job; file: Output} | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const modeOnUpload = useRef<Mode>('smart')
  const controller = useRef<AbortController | null>(null)
  const projectId = useRef<string | null>(null)
  const detailOrder = useRef(0)
  const globalOrder = useRef(0)

  const loadGlobal = useCallback(async () => {
    const order = ++globalOrder.current
    try {
      const [records, history, system] = await Promise.all([api<Project[]>('/projects'),api<Job[]>('/jobs'),api<SystemStatus>('/status')])
      if (order !== globalOrder.current) return
      setProjects(records);setJobs(history);setStatus(system);setConnectionError('')
    } catch (failure) {
      if (order === globalOrder.current) setConnectionError(`Não foi possível conectar ao estúdio local. ${message(failure)}`)
    }
  }, [])

  const loadDetail = useCallback(async (id: string) => {
    const order = ++detailOrder.current
    const record = await api<ProjectDetail>(projectRoute(id))
    if (projectId.current === id && order === detailOrder.current) setProject(record)
  }, [])

  const refresh = useCallback(async () => {
    const id = projectId.current
    await Promise.all([loadGlobal(), id ? loadDetail(id) : Promise.resolve()])
  }, [loadGlobal,loadDetail])

  const activeCount = jobs.filter(activeJob).length
  const hasWork = activeCount > 0
  useEffect(() => {
    function poll() {void refresh().catch(() => {})}
    poll()
    const interval = window.setInterval(poll, hasWork ? 1150 : 3500)
    const onVisibility = () => {if (!document.hidden) poll()}
    document.addEventListener('visibilitychange',onVisibility)
    return () => {window.clearInterval(interval);document.removeEventListener('visibilitychange',onVisibility)}
  }, [refresh,hasWork])

  const open = useCallback((id: string, start: Mode = 'smart') => {
    if (projectId.current !== id) setProject(null)
    projectId.current = id
    setSelectedId(id)
    setPage('editor')
    setMode(start)
    setError('')
    void loadDetail(id).catch(failure => {if (projectId.current === id) setError(message(failure))})
  }, [loadDetail])

  const importedProject = page === 'history' && importJobId ? jobs.find(job => job.id === importJobId && job.status === 'done')?.project_id : undefined
  useEffect(() => {
    if (importedProject) {setImportJobId(null);open(importedProject)}
  }, [importedProject, open])

  function choose(start: Mode = 'smart') {
    if (controller.current) {setPage('projects');return}
    modeOnUpload.current = start
    picker.current?.click()
  }

  async function importVideo(file: File, start: Mode = 'smart') {
    if (controller.current) return
    const next = new AbortController()
    controller.current = next
    setError('')
    setPage('projects')
    setUpload({name:file.name,progress:0})
    try {
      const added = await uploadFile(file, progress => setUpload({name:file.name,progress}), next.signal)
      open(added.id,start)
      await loadGlobal()
    } catch (failure) {
      if (!next.signal.aborted) setError(message(failure))
    } finally {
      controller.current = null
      setUpload(null)
    }
  }

  function handlePicked(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.item(0)
    event.currentTarget.value = ''
    if (file) void importVideo(file,modeOnUpload.current)
  }

  function navigate(destination: Page) {
    setError('')
    if (destination === 'editor' && !selectedId && projects[0]) {open(projects[0].id);return}
    setPage(destination)
  }

  const changeJob: JobAction = (job, action) => {
    setError('')
    void api(`/jobs/${job.id}/${action}`,'POST').then(refresh).catch(failure => setError(message(failure)))
  }
  const pageTitle = pages.find(item => item.id === page)?.title
  const systemReady = !!status?.worker && !!status?.ffmpeg && !connectionError
  const systemLabel = connectionError ? 'Conexão indisponível' : !status ? 'Conectando' : !status.ffmpeg ? 'FFmpeg indisponível' : !status.worker ? 'Worker offline' : 'Motor local ativo'

  return <div className="app-shell">
    <input ref={picker} type="file" accept=".mp4,.mov,.avi,.mkv,.webm,.m4v,.mpeg,.mpg" hidden onChange={handlePicked}/>
    <aside className="sidebar">
      <button className="brand" onClick={() => navigate('projects')} aria-label="Recorte Studio, início"><span className="brand-icon"><Scissors size={23} strokeWidth={2.5}/></span><span className="brand-word">recorte<span className="accent">.</span><small>STUDIO</small></span></button>
      <div className="nav-label">ESPAÇO DE TRABALHO</div>
      <nav className="nav" aria-label="Navegação principal">{pages.map(({id,title,icon:Icon}) => <button key={id} onClick={() => navigate(id)} className={id === page ? 'selected' : ''} aria-label={title} title={title} aria-current={id === page ? 'page' : undefined}><Icon size={18} strokeWidth={1.8}/><span>{title}</span>{id === 'history' && activeCount > 0 && <small>{activeCount}</small>}</button>)}</nav>
      <div className="sidebar-foot"><div className="local-icon"><HardDrive size={17}/></div><div><strong>Processamento local</strong><small>Recorte Studio</small></div></div>
    </aside>
    <div className="app-main">
      <div className="topbar"><div className="breadcrumb"><Clapperboard size={17}/><span>Estúdio</span><ChevronRight size={14}/><strong>{pageTitle}</strong></div>
        <button className="system-state" onClick={() => navigate('history')} title={activeCount ? `${activeCount} tarefas em andamento` : systemLabel}><i className={systemReady ? 'online' : !status && !connectionError ? 'connecting' : 'offline'}/><span>{systemLabel}</span>{activeCount > 0 && <small>{activeCount}</small>}</button></div>
      {(connectionError || error) && <div className="global-error content-width"><ErrorMessage>{error || connectionError}</ErrorMessage></div>}
      {page === 'projects' && <Dashboard projects={projects} open={open} choose={choose} youtube={() => {
        if (status && !status.youtube_import) {setError('Reinicie o serviço local para ativar a importação do YouTube.');return}
        setError('');setYoutubeOpen(true)
      }} drop={file => void importVideo(file)} upload={upload} cancel={() => controller.current?.abort()}/>}
      {project && <Workspace key={project.id} project={project} mode={mode} setMode={setMode} refresh={refresh} action={changeJob} back={() => navigate('projects')} afterExport={() => navigate('exports')} visible={page === 'editor'}/>}
      {page === 'editor' && !project && <main className="secondary-page content-width">{selectedId ? <div className="loading"><Busy>Carregando projeto</Busy>{error && <button className="button secondary" onClick={() => open(selectedId)}>Tentar novamente</button>}</div> : <Empty icon={<Clapperboard size={21}/>} title="Importe um vídeo para começar a editar"><button className="button primary" onClick={() => choose()}>Selecionar vídeo</button></Empty>}</main>}
      {page === 'exports' && <main className="content-width secondary-page"><header className="page-heading"><div><h1>Exportações<span className="accent">.</span></h1><p>Reproduza e baixe os vídeos renderizados e os lotes ZIP.</p></div></header><OutputList jobs={jobs.filter(job => job.kind === 'export')} action={changeJob} watch={(job,file) => setOutput({job,file})}/></main>}
      {page === 'history' && <History jobs={jobs} action={changeJob} open={open}/>}
      {youtubeOpen && <YouTubeImport close={() => setYoutubeOpen(false)} queued={id => {setYoutubeOpen(false);setImportJobId(id);navigate('history');void loadGlobal()}}/>}
      {output && <Dialog title={output.file.title} onClose={() => setOutput(null)} wide><div className="dialog-body"><video className="rendered-preview" controls playsInline autoPlay src={jobFile(output.job.id,output.file.name)}/></div></Dialog>}
    </div>
  </div>
}

createRoot(document.getElementById('root')!).render(<Studio/>)
