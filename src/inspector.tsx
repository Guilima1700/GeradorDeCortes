import {useState} from 'react'
import {Captions, Check, ChevronLeft, ChevronRight, Crosshair, Eye, Focus, Layers2, Plus, RotateCcw, Scissors, Trash2, Type} from 'lucide-react'
import {asTime, mediaUrl, toSeconds, type CaptionStyle, type Clip, type Layer, type Person, type Position, type Word} from './api'
import {Busy, ErrorMessage} from './ui'

export type InspectorTab = 'cut' | 'captions' | 'visual'
const ratioOptions: Clip['ratio'][] = ['original', '9:16', '16:9', '1:1']
const positions: [Position, string][] = [['top', 'Topo'], ['middle', 'Centro'], ['bottom', 'Base']]

function TimeField({label, value, change}: {label: string; value: number; change: (value: number) => void}) {
  const [text, setText] = useState(asTime(value, true))
  const [focused, setFocused] = useState(false)
  const [invalid, setInvalid] = useState(false)
  return <label className="field">{label}<input className="mono" type="text" inputMode="decimal" aria-invalid={invalid} value={focused ? text : asTime(value, true)}
    onFocus={() => {setText(asTime(value, true));setFocused(true);setInvalid(false)}} onChange={event => setText(event.target.value)}
    onBlur={() => {const parsed = toSeconds(text);setFocused(false);setInvalid(!Number.isFinite(parsed));if (Number.isFinite(parsed)) change(parsed)}}
    onKeyDown={event => {if (event.key === 'Enter') event.currentTarget.blur()}}/>{invalid && <small className="error-text">Use segundos ou min:seg.</small>}</label>
}

