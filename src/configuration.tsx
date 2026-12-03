import {useState} from 'react'
import {Braces, ChevronDown, Clock3, Scissors, Sparkles, Split, WandSparkles} from 'lucide-react'
import {asTime, toSeconds, type Span} from './api'
import {Busy} from './ui'

function readRanges(input: string): Span[] {
  return input.split(/\n|;/).map(line => line.trim()).filter(Boolean).map(line => {
    const parts = line.split(/[-–—]/).map(toSeconds)
    if (parts.length !== 2 || !parts.every(Number.isFinite)) throw new Error(`Intervalo inválido: ${line}. Use início - fim.`)
    return [parts[0], parts[1]]
  })
}

function Filters({include, exclude, onInclude, onExclude}: {include: string; exclude: string; onInclude: (value: string) => void; onExclude: (value: string) => void}) {
  return <details className="filters">
    <summary><span><Clock3 size={15}/> Restringir intervalos</span><ChevronDown size={15}/></summary>
    <label className="field">Usar somente<textarea rows={2} value={include} onChange={event => onInclude(event.target.value)} placeholder="00:10 - 02:30"/></label>
    <label className="field">Ignorar<textarea rows={2} value={exclude} onChange={event => onExclude(event.target.value)} placeholder="03:10 - 03:25"/></label>
    <small className="quiet">Um intervalo por linha. Aceita segundos ou min:seg.</small>
  </details>
}

const examples = [
  ['10 melhores momentos', 'Encontre os 10 melhores momentos deste vídeo.'],
  ['15 cortes de 1 min', 'Faça 15 cortes de aproximadamente 1 minuto.'],
  ['Momentos engraçados', 'Encontre momentos engraçados de até 45 segundos.'],
  ['Dicas sobre um tema', 'Separe as melhores dicas sobre empreendedorismo.'],
]

export function SmartForm({run, busy, audio}: {run: (operation: () => unknown) => void; busy: boolean; audio: boolean}) {
  const [prompt, setPrompt] = useState('')
  const [count, setCount] = useState('')
  const [target, setTarget] = useState('')
  const [maximum, setMaximum] = useState('')
  const [include, setInclude] = useState('')
  const [exclude, setExclude] = useState('')
  return <form onSubmit={event => {event.preventDefault(); run(() => ({prompt, count: count ? Number(count) : null, target: target ? Number(target) : null, maximum: maximum ? Number(maximum) : null, include: readRanges(include), exclude: readRanges(exclude)}))}}>
    <div className="inspector-heading"><div className="method-icon violet"><Sparkles size={19}/></div><div><h2>Análise inteligente</h2><p>Selecione trechos a partir da fala do vídeo.</p></div></div>
    <label className="field">O que você quer encontrar?<textarea value={prompt} rows={4} required maxLength={2000} placeholder="Ex. Encontre as melhores explicações em cortes de até 45 segundos." onChange={event => setPrompt(event.target.value)}/></label>
    <div className="examples">{examples.map(([label, value]) => <button type="button" key={label} onClick={() => setPrompt(value)}>{label}</button>)}</div>
    <details className="filters"><summary><span><Braces size={15}/> Quantidade e duração</span><ChevronDown size={15}/></summary>
      <div className="fields-three"><label className="field">Cortes<input type="number" min={1} max={250} placeholder="Auto" value={count} onChange={event => setCount(event.target.value)}/></label>
        <label className="field">Alvo (s)<input type="number" min={1} max={3600} step="any" placeholder="Auto" value={target} onChange={event => setTarget(event.target.value)}/></label>
        <label className="field">Máx. (s)<input type="number" min={1} max={3600} step="any" placeholder="Auto" value={maximum} onChange={event => setMaximum(event.target.value)}/></label></div>
    </details>
    <Filters include={include} exclude={exclude} onInclude={setInclude} onExclude={setExclude}/>
    <button className="button primary full" disabled={busy || !prompt.trim() || !audio}>{busy ? <Busy>Processando</Busy> : <><WandSparkles size={17}/> Encontrar melhores momentos</>}</button>
    {!audio && <p className="form-help">O vídeo não tem faixa de áudio. Use os cortes personalizados.</p>}
  </form>
}

