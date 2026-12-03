import {useEffect, useMemo, useRef, useState, type CSSProperties, type RefObject} from 'react'
import {Clapperboard, Maximize, Pause, Play, SkipBack, Volume2, VolumeX} from 'lucide-react'
import {asTime, mediaUrl, type Clip, type ProjectDetail, type Word} from './api'

function groupWords(words: Word[], clip: Clip) {
  const groups: Word[][] = []
  let group: Word[] = []
  for (const word of words) {
    if (word.s >= clip.end) break
    if (word.e <= clip.start) continue
    const text = (clip.overrides[String(word.id)] ?? word.t).trim()
    if (!text) continue
    if (group.length && (group.length >= 6 || group.reduce((total, entry) => total + entry.t.length + 1, 0) + text.length > 36 || word.s - group[group.length - 1].e > 0.48 || /[.!?…]$/.test(group[group.length - 1].t))) {
      groups.push(group)
      group = []
    }
    group.push({...word, t: text})
  }
  if (group.length) groups.push(group)
  return groups
}

function activeGroup(groups: Word[][], time: number) {
  let low = 0
  let high = groups.length
  while (low < high) {
    const center = Math.floor((low + high) / 2)
    if (groups[center][0].s <= time) low = center + 1
    else high = center
  }
  const group = groups[low - 1]
  return group && group[group.length - 1].e > time ? group : []
}

export function Player({project, clip, words, refVideo, onTime, onError}: {
  project: ProjectDetail; clip: Clip | null; words: Word[]; refVideo: RefObject<HTMLVideoElement | null>;
  onTime: (time: number) => void; onError: (message: string) => void;
}) {
  const stage = useRef<HTMLDivElement>(null)
  const [playing, setPlaying] = useState(false)
  const [muted, setMuted] = useState(false)
  const [time, setTime] = useState(0)
  const start = clip?.start ?? 0
  const end = clip?.end ?? project.media.duration
  const groups = useMemo(() => clip?.captions ? groupWords(words, clip) : [], [words, clip])
  const currentGroup = activeGroup(groups, time)
  const frameRatio = clip?.ratio && clip.ratio !== 'original' ? Number(clip.ratio.split(':')[0]) / Number(clip.ratio.split(':')[1]) : project.media.width / project.media.height
  const croppedWidth = project.media.height * frameRatio
  const overflow = project.media.width - croppedWidth
  const position = clip && overflow > 0 ? Math.max(0, Math.min(1, (project.media.width * clip.focus - croppedWidth / 2) / overflow)) : 0.5

  useEffect(() => {
    if (!playing || !refVideo.current) return
    let token = 0
    const video = refVideo.current
    const frame = () => {
      if (video.currentTime >= end) {
        video.pause()
        video.currentTime = end
        setTime(end)
        return
      }
      setTime(video.currentTime)
      token = requestAnimationFrame(frame)
    }
    token = requestAnimationFrame(frame)
    return () => cancelAnimationFrame(token)
  }, [end, playing, refVideo])

  function seek(newTime: number) {
    const video = refVideo.current
    if (!video) return
    video.currentTime = newTime
    setTime(newTime)
    onTime(newTime)
  }

  function toggle() {
    const video = refVideo.current
    if (!video) return
    if (!video.paused) {
      video.pause()
    } else {
      if (video.currentTime < start || video.currentTime >= end - 0.025) seek(start)
      void video.play().catch(() => onError('Não foi possível reproduzir o vídeo.'))
    }
  }

  function fullscreen() {
    if (document.fullscreenElement) void document.exitFullscreen()
    else if (stage.current?.requestFullscreen) void stage.current.requestFullscreen().catch(() => onError('Tela cheia indisponível.'))
  }

  const caption = clip?.style
  const captionStyle: (CSSProperties & {'--caption-size': string}) | undefined = caption ? {
    color:caption.color, fontFamily:caption.font, '--caption-size':`${caption.size * Math.min(1, 1/frameRatio)}cqw`,
    ...(caption.box ? {background:caption.background} : {textShadow:`1px 2px 2px ${caption.background}, -1px -1px 2px ${caption.background}`}),
  } : undefined
  return <div className="player">
    <div className="monitor" ref={stage}>
      {project.playable ? <div className="video-frame" style={{'--frame-ratio': frameRatio} as CSSProperties}>
        <video key={project.id} ref={refVideo} src={mediaUrl(project.id, 'video')} poster={project.poster ? mediaUrl(project.id, 'poster') : undefined} preload="metadata" playsInline muted={muted}
          style={{objectPosition: `${position * 100}% 50%`}}
          onLoadedMetadata={() => {if (start) seek(start)}} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)}
          onTimeUpdate={event => {setTime(event.currentTarget.currentTime);onTime(event.currentTarget.currentTime)}}
          onError={() => onError('O navegador não conseguiu reproduzir a mídia.')}/>
        {!playing && <button className="video-play" onClick={toggle} aria-label={clip ? 'Reproduzir corte' : 'Reproduzir original'}><Play size={23} fill="currentColor"/></button>}
        {clip?.layers.filter(layer => time >= clip.start+layer.start && time < clip.start+(layer.end ?? end-start)).map(layer => <div key={layer.id} aria-hidden className={`video-text ${layer.position}`} style={{color: layer.color}}>{layer.text}</div>)}
        {caption && currentGroup.length > 0 && time >= start && time < end && <div aria-hidden className={`video-caption ${caption.position} ${caption.preset}`} style={captionStyle}>
          {currentGroup.map(word => <span key={word.id} style={caption.preset !== 'clean' && time >= word.s && time < word.e ? {color: caption.highlight} : undefined}>{word.t} </span>)}
        </div>}
      </div> : <div className="monitor-empty"><Clapperboard size={32}/><strong>Prévia do vídeo</strong><span>Acompanhe a preparação no histórico do projeto.</span></div>}
    </div>
    <div className="transport">
      <button className="icon-button" onClick={toggle} disabled={!project.playable} aria-label={playing ? 'Pausar' : 'Reproduzir'}>{playing ? <Pause size={17}/> : <Play size={17}/>}</button>
      <button className="icon-button" onClick={() => seek(start)} disabled={!project.playable} aria-label="Voltar ao início"><SkipBack size={15}/></button>
      <span className="mono transport-time">{asTime(Math.min(end, Math.max(start, time)) - start)} <span>/ {asTime(end - start)}</span></span>
      <input className="transport-seek" type="range" aria-label="Posição de reprodução" min={start} max={end} step={0.01} disabled={!project.playable} value={Math.min(end, Math.max(start, time))} onChange={event => seek(Number(event.target.value))}/>
      <button className="icon-button" disabled={!project.playable} onClick={() => setMuted(!muted)} aria-label={muted ? 'Ativar som' : 'Silenciar'}>{muted ? <VolumeX size={17}/> : <Volume2 size={17}/>}</button>
      <button className="icon-button" disabled={!project.playable} onClick={fullscreen} aria-label="Tela cheia"><Maximize size={16}/></button>
    </div>
  </div>
}

