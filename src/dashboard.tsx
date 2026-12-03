import {useState, type DragEvent} from 'react'
import {ArrowDownToLine, ArrowRight, Clapperboard, Film, FolderOpen, HardDrive, Link, Plus, Scissors, Sparkles, Upload, X} from 'lucide-react'
import {asTime, dateLabel, mediaUrl, sizeLabel, type Mode, type Project} from './api'
import {Empty, Progress} from './ui'

export type UploadState = {name: string; progress: number}

function CutArtwork() {
  return <div className="cut-art" aria-hidden="true">
    <div className="cut-grid"/>
    <div className="art-orbit orbit-outer"/><div className="art-orbit orbit-inner"/>
    <div className="art-track track-top"><i/><i/><i/></div>
    <div className="art-track track-middle"><i/><i/><i/><i/></div>
    <div className="art-track track-bottom"><i/><i/></div>
    <div className="art-playhead"><span/></div>
    <div className="art-mark"><Scissors size={24} strokeWidth={1.7}/></div>
    <div className="art-corner top-left"/><div className="art-corner bottom-right"/>
  </div>
}

export default function Dashboard({projects, open, choose, youtube, drop, upload, cancel}: {
  projects: Project[]; open: (id: string) => void; choose: (mode?: Mode) => void;
  youtube: () => void; drop: (file: File) => void; upload: UploadState | null; cancel: () => void;
}) {
  const [dragging, setDragging] = useState(false)
  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    const file = event.dataTransfer.files.item(0)
    if (file && !upload) drop(file)
  }
  return <div className="dashboard content-width">
    <header className="page-heading">
      <div><div className="eyebrow"><span/> BIBLIOTECA</div><h1>Seus projetos<span className="accent">.</span></h1><p>Importe um vídeo e transforme os melhores momentos em cortes prontos.</p></div>
      <button className="button primary" onClick={() => choose()} disabled={!!upload}><Plus size={18}/> Novo projeto</button>
    </header>

    <section className={`import-card ${dragging ? 'dragging' : ''}`} onDragOver={event => {event.preventDefault(); setDragging(true)}} onDragLeave={event => {if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragging(false)}} onDrop={onDrop}>
      <div className="import-content">
        <div className="import-icon"><Upload size={22} strokeWidth={1.8}/></div>
        {upload ? <><h2>Importando vídeo</h2><p className="truncate" title={upload.name}>{upload.name}</p><div className="upload-progress"><Progress value={upload.progress}/><span className="mono">{upload.progress >= 100 ? 'Validando' : `${Math.round(upload.progress)}%`}</span><button className="icon-button" aria-label="Cancelar upload" onClick={cancel}><X size={17}/></button></div></>
          : <><h2>Importe seu próximo vídeo</h2><p>Arraste um arquivo para cá ou importe por link.</p><div className="import-actions"><button className="button primary" onClick={() => choose()}><ArrowDownToLine size={17}/> Enviar do computador</button><button className="button secondary" onClick={youtube}><Link size={16}/> Importar do YouTube</button></div><div className="import-formats"><Film size={14}/> MP4, MOV, AVI, MKV e WebM</div></>}
      </div>
      <CutArtwork/>
    </section>

    <section className="methods" aria-label="Modos de corte">
      <button className="method-card" onClick={() => choose('smart')} disabled={!!upload}>
        <span className="method-icon violet"><Sparkles size={19}/></span><span><strong>Cortes com IA</strong><small>Descreva o que procura e revise os trechos sugeridos.</small></span><ArrowRight className="method-arrow" size={17}/>
      </button>
      <button className="method-card" onClick={() => choose('manual')} disabled={!!upload}>
        <span className="method-icon lime"><Scissors size={19}/></span><span><strong>Cortes personalizados</strong><small>Defina intervalos ou divida em partes consecutivas.</small></span><ArrowRight className="method-arrow" size={17}/>
      </button>
    </section>

    <section className="recent">
      <div className="section-title"><h2>Projetos recentes</h2>{projects.length > 0 && <span className="quiet mono">{projects.length} {projects.length === 1 ? 'PROJETO' : 'PROJETOS'}</span>}</div>
      {projects.length ? <div className="project-list">{projects.map(project => <button className="project-row" key={project.id} onClick={() => open(project.id)}>
        <span className="project-thumbnail">{project.poster ? <img src={mediaUrl(project.id, 'poster')} alt=""/> : <Clapperboard size={20}/>}</span>
        <span className="project-name"><strong className="truncate">{project.name}</strong><small>{dateLabel(project.updated)} · {sizeLabel(project.media.size)}</small></span>
        <span className="project-meta mono">{asTime(project.media.duration)}</span>
        <span className="project-meta">{project.clip_count ?? 0} cortes</span><ArrowRight size={17}/>
      </button>)}</div> : <Empty icon={<FolderOpen size={21}/>} title="Nenhum projeto ainda">Seus vídeos e cortes aparecerão aqui após a primeira importação.</Empty>}
    </section>
    <div className="dashboard-footer"><HardDrive size={13}/> Arquivos e projetos armazenados neste computador.</div>
  </div>
}
