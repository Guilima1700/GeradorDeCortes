export type Span = [number, number]
export type Mode = 'smart' | 'manual' | 'edit'
export type Position = 'top' | 'middle' | 'bottom'
export type Media = {duration: number; width: number; height: number; fps: number; size: number; aspect: string; audio_stream: number | null}
export type Project = {id: string; name: string; media: Media; created: number; updated: number; playable: boolean; poster: boolean; clip_count?: number}
export type Word = {id: number; s: number; e: number; t: string; p: number}
export type Person = {id: string; first: number; seconds: number}
export type CaptionStyle = {preset: 'impact' | 'dynamic' | 'clean'; font: string; size: number; color: string; highlight: string; background: string; position: Position; box: boolean}
export type Layer = {id: string; text: string; color: string; position: Position; start: number; end: number | null}
export type Clip = {
  id: string; revision: number; title: string; start: number; end: number; original: Span;
  origin: 'smart' | 'manual'; score: number | null; reason: string; excerpt: string;
  ratio: 'original' | '9:16' | '16:9' | '1:1'; tracking: boolean; subject: string; focus: number;
  captions: boolean; style: CaptionStyle; overrides: Record<string, string>; layers: Layer[];
}
export type Output = {name: string; title: string; clip: string; revision: number; size: number; duration: number}
export type Job = {
  id: string; project_id: string; project_name?: string; kind: 'smart' | 'transcribe' | 'tracking' | 'source' | 'export' | 'preview' | 'youtube';
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'; created: number; started: number | null; finished: number | null;
  stage: string; progress: number; eta: number | null; error: string | null; cancel: boolean;
  result: {files?: Output[]; zip?: boolean; warning?: string; provider?: string; requested?: number; selected?: number; clip_ids?: string[]}
}
export type ProjectDetail = Project & {clips: Clip[]; jobs: Job[]; transcribed: boolean; people: Person[] | null}
export type SystemStatus = {worker: boolean; ffmpeg: boolean; provider: string; whisper: string; youtube_import?: boolean}

function errorMessage(data: {detail?: unknown} | null, status: number) {
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail)) {
    const location = data.detail[0]?.loc?.slice(1).join(' › ')
    return location ? `Verifique o valor de ${location}.` : 'Verifique os campos preenchidos.'
  }
  return status === 503 ? 'O serviço local está indisponível.' : `A solicitação falhou (${status}).`
}

export async function api<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {method, cache: 'no-store',
    ...(data === undefined ? {} : {headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)}),
  })
  if (!response.ok) throw new Error(errorMessage(await response.json().catch(() => null), response.status))
  return response.status === 204 ? undefined as T : response.json()
}

export function uploadFile(file: File, progress: (percentage: number) => void, signal: AbortSignal) {
  return new Promise<Project>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const abort = () => xhr.abort()
    xhr.open('POST', `/api/projects?filename=${encodeURIComponent(file.name)}`)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.responseType = 'json'
    xhr.upload.onprogress = event => { if (event.lengthComputable) progress(event.loaded / event.total * 100) }
    xhr.onload = () => xhr.status === 201 ? resolve(xhr.response) : reject(new Error(errorMessage(xhr.response, xhr.status)))
    xhr.onerror = () => reject(new Error('Não foi possível enviar o vídeo. Verifique se o estúdio está em execução.'))
    xhr.onabort = () => reject(new DOMException('Envio cancelado.', 'AbortError'))
    xhr.onloadend = () => signal.removeEventListener('abort', abort)
    signal.addEventListener('abort', abort, {once: true})
    xhr.send(file)
  })
}

export const activeJob = (job: Job) => job.status === 'queued' || job.status === 'running'
export const message = (error: unknown) => error instanceof Error ? error.message : 'Ocorreu um erro inesperado.'
export const projectRoute = (id: string) => `/projects/${id}`
export const mediaUrl = (id: string, name: string) => `/api${projectRoute(id)}/media/${name}`
export const jobFile = (id: string, name: string, download = false) => `/api/jobs/${id}/files/${encodeURIComponent(name)}${download ? '?download=true' : ''}`

export function editPayload(clip: Clip) {
  const {id, origin, original, score, reason, excerpt, ...editable} = clip
  return editable
}

export function asTime(value: number, fractions = false) {
  const total = Math.max(0, Math.round(value * (fractions ? 1000 : 1)))
  const seconds = fractions ? Math.floor(total / 1000) : total
  const parts = [Math.floor(seconds / 60) % 60, seconds % 60].map(t => String(t).padStart(2, '0'))
  if (seconds >= 3600) parts.unshift(String(Math.floor(seconds / 3600)).padStart(2, '0'))
  return parts.join(':') + (fractions ? `.${String(total % 1000).padStart(3, '0')}` : '')
}

export function toSeconds(input: string) {
  const str = input.trim().replace(',', '.')
  if (!/^\d+(?::\d{1,2}){0,2}(?:\.\d{1,3})?$/.test(str)) return NaN
  const parts = str.split(':').map(Number)
  if (parts.slice(1).some(part => part >= 60)) return NaN
  return parts.reduce((total, part) => total * 60 + part, 0)
}

export function sizeLabel(size: number) {
  const scale = size >= 1024**3 ? 1024**3 : size >= 1024**2 ? 1024**2 : size >= 1024 ? 1024 : 1
  return `${new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 1}).format(size / scale)} ${scale === 1024**3 ? 'GB' : scale === 1024**2 ? 'MB' : scale === 1024 ? 'KB' : 'B'}`
}

export const dateLabel = (seconds: number) => new Intl.DateTimeFormat('pt-BR', {dateStyle: 'short', timeStyle: 'short'}).format(seconds * 1000)