function PositionSelect({value, change}: {value: Position; change: (position: Position) => void}) {
  return <select value={value} onChange={event => change(event.target.value as Position)}>{positions.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
}

function ColorField({label, value, change}: {label: string; value: string; change: (color: string) => void}) {
  return <label className="field color-field">{label}<span><input type="color" value={value} onChange={event => change(event.target.value)}/><code>{value}</code></span></label>
}

function WordList({words, clip, change, seek}: {words: Word[]; clip: Clip; change: (patch: Partial<Clip>) => void; seek: (time: number) => void}) {
  const [page, setPage] = useState(0)
  const display = words.filter(word => word.e > clip.start && word.s < clip.end)
  const pages = Math.max(1, Math.ceil(display.length / 60))
  const current = Math.min(pages - 1, page)
  return <div className="word-editor">
    <div className="inline-title"><strong>Palavras</strong><small className="quiet">{display.length}</small></div>
    {!display.length && <p className="form-help">Nenhuma palavra detectada neste trecho.</p>}
    {display.length > 0 && <div className="word-list">{display.slice(current*60, (current+1)*60).map(word => <div key={word.id}>
      <button className="text-button mono" title="Ir até a palavra" onClick={() => seek(Math.max(clip.start, word.s))}>{asTime(word.s-clip.start, true)}</button>
      <input aria-label={`Palavra em ${asTime(word.s-clip.start, true)}`} maxLength={80} value={clip.overrides[String(word.id)] ?? word.t} onChange={event => change({overrides:{...clip.overrides,[String(word.id)]:event.target.value}})}/>
    </div>)}</div>}
    {pages > 1 && <div className="paging"><button className="icon-button" disabled={current === 0} onClick={() => setPage(current-1)} aria-label="Palavras anteriores"><ChevronLeft size={17}/></button><span className="mono">{current+1} / {pages}</span><button className="icon-button" disabled={current+1 >= pages} onClick={() => setPage(current+1)} aria-label="Próximas palavras"><ChevronRight size={17}/></button></div>}
  </div>
}

function CaptionEditor({clip, change, words, transcribed, loadingWords, audio, transcribe, busy, seek, wordsError}: {
  clip: Clip; change: (patch: Partial<Clip>) => void; words: Word[]; transcribed: boolean; loadingWords: boolean; audio: boolean;
  transcribe: () => void; busy: boolean; seek: (time: number) => void; wordsError: string;
}) {
  const style = clip.style
  const setStyle = (patch: Partial<CaptionStyle>) => change({style:{...style,...patch}})
  return <>
    <label className="switch-line"><span><strong>Incorporar legendas</strong><small>Por palavra, em português brasileiro</small></span><input type="checkbox" checked={clip.captions} onChange={event => change({captions:event.target.checked})}/></label>
    {clip.captions && <>
      <label className="field">Estilo<select value={style.preset} onChange={event => {const preset = event.target.value as CaptionStyle['preset'];setStyle({preset, box:preset === 'dynamic', highlight:preset === 'dynamic' ? '#b3a5ff' : '#d9fb75'})}}><option value="impact">Impacto em caixa alta</option><option value="dynamic">Destaque com fundo</option><option value="clean">Limpo, sem destaque</option></select></label>
      <div className="field-row"><label className="field">Fonte<select value={style.font} onChange={event => setStyle({font:event.target.value})}>{['Arial','Verdana','Georgia','Trebuchet MS','DejaVu Sans','Liberation Sans'].map(font => <option key={font}>{font}</option>)}</select></label><label className="field">Posição<PositionSelect value={style.position} change={position => setStyle({position})}/></label></div>
      <label className="field">Tamanho · {style.size}%<input type="range" min={2} max={14} step={0.5} value={style.size} onChange={event => setStyle({size:Number(event.target.value)})}/></label>
      <div className="fields-three"><ColorField label="Texto" value={style.color} change={color => setStyle({color})}/><ColorField label="Destaque" value={style.highlight} change={highlight => setStyle({highlight})}/><ColorField label="Fundo" value={style.background} change={background => setStyle({background})}/></div>
      <label className="switch-line compact"><span>Fundo sólido</span><input type="checkbox" checked={style.box} onChange={event => setStyle({box:event.target.checked})}/></label>
      <ErrorMessage>{wordsError}</ErrorMessage>
      {transcribed ? loadingWords ? <div className="form-help"><Busy>Carregando palavras</Busy></div> : <WordList key={clip.id} clip={clip} words={words} change={change} seek={seek}/>
        : <div className="context-box"><Captions size={18}/><p>{audio ? 'Transcreva o áudio para revisar as palavras antes de exportar.' : 'O vídeo não tem faixa de áudio.'}</p>{audio && <button className="button secondary full" onClick={transcribe} disabled={busy}>{busy ? <Busy>Transcrevendo</Busy> : 'Transcrever áudio'}</button>}</div>}
    </>}
  </>
}

function LayerEditor({layer, change, remove}: {layer: Layer; change: (patch: Partial<Layer>) => void; remove: () => void}) {
  return <div className="layer-card">
    <div className="inline-title"><span><Type size={15}/> Texto sobreposto</span><button className="icon-button danger" title="Remover texto" aria-label="Remover texto" onClick={remove}><Trash2 size={15}/></button></div>
    <label className="field">Texto<textarea rows={2} maxLength={160} value={layer.text} onChange={event => change({text:event.target.value})}/></label>
    <div className="field-row"><label className="field">Posição<PositionSelect value={layer.position} change={position => change({position})}/></label><ColorField label="Cor" value={layer.color} change={color => change({color})}/></div>
    <div className="field-row"><label className="field">Início no corte (s)<input type="number" min={0} step="any" value={layer.start} onChange={event => change({start:Number(event.target.value)})}/></label><label className="field">Fim no corte (s)<input type="number" min={0} step="any" placeholder="Até o fim" value={layer.end ?? ''} onChange={event => change({end:event.target.value ? Number(event.target.value) : null})}/></label></div>
  </div>
}

function VisualEditor({clip, change, people, projectId, prepare, tracking}: {clip: Clip; change: (patch: Partial<Clip>) => void; people: Person[] | null; projectId: string; prepare: () => void; tracking: boolean}) {
  return <>
    <div className="field"><span>Proporção</span><div className="ratio-options">{ratioOptions.map(ratio => <button key={ratio} aria-pressed={clip.ratio === ratio} className={clip.ratio === ratio ? 'selected' : ''} onClick={() => change({ratio})}><i className={`ratio-shape ${ratio === '9:16' ? 'vertical' : ratio === '1:1' ? 'square' : ''}`}/>{ratio === 'original' ? 'Original' : ratio}</button>)}</div></div>
    {clip.ratio !== 'original' && <>
      <label className="switch-line"><span><strong>Rastrear pessoas</strong><small>Segue o sujeito durante o corte</small></span><input type="checkbox" checked={clip.tracking} onChange={event => change({tracking:event.target.checked})}/></label>
      <label className="field">Centro horizontal<input type="range" min={0} max={1} step={0.01} value={clip.focus} onChange={event => change({focus:Number(event.target.value)})}/></label>
      {clip.tracking && <div className="context-box"><Focus size={18}/><p>O enquadramento em movimento aparece na prévia renderizada.</p>
        {people === null ? <button className="button secondary full" onClick={prepare} disabled={tracking}>{tracking ? <Busy>Identificando pessoas</Busy> : <><Crosshair size={15}/> Identificar pessoas</>}</button> : people.length === 0 ? <small>Nenhuma pessoa reconhecida neste vídeo.</small> : <>
          <label className="field">Sujeito prioritário<select value={clip.subject} onChange={event => change({subject:event.target.value})}><option value="auto">Automático · provável falante</option>{people.map((person, idx) => <option key={person.id} value={person.id}>Pessoa {idx+1} · {asTime(person.first)}</option>)}</select></label>
          {clip.subject !== 'auto' && <img className="subject-image" src={mediaUrl(projectId, `person-${clip.subject}`)} alt="Pessoa selecionada"/>}
        </>}
      </div>}
    </>}
    <div className="inline-title visual-heading"><strong>Elementos visuais</strong><button className="text-button" disabled={clip.layers.length >= 20} onClick={() => change({layers:[...clip.layers,{id:crypto.randomUUID(),text:'Seu texto',position:'top',color:'#ffffff',start:0,end:null}]})}><Plus size={15}/> Texto</button></div>
    {clip.layers.length === 0 && <p className="form-help">Adicione um título ou texto sobre o vídeo.</p>}
    {clip.layers.map(layer => <LayerEditor key={layer.id} layer={layer} change={patch => change({layers:clip.layers.map(item => item.id === layer.id ? {...item,...patch} : item)})} remove={() => change({layers:clip.layers.filter(item => item.id !== layer.id)})}/>) }
  </>
}

export default function Inspector({clip, tab, setTab, change, trim, seek, cursor, save, preview, remove, dirty, working,
  words, transcribed, loadingWords, audio, transcribe, preparing, people, projectId, prepareTracking, tracking, wordsError}: {
  clip: Clip; tab: InspectorTab; setTab: (tab: InspectorTab) => void; change: (patch: Partial<Clip>) => void;
  trim: (part: 'start' | 'end', time: number) => void; seek: (time: number) => void; cursor: () => number;
  save: () => void; preview: () => void; remove: () => void; dirty: boolean; working: boolean;
  words: Word[]; transcribed: boolean; loadingWords: boolean; audio: boolean; transcribe: () => void; preparing: boolean;
  people: Person[] | null; projectId: string; prepareTracking: () => void; tracking: boolean; wordsError: string;
}) {
  const tabs = [{id:'cut',label:'Trecho',icon:Scissors},{id:'captions',label:'Legendas',icon:Captions},{id:'visual',label:'Visual',icon:Layers2}] as const
  return <>
    <div className="inspector-heading"><div className="method-icon lime"><Scissors size={18}/></div><div><h2>Editar corte</h2><p>{dirty ? 'Alterações pendentes' : 'Edição salva'}</p></div></div>
    <div className="segments editor-tabs" aria-label="Ferramentas de edição">{tabs.map(({id,label,icon:Icon}) => <button key={id} aria-pressed={tab === id} className={tab === id ? 'selected' : ''} onClick={() => setTab(id)}><Icon size={14}/>{label}</button>)}</div>
    {tab === 'cut' && <>
      <label className="field">Título do corte<input value={clip.title} maxLength={100} onChange={event => change({title:event.target.value})}/></label>
      <div className="field-row"><TimeField label="Início" value={clip.start} change={time => trim('start',time)}/><TimeField label="Fim" value={clip.end} change={time => trim('end',time)}/></div>
      <div className="marking"><button className="button secondary" onClick={() => trim('start',cursor())}>Início no cursor</button><button className="button secondary" onClick={() => trim('end',cursor())}>Fim no cursor</button></div>
      <p className="form-help mono">Duração {asTime(clip.end - clip.start, true)}</p>
      {clip.reason && <div className="context-box"><strong>{clip.score} / 100 · relevância</strong><p>{clip.reason}</p><blockquote>{clip.excerpt}</blockquote></div>}
      <div className="edit-tools"><button className="text-button" onClick={() => {change({start:clip.original[0],end:clip.original[1]});seek(clip.original[0])}}><RotateCcw size={15}/> Restaurar trecho inicial</button><button className="text-button danger" onClick={remove}><Trash2 size={15}/> Descartar</button></div>
    </>}
    {tab === 'captions' && <CaptionEditor clip={clip} change={change} words={words} transcribed={transcribed} loadingWords={loadingWords} audio={audio} transcribe={transcribe} busy={preparing} seek={seek} wordsError={wordsError}/>}
    {tab === 'visual' && <VisualEditor clip={clip} change={change} people={people} projectId={projectId} prepare={prepareTracking} tracking={tracking}/>}
    <div className="inspector-actions"><button className="button secondary" onClick={preview} disabled={working}><Eye size={16}/> Renderizar prévia</button><button className="button primary" onClick={save} disabled={working || !dirty}>{working ? <Busy>Salvando</Busy> : <><Check size={16}/> Salvar</>}</button></div>
  </>
}