export function Timeline({duration, clip, cursor, seek, change, poster}: {
  duration: number; clip: Clip | null; cursor: number; seek: (time: number) => void; change: (part: 'start' | 'end', value: number) => void; poster?: string;
}) {
  const pct = (value: number) => `${Math.max(0, Math.min(100, value / duration * 100))}%`
  return <section className="timeline" aria-label="Linha do tempo">
    <div className="timeline-heading"><strong>Linha do tempo</strong><span className="mono quiet">{asTime(cursor, true)}</span></div>
    <div className="time-ticks" aria-hidden>{[0, .25, .5, .75, 1].map(tick => <span key={tick}>{asTime(tick * duration)}</span>)}</div>
    <div className="timeline-rail" style={poster ? {backgroundImage:`linear-gradient(90deg,#252631bb,#23232dc4),url('${poster}')`} : undefined}>
      {clip && <div className="trim-band" style={{left:pct(clip.start),width:pct(clip.end - clip.start)}}><span/><span/></div>}
      <input className="timeline-seek" type="range" min={0} max={duration} step={0.001} value={Math.min(duration,cursor)} onChange={event => seek(Number(event.target.value))} aria-label="Navegar pelo vídeo original"/>
      {clip && <>
        <input className="trim-input start" type="range" min={0} max={duration} step={0.001} value={clip.start} aria-label="Ajustar início na linha do tempo" onChange={event => change('start', Number(event.target.value))}/>
        <input className="trim-input end" type="range" min={0} max={duration} step={0.001} value={clip.end} aria-label="Ajustar fim na linha do tempo" onChange={event => change('end', Number(event.target.value))}/>
      </>}
      <i className="timeline-cursor" style={{left:pct(cursor)}}/>
    </div>
  </section>
}
