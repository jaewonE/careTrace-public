import { api, ApiError } from '@/lib/api'

/** 문서에 적힌 값과 지금 값이 다를 때(409) 서버가 돌려주는 항목 */
export interface Mismatch {
  id: string
  label: string
  document: string
  current: string
}

export type Choice = 'document' | 'current'

export interface HangulResult {
  blob: Blob
  /** 내려받을 파일 이름(보육 일지 .hwpx, 관찰 일지 .zip) */
  filename: string
  /** 서버가 파일을 저장한 경로(보육 일지는 파일, 관찰 일지는 그 달 폴더) */
  savedPath: string
  /** 관찰 일지: 관찰일지가 없어 건너뛴 아이 */
  skipped: { child_id: number; name: string; reason: string }[]
  /** 관찰 일지: 사진을 넣지 못한 이유 등 */
  notes: string[]
  /** 관찰 일지: 파일 개수 */
  count: number | null
  /** 서버가 저장 위치를 묻는 설정(X-Export-Ask: 1)이면 true. 이때 서버는 기본 경로에 두지 않았고 화면이 저장 위치를 고르게 한다 */
  ask: boolean
}

function header(res: Response, name: string): string {
  const raw = res.headers.get(name)
  if (!raw) return ''
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

function fileName(res: Response, fallback: string): string {
  const m = /filename\*=UTF-8''([^;]+)/i.exec(res.headers.get('Content-Disposition') ?? '')
  if (!m) return fallback
  try {
    return decodeURIComponent(m[1])
  } catch {
    return fallback
  }
}

function parseList<T>(text: string): T[] {
  try {
    const v = JSON.parse(text)
    return Array.isArray(v) ? (v as T[]) : []
  } catch {
    return []
  }
}

/** 한글 파일을 만들어 받는다. 값이 다르면 ApiError(409, body.mismatches)를 던진다. */
export async function requestHangul(
  url: string,
  body: { children?: number[]; choices?: Record<string, Choice> },
  fallbackName: string,
): Promise<HangulResult> {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!res.ok) {
    let data: Record<string, any> = {}
    try {
      data = await res.json()
    } catch {
      // JSON이 아니면 상태 글을 쓴다
    }
    throw new ApiError(res.status, typeof data.error === 'string' ? data.error : res.statusText || `HTTP ${res.status}`, data)
  }
  const count = res.headers.get('X-Export-Count')
  return {
    blob: await res.blob(),
    filename: fileName(res, fallbackName),
    savedPath: header(res, 'X-Export-Path'),
    skipped: parseList(header(res, 'X-Export-Skipped')),
    notes: parseList<string>(header(res, 'X-Export-Notes')),
    count: count === null ? null : Number(count),
    ask: res.headers.get('X-Export-Ask') === '1',
  }
}

/** 받은 파일을 브라우저 내려받기로 저장한다. */
export function downloadBlob(blob: Blob, filename: string) {
  const href = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = href
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 10_000)
}

/**
 * 저장 위치를 골라 저장한다. Electron이면 앱의 저장 창, 브라우저면 백엔드가 띄우는 이 컴퓨터의 저장 창을 쓰고
 * 고른 경로를 돌려준다. 둘 다 안 되면 showSaveFilePicker나 브라우저 내려받기로 대신한다(경로 없음). 취소하면 saved: false.
 */
export async function saveWithPicker(blob: Blob, filename: string): Promise<{ saved: boolean; path?: string }> {
  // 앱(Electron)이면 저장 창을 앱이 띄워 고른 경로를 알 수 있다
  const shell = (window as any).caretraceShell as undefined | { saveFile: (b: Uint8Array, n: string) => Promise<string | null> }
  if (shell) {
    const path = await shell.saveFile(new Uint8Array(await blob.arrayBuffer()), filename)
    return path ? { saved: true, path } : { saved: false }
  }
  // 브라우저면 백엔드(같은 컴퓨터)가 저장 창을 띄운다. 안 되면 아래 브라우저 방식으로 대신한다
  try {
    const form = new FormData()
    form.append('file', blob, filename)
    form.append('name', filename)
    const r = await api.post<{ saved: string | null }>('/api/admin/save-as', form)
    return r.saved ? { saved: true, path: r.saved } : { saved: false }
  } catch {
    // 아래로
  }
  const picker = (window as any).showSaveFilePicker as undefined | ((o: object) => Promise<any>)
  if (!picker) {
    downloadBlob(blob, filename)
    return { saved: true }
  }
  const ext = filename.includes('.') ? filename.slice(filename.lastIndexOf('.')) : '.hwpx'
  const label = ext === '.zip' ? '압축 파일 (.zip)' : '한글 문서 (.hwpx)'
  const mime = ext === '.zip' ? 'application/zip' : 'application/vnd.hancom.hwpx'
  try {
    const handle = await picker({ suggestedName: filename, types: [{ description: label, accept: { [mime]: [ext] } }] })
    const w = await handle.createWritable()
    await w.write(blob)
    await w.close()
    return { saved: true }
  } catch (e) {
    if ((e as Error).name === 'AbortError') return { saved: false }
    // 쓰기 권한이 막히는 등 고른 위치에 직접 쓰지 못하면 브라우저 내려받기로 대신한다
    downloadBlob(blob, filename)
    return { saved: true }
  }
}
