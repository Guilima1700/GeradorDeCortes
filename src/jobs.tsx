import {Archive, ArrowDownToLine, CircleAlert, Clock3, FileText, Film, Play, RotateCcw} from 'lucide-react'
import {activeJob, asTime, dateLabel, jobFile, sizeLabel, type Job, type Output} from './api'
import {Empty, Progress} from './ui'

export const jobNames: Record<Job['kind'], string> = {smart: 'Análise inteligente', transcribe: 'Transcrição', tracking: 'Rastreamento', source: 'Preparação do vídeo', export: 'Exportação', preview: 'Prévia renderizada', youtube: 'Importação do YouTube'}
const statusNames: Record<Job['status'], string> = {queued: 'Na fila', running: 'Em andamento', done: 'Concluído', failed: 'Falhou', cancelled: 'Cancelado'}
export type JobAction = (job: Job, action: 'cancel' | 'resume') => void

export function JobProgress({job, action}: {job: Job; action: JobAction}) {
  return <div className="job-progress">
    <div className="job-progress-top"><strong>{job.stage}</strong><span className="mono accent">{Math.floor(job.progress)}%</span></div>
    <Progress value={job.progress}/>
    <div className="job-progress-bottom"><small>{job.eta != null ? `Estimativa ${asTime(job.eta)}` : 'O processamento continua com a aba fechada.'}</small><button className="text-button" onClick={() => action(job, 'cancel')} disabled={job.cancel}>{job.cancel ? 'Cancelando…' : 'Cancelar'}</button></div>
  </div>
}

export function JobOutcome({job, action}: {job: Job; action: JobAction}) {
  if (activeJob(job)) return <JobProgress job={job} action={action}/>
  if (job.status === 'failed' || job.status === 'cancelled') return <div className="job-outcome">
    <CircleAlert size={16}/><div><p>{job.error || 'Tarefa cancelada.'}</p><button className="text-button" onClick={() => action(job, 'resume')}><RotateCcw size={13}/> Retomar</button>{job.started && <a className="text-button" href={jobFile(job.id, 'job.log')} target="_blank" rel="noreferrer">Ver log</a>}</div>
  </div>
  if (job.kind === 'smart') return <div className="job-outcome success"><div><strong>{job.result.selected ?? 0} de {job.result.requested ?? 0} trechos encontrados</strong><p>{job.result.provider}{job.result.selected !== job.result.requested ? ' · Foram usados os trechos distintos que atendem às faixas e aos limites.' : ''}</p></div></div>
  return null
}

export function History({jobs, action, open}: {jobs: Job[]; action: JobAction; open: (id: string) => void}) {
  return <main className="content-width secondary-page">
    <header className="page-heading"><div><h1>Histórico<span className="accent">.</span></h1><p>Acompanhe, retome e consulte os logs das suas tarefas.</p></div></header>
    {jobs.length ? <div className="history-list">{jobs.map(job => <article className="history-item" key={job.id}>
      <div className="history-heading"><div className={`history-icon ${job.status}`}><Clock3 size={19}/></div>
        <div className="history-main"><strong>{jobNames[job.kind]}</strong>{job.kind === 'youtube' && job.status !== 'done' ? <span className="quiet truncate youtube-job-title">{job.project_name}</span> : <button className="text-button truncate" onClick={() => open(job.project_id)}>{job.project_name}</button>}</div>
        <time className="quiet mono" dateTime={new Date(job.created * 1000).toISOString()}>{dateLabel(job.created)}</time>
        <span className={`job-badge ${job.status}`}>{statusNames[job.status]}</span>
        {job.finished && job.status !== 'cancelled' && <a className="icon-button" title="Abrir log" aria-label="Abrir log" href={jobFile(job.id, 'job.log')} target="_blank" rel="noreferrer"><FileText size={17}/></a>}
      </div>
      <JobOutcome job={job} action={action}/>
    </article>)}</div> : <Empty icon={<Clock3 size={21}/>} title="Nenhuma tarefa registrada">As análises, preparações e renderizações aparecem aqui.</Empty>}
  </main>
}

export function OutputList({jobs, watch, action}: {jobs: Job[]; watch: (job: Job, file: Output) => void; action: JobAction}) {
  if (!jobs.length) return <Empty icon={<Archive size={21}/>} title="Nenhum vídeo exportado">Os arquivos individuais e os pacotes ZIP ficarão disponíveis aqui.</Empty>
  return <div className="output-list">{jobs.map(job => <article className="output-group" key={job.id}>
    <div className="output-heading"><div><h3>{job.project_name || 'Lote de exportação'}</h3><small>{dateLabel(job.created)} · {job.result.files?.length ?? 0} arquivos</small></div>
      {job.result.zip && <a className="button secondary" href={jobFile(job.id, 'cortes.zip', true)}><Archive size={16}/> Baixar ZIP</a>}
    </div>
    <JobOutcome job={job} action={action}/>
    {job.result.warning && <p className="output-warning"><CircleAlert size={15}/>{job.result.warning}</p>}
    {job.result.files?.map(file => <div className="output-row" key={file.name}>
      <Film size={17}/><div><strong className="truncate">{file.title}</strong><small>{asTime(file.duration, true)} · {sizeLabel(file.size)}</small></div>
      <button className="icon-button" title="Reproduzir" aria-label={`Reproduzir ${file.title}`} onClick={() => watch(job, file)}><Play size={16}/></button>
      <a className="icon-button" title="Baixar MP4" aria-label={`Baixar ${file.title}`} href={jobFile(job.id, file.name, true)}><ArrowDownToLine size={17}/></a>
    </div>)}
  </article>)}</div>
}