export function ManualForm({run, busy, current, duration}: {run: (operation: () => unknown) => void; busy: boolean; current: () => number; duration: number}) {
  const [mode, setMode] = useState<'sequence' | 'ranges'>('sequence')
  const [count, setCount] = useState('5')
  const [length, setLength] = useState('60')
  const [include, setInclude] = useState('')
  const [exclude, setExclude] = useState('')
  const [ranges, setRanges] = useState('')
  const [lengths, setLengths] = useState('')
  const [marked, setMarked] = useState<number | null>(null)
  const [markError, setMarkError] = useState('')
  function insertRange() {
    if (marked === null) return
    const end = current()
    if (end < marked + 0.0999) {setMarkError('Mova o cursor para pelo menos 0,1 s depois do início.'); return}
    setRanges(previous => `${previous.trim()}${previous.trim() ? '\n' : ''}${asTime(marked, true)} - ${asTime(end, true)}`)
    setMarked(null)
    setMarkError('')
  }
  function settings() {
    const sizes = mode === 'sequence' ? lengths.trim().split(/\n|;/).filter(value => value.trim()).map(toSeconds) : []
    if (sizes.some(size => !Number.isFinite(size) || size < 0.1)) throw new Error('Informe durações válidas, uma por linha.')
    return {mode, count: Number(count), length: Number(length), include: readRanges(include), exclude: readRanges(exclude), ranges: mode === 'ranges' ? readRanges(ranges) : [], lengths: sizes}
  }
  return <form onSubmit={event => {event.preventDefault(); run(settings)}}>
    <div className="inspector-heading"><div className="method-icon lime"><Scissors size={19}/></div><div><h2>Cortes personalizados</h2><p>Defina a duração ou os pontos de cada trecho.</p></div></div>
    <div className="segments"><button type="button" aria-pressed={mode === 'sequence'} className={mode === 'sequence' ? 'selected' : ''} onClick={() => setMode('sequence')}><Split size={14}/> Consecutivos</button><button type="button" aria-pressed={mode === 'ranges'} className={mode === 'ranges' ? 'selected' : ''} onClick={() => setMode('ranges')}><Braces size={15}/> Intervalos</button></div>
    {mode === 'sequence' ? <><div className="field-row"><label className="field">Quantidade<input required type="number" min={1} max={250} value={count} onChange={event => setCount(event.target.value)}/></label><label className="field">Duração (s)<input required type="number" min={0.1} max={3600} step="any" value={length} onChange={event => setLength(event.target.value)}/></label></div>
      <p className="form-help">{asTime(duration)} de vídeo · {asTime((Number(count) || 0)*(Number(length) || 0))} solicitados</p>
      <details className="filters"><summary><span><Clock3 size={15}/> Durações diferentes</span><ChevronDown size={15}/></summary><label className="field">Duração por corte<textarea rows={3} value={lengths} placeholder={'00:45\n01:00\n02:15'} onChange={event => setLengths(event.target.value)}/></label><small className="quiet">Informe uma duração por linha para substituir quantidade e duração fixa.</small></details></> : <>
      <label className="field">Intervalos do vídeo<textarea value={ranges} rows={5} required placeholder={'00:10 - 01:10\n02:00 - 02:45'} onChange={event => setRanges(event.target.value)}/></label>
      <div className="marking"><button type="button" className="button secondary" onClick={() => {setMarked(current());setMarkError('')}}>Marcar início</button><button type="button" className="button secondary" onClick={insertRange} disabled={marked === null}>Marcar fim e adicionar</button></div>
      {marked !== null && <small className="quiet mono">Início em {asTime(marked, true)}</small>}{markError && <p className="form-help error-text" role="alert">{markError}</p>}
    </>}
    <Filters include={include} exclude={exclude} onInclude={setInclude} onExclude={setExclude}/>
    <button className="button primary full" disabled={busy}>{busy ? <Busy>Criando cortes</Busy> : <><Scissors size={17}/> Criar cortes</>}</button>
  </form>
}
