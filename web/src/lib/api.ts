import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

export class ApiError extends Error {
  status: number
  /** 오류 응답의 JSON 본문(kind, edited, job_id, reset_at, current_hash …). JSON이 아니면 빈 객체 */
  body: Record<string, any>
  constructor(status: number, message: string, body: Record<string, any> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.body = body
  }
  get kind(): string | undefined {
    return typeof this.body.kind === 'string' ? this.body.kind : undefined
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined || body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  })
  if (!res.ok) {
    let message = res.statusText || `HTTP ${res.status}`
    let body: Record<string, any> = {}
    try {
      const data = await res.json()
      if (data && typeof data === 'object') body = data
      if (typeof data?.error === 'string') message = data.error
      else if (typeof data?.detail === 'string') message = data.detail
      else if (typeof data?.message === 'string') message = data.message
    } catch {
      // 본문이 JSON이 아니면 상태 글을 그대로 쓴다
    }
    throw new ApiError(res.status, message, body)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  delete: <T>(path: string) => request<T>('DELETE', path),
}

export interface Health {
  ok: boolean
  version: string
  data_dir: string
  schema_version: number
  cli: { agy: boolean; codex: boolean; claude: boolean }
}

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => api.get<Health>('/api/health'),
    retry: false,
    refetchInterval: 10_000,
  })
}

// ---------- 텀 · 아이 ----------

export type AgeGroup = '0~1세' | '2세'
export type Sex = '여' | '남'
/** active: 현재 텀에 있고 다니는 중 / inactive: 현재 텀에 있으나 쉬는 중 / past: 현재 텀에 없음 */
export type ChildStatus = 'active' | 'inactive' | 'past'

export interface Activity {
  name: string
  desc?: string
  kind: 'special' | 'regular'
}

export interface Term {
  id: number
  name: string
  age_group: AgeGroup
  start_date: string
  end_date: string | null
  /** 정기 활동 목록(특별활동·그 밖의 정기 활동). 오래된 백엔드에는 없을 수 있다 */
  activities?: Activity[]
  is_current: boolean
  child_count: number
  active_count: number
}

export interface TermChild {
  id: number
  name: string
  short_name: string
  has_photo: boolean
  photo_version: number
  joined_on: string
  left_on: string | null
}

export interface TermDetail extends Term {
  children: TermChild[]
}

export interface Child {
  id: number
  name: string
  short_name: string
  sex: Sex | null
  birth_date: string | null
  has_photo: boolean
  photo_version: number
  status: ChildStatus
}

export interface ChildTerm {
  term_id: number
  name: string
  age_group: AgeGroup
  start_date: string
  end_date: string | null
  joined_on: string
  left_on: string | null
}

/** absent=결석, home=가정보육 */
export type AbsenceKind = 'absent' | 'home'

export interface Absence {
  date: string
  reason: string
  kind: AbsenceKind
}

/** 그날 결석·가정보육 기록(아이 번호 포함) */
export interface DayAbsence extends Absence {
  child_id: number
}

export function useAbsencesOn(date: string) {
  return useQuery({
    queryKey: ['absences', date],
    queryFn: () => api.get<DayAbsence[]>(`/api/children/absences?date=${date}`),
  })
}

/** 출석 바꾸기: kind가 있으면 결석·가정보육으로 기록, null이면 기록을 지운다(출석) */
export function useSetAttendance(date: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (v: { childId: number; kind: AbsenceKind | null; reason: string }) => {
      if (v.kind) return api.post(`/api/children/${v.childId}/absences`, { date, reason: v.reason, kind: v.kind })
      return api.delete(`/api/children/${v.childId}/absences/${date}`)
    },
    onSuccess: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: ['absences'] }),
        qc.invalidateQueries({ queryKey: ['children'] }),
        // 결석 기록이 그날 알림장의 "반 운영 특이사항" 요소를 바꾼다(보육 일지 날짜별 칸이 읽는다)
        qc.invalidateQueries({ queryKey: ['doc', 'notice', date] }),
        qc.invalidateQueries({ queryKey: ['doc', 'journal'] }),
        qc.invalidateQueries({ queryKey: ['docs'] }),
      ]),
  })
}

export interface ChildDetail extends Child {
  terms: ChildTerm[]
  absences: Absence[]
}

export function photoUrl(c: { id: number; photo_version: number }) {
  return `/api/children/${c.id}/photo?v=${c.photo_version}`
}

export function useCurrentTerm() {
  return useQuery({ queryKey: ['terms', 'current'], queryFn: () => api.get<TermDetail | null>('/api/terms/current') })
}

export function useTerms() {
  return useQuery({ queryKey: ['terms', 'list'], queryFn: () => api.get<Term[]>('/api/terms') })
}

export function useTerm(id: number | null) {
  return useQuery({
    queryKey: ['terms', 'detail', id],
    queryFn: () => api.get<TermDetail>(`/api/terms/${id}`),
    enabled: id !== null,
  })
}

export function useChildren(scope: 'current' | 'all') {
  return useQuery({ queryKey: ['children', 'list', scope], queryFn: () => api.get<Child[]>(`/api/children?scope=${scope}`) })
}

export function useChild(id: number) {
  return useQuery({ queryKey: ['children', 'detail', id], queryFn: () => api.get<ChildDetail>(`/api/children/${id}`) })
}

/** 텀·아이를 바꾼 뒤 관련 쿼리를 다시 불러온다 */
export function useRefreshPeople() {
  const qc = useQueryClient()
  return () => Promise.all([qc.invalidateQueries({ queryKey: ['children'] }), qc.invalidateQueries({ queryKey: ['terms'] })])
}

// ---------- 아이 기록 요약 · 관련 문서 ----------

export interface ProfileRecent {
  date: string
  play_name: string | null
  setting: string | null
  kind: 'play' | 'routine' | 'home'
  scene: string
}

export interface ChildProfile {
  recent: ProfileRecent[]
  plays: { name: string; count: number; last_date: string }[]
  areas: { area: string; count: number }[]
  changes: { date: string; change: 'first' | 'extended'; text: string; curriculum: string }[]
  home: { date: string; scene: string }[]
  absences: { date: string; reason: string }[]
  counts: {
    observations: number
    days: number
    interpretations: number
    absences: number
    first_date: string | null
    last_date: string | null
  }
}

export type RelatedType = 'notice' | 'journal' | 'observation' | 'memo'

export interface RelatedDocument {
  tab: 'notice' | 'journal' | 'observation'
  type: RelatedType
  period: string
  key: string
  label: string
  date: string
  /** 화면 주소(해시 포함) */
  path: string
  reason: string
}

export interface RelatedDocuments {
  items: RelatedDocument[]
  counts: Record<RelatedType, number>
}

export function useChildProfile(id: number) {
  return useQuery({ queryKey: ['children', 'profile', id], queryFn: () => api.get<ChildProfile>(`/api/children/${id}/profile`) })
}

export function useChildDocuments(id: number) {
  return useQuery({
    queryKey: ['children', 'documents', id],
    queryFn: () => api.get<RelatedDocuments>(`/api/children/${id}/documents`),
  })
}

// ---------- 문서 · 요소 · 버전 ----------

export type DocType = 'notice' | 'journal' | 'observation'

/** 요소 글이 마지막으로 바뀐 버전(입력 요소는 null) */
export interface LastVersion {
  n: number
  cause: string
  created_at: string
}

export interface DocElement {
  key: string
  kind: string
  child_id: number | null
  text: string
  hash: string
  input: boolean
  edited: boolean
  last_version?: LastVersion | null
}

export interface DocData {
  type: DocType
  period: string
  meta: Record<string, string>
  preamble?: string
  version: number
  elements: DocElement[]
  holiday?: string
  holiday_source?: 'teacher' | 'public' | ''
}

export interface DocListItem {
  type: DocType
  period: string
  version: number
  element_count: number
  /** 주간 요소 수(날짜별 일지 제외) */
  part_count: number
  child_ids: number[]
  /** 쉬는 날 이름(없으면 빈 글) */
  holiday?: string
  holiday_source?: 'teacher' | 'public' | ''
  /** 주 문서는 주간 요소만, 다른 문서는 입력이 아닌 첫 요소(없으면 메모)의 앞 60자 */
  preview?: string
  /** 화면용 이름: 알림장 "10월 26일 (월)", 보육일지 주 이름, 관찰일지 "2026년 10월" */
  label?: string
}

/** 문서가 아직 없으면 null. `?missing=null`로 200+null을 받아 브라우저 콘솔에 404 오류가 찍히지 않는다 */
export function useDoc(type: DocType, period: string) {
  return useQuery({
    queryKey: ['doc', type, period],
    queryFn: async () => {
      try {
        return await api.get<DocData | null>(`/api/docs/${type}/${encodeURIComponent(period)}?missing=null`)
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null
        throw e
      }
    },
    retry: false,
  })
}

export const useNoticeDoc = (date: string) => useDoc('notice', date)

export function useDocList(type: DocType, child?: number) {
  return useQuery({
    queryKey: ['docs', 'list', type, child ?? null],
    queryFn: async () =>
      (await api.get<{ documents: DocListItem[] }>(`/api/docs?type=${type}${child !== undefined ? `&child=${child}` : ''}`))
        .documents,
    retry: false,
  })
}

// ---------- 검색 · 아이별 목록 ----------

export interface SearchHit {
  type: DocType
  period: string
  key: string
  kind: string
  child_id: number | null
  /** 맞은 곳이 [대괄호]로 싸여 있다 */
  snippet: string
  /** 화면 주소(해시 포함) */
  path: string
  label: string
}

export interface SearchParams {
  q: string
  type?: DocType
  child?: number
  /** 쉼표로 여럿: journal_day,week_part */
  kind?: string
}

export function useDocSearch(p: SearchParams) {
  const q = p.q.trim()
  const qs = new URLSearchParams({ q })
  if (p.type) qs.set('type', p.type)
  if (p.child !== undefined) qs.set('child', String(p.child))
  if (p.kind) qs.set('kind', p.kind)
  return useQuery({
    queryKey: ['docs', 'search', qs.toString()],
    queryFn: async () => (await api.get<{ results: SearchHit[] }>(`/api/docs?${qs}`)).results,
    enabled: q.length > 0,
    retry: false,
  })
}

export interface ChildIndexItem {
  period: string
  key: string
  path: string
  label: string
}

export interface ChildIndexGroup {
  child_id: number
  items: ChildIndexItem[]
}

export function useChildrenIndex(type: 'notice' | 'observation') {
  return useQuery({
    queryKey: ['docs', 'children-index', type],
    queryFn: () => api.get<ChildIndexGroup[]>(`/api/docs/children-index?type=${type}`),
    retry: false,
  })
}

// ---------- 주간 일지 ----------

export type DayState = 'journal' | 'notice' | 'memo' | 'holiday' | 'empty'

export interface WeekDay {
  date: string
  weekday: string
  state: DayState
  holiday: string
  holiday_source?: 'teacher' | 'public' | ''
  journal: { key: string; text: string; hash: string; edited: boolean; last_version?: LastVersion | null } | null
  notes: string
  /** 화면에서 따로 보여 주는 결석·가정보육 줄(전체 이름, 고칠 수 없음) */
  absence_lines: string[]
  /** 토·일이고 state=notice일 때만 */
  notice_text?: string
  version: number
  changed_since_week: boolean
}

export interface WeekState {
  week: string
  label: string
  start: string
  end: string
  days: WeekDay[]
  doc: DocData | null
  generated_at: string | null
  /** 비고 칸이 비어 있을 때 내보내기에 들어가는 기본 문장 */
  default_note: string
  can_generate: boolean
  reason: string | null
  warnings: string[]
  stale_days: string[]
}

/** 주간 입력의 옛 주제·계획 줄은 보존하되 새 입력 칸에서 보여 주지 않는다. */
const weekInputHeader = /^(다음 주 주제|교사의 기대|놀잇감|비고|주제|계획)[ \t]*:[ \t]*/gm

export function weekInputValue(text: string, field: '다음 주 주제' | '놀잇감'): string {
  const parts = text.split(weekInputHeader)
  let value = ''
  for (let i = 1; i < parts.length; i += 2) {
    if (parts[i] === field) value = parts[i + 1].replace(/\n+$/, '')
  }
  return value
}

export function setWeekInputValue(text: string, field: '다음 주 주제' | '놀잇감', value: string): string {
  const parts = text.split(weekInputHeader)
  const fields = []
  for (let i = 1; i < parts.length; i += 2) {
    if (parts[i] !== field) fields.push(`${parts[i]}: ${parts[i + 1].trim()}`)
  }
  return [parts[0].trim(), ...fields, `${field}: ${value}`].filter(Boolean).join('\n')
}

export function useWeek(week: string) {
  return useQuery({
    queryKey: ['week', week],
    queryFn: () => api.get<WeekState>(`/api/journal/${encodeURIComponent(week)}`),
    retry: false,
  })
}

export function useWeekGenerate(week: string) {
  return useMutation({
    mutationFn: (v: { overwrite?: boolean }) =>
      api.post<{ job_id: number }>(`/api/journal/${encodeURIComponent(week)}/generate`, { overwrite: !!v.overwrite }),
  })
}

// ---------- 월 관찰일지 ----------

export type ObsState = 'written' | 'ready' | 'few' | 'none'

export interface ObsCandidate {
  id: number
  n: number
  date: string
  kind: string
  where: string
  /** 놀이 이름(일상이면 '일상') */
  play: string
  /** 유형: 실내놀이 · 바깥놀이 · 특별활동 · 일상생활 … */
  type: string
  scene: string
  score: number
  reasons: string[]
  auto: boolean
  picked: boolean
}

export interface ObsChild {
  child_id: number
  short_name: string
  name: string
  state: ObsState
  few_reason: string | null
  element: { key: string; text: string; hash: string; edited: boolean; last_version?: LastVersion | null } | null
  generated_at: string | null
  /** 마지막으로 만들 때 덧붙인 맥락(없으면 빈 글) */
  context: string
  picked_ids: number[]
  picks_source: 'generation' | 'auto'
  auto_ids: number[]
  candidates: ObsCandidate[]
  home: { id: number; date: string; scene: string }[]
  memo: { key: string; text: string; hash: string; saved: boolean }
  date_line: { key: string; text: string; saved: boolean }
}

export interface ObsMonth {
  month: string
  label: string
  term: { id: number; name: string; age_group: string } | null
  scenes: number
  children: ObsChild[]
  doc: DocData | null
  can_generate: boolean
  reason: string | null
}

export function useObservationMonth(month: string) {
  return useQuery({
    queryKey: ['obsmonth', month],
    queryFn: () => api.get<ObsMonth>(`/api/observation/${encodeURIComponent(month)}`),
    retry: false,
  })
}

export interface ObsGenerateBody {
  children?: number[] | null
  picks?: Record<string, number[]> | null
  /** 아이 번호 → 교사가 덧붙인 맥락. 백엔드가 [관찰 기록] 끝에 붙인다 */
  contexts?: Record<string, string> | null
  overwrite?: boolean
}

export function useObservationGenerate(month: string) {
  return useMutation({
    mutationFn: (body: ObsGenerateBody) =>
      api.post<{ job_id: number }>(`/api/observation/${encodeURIComponent(month)}/generate`, body),
  })
}

export interface SavedElement extends DocElement {
  version: number
}

/** 문서·버전·목록 쿼리를 다시 불러오게 한다 */
export function useRefreshDoc() {
  const qc = useQueryClient()
  return (type: string, period: string) =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ['doc', type, period] }),
      qc.invalidateQueries({ queryKey: ['versions', type, period] }),
      ...(type === 'notice' ? [
        qc.invalidateQueries({ queryKey: ['unresolved'] }),
        qc.invalidateQueries({ queryKey: ['absences'] }),   // 알림장을 만들면 끝의 '### 출결'이 출석 기록이 된다
        qc.invalidateQueries({ queryKey: ['doc', 'journal'] }),
        qc.invalidateQueries({ queryKey: ['versions', 'journal'] }),
      ] : []),
      qc.invalidateQueries({ queryKey: ['docs'] }),
      qc.invalidateQueries({ queryKey: ['holidays'] }),
      qc.invalidateQueries({ queryKey: ['week'] }),
      qc.invalidateQueries({ queryKey: ['obsmonth'] }),
    ])
}

export const CAUSE_LABEL: Record<string, string> = {
  generate: '생성',
  edit: '고침',
  restore: '되돌림',
  import: '가져옴',
  migrate: '저장 위치 옮김',
  external: '바깥 수정',
}

export interface VersionItem {
  n: number
  cause: string
  element_key: string | null
  created_at: string
}

export interface VersionDetail extends VersionItem {
  text: string
  elements: { key: string; kind: string; text: string }[]
}

export function useVersions(type: DocType, period: string, enabled = true) {
  return useQuery({
    queryKey: ['versions', type, period],
    queryFn: async () =>
      (await api.get<{ versions: VersionItem[] }>(`/api/docs/${type}/${encodeURIComponent(period)}/versions`)).versions,
    enabled,
    retry: false,
  })
}

export function useVersion(type: DocType, period: string, n: number | null) {
  return useQuery({
    queryKey: ['version', type, period, n],
    queryFn: () => api.get<VersionDetail>(`/api/docs/${type}/${encodeURIComponent(period)}/versions/${n}`),
    enabled: n !== null,
    retry: false,
  })
}

export function useRestore(type: DocType, period: string) {
  const refresh = useRefreshDoc()
  return useMutation({
    mutationFn: (n: number) =>
      api.post<{ version: number }>(`/api/docs/${type}/${encodeURIComponent(period)}/versions/${n}/restore`),
    onSuccess: () => refresh(type, period),
  })
}

// ---------- 하루(알림장) · 작업 ----------

export interface HolidayDay {
  date: string
  name: string
  source: 'teacher' | 'public'
}

export function useHolidays(from: string, to: string) {
  return useQuery({
    queryKey: ['holidays', from, to],
    queryFn: () => api.get<HolidayDay[]>(`/api/holidays?${new URLSearchParams({ from, to })}`),
    retry: false,
  })
}

export function useHolidayStatus() {
  return useQuery({
    queryKey: ['holidays', 'status'],
    queryFn: () => api.get<{ year: number; count: number }>('/api/holidays/status'),
    retry: false,
  })
}

export function useRefreshHolidays() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<{ count: number; years: number[]; error: string }>('/api/holidays/refresh'),
    onSuccess: () => Promise.all(['holidays', 'doc', 'docs', 'week'].map((key) =>
      qc.invalidateQueries({ queryKey: [key] }))),
  })
}

export type StepName = 'notice' | 'context' | 'journal_day'

export interface JobStep {
  name: string
  label: string
  status: 'pending' | 'running' | 'done' | 'failed' | 'quota' | 'skipped'
  error: string | null
  reset_at: string | null
  window: '5h' | 'weekly' | null
  note: string | null
  started_at: string | null
  ended_at: string | null
}

export interface Job {
  id: number
  kind: string
  type: string
  period: string
  status: 'queued' | 'running' | 'done' | 'failed' | 'paused'
  steps: JobStep[]
  created_at: string
  updated_at: string
}

export function useHoliday(date: string) {
  const refresh = useRefreshDoc()
  return useMutation({
    mutationFn: (name: string) => api.put<DocData>(`/api/notice/${date}/holiday`, { name }),
    onSuccess: () => refresh('notice', date),
  })
}

export function useGenerate(date: string) {
  return useMutation({
    /** element: "알림장: 하나"처럼 알림장 하나만 다시 만든다(steps는 보내지 않는다) */
    mutationFn: (v: { steps?: StepName[]; overwrite?: boolean; element?: string }) =>
      api.post<{ job_id: number }>(`/api/notice/${date}/generate`, v),
  })
}

// ---------- 이름 확인(이름이 명단과 안 맞은 장면) ----------

export interface UnresolvedItem {
  id: number
  date: string
  term_id: number
  /** 들린 이름 */
  said_name: string
  scene: string
  play_name: string | null
  kind: 'play' | 'routine' | 'home'
  /** 그날 알림장의 이름 확인 상자 */
  path: string
}

export interface UnresolvedList {
  count: number
  items: UnresolvedItem[]
  dates: { date: string; count: number; path: string }[]
  /** 텀 id → 그 텀의 아이 id(고를 수 있는 아이) */
  terms: Record<string, number[]>
}

export function useUnresolved(date?: string) {
  return useQuery({
    queryKey: ['unresolved', date ?? 'all'],
    queryFn: () => api.get<UnresolvedList>(`/api/observations/unresolved${date ? `?date=${date}` : ''}`),
  })
}

export interface NameGroup {
  /** 들린 이름들(많이 나온 순) */
  names: string[]
  /** 장면 수 */
  count: number
  /** 추정한 아이 id. 비슷한 아이가 없으면 null */
  guess: number | null
}

export interface UnresolvedNames {
  date: string
  count: number
  groups: NameGroup[]
  /** 그날 텀의 아이(재원 먼저) */
  children: { id: number; name: string; short_name: string }[]
  path: string
}

/** 이름 정정 박스: 그날 이름이 명단과 안 맞은 장면의 들린 이름을 비슷한 것끼리 묶은 것 */
export function useUnresolvedNames(date: string) {
  return useQuery({
    queryKey: ['unresolved', 'names', date],
    queryFn: () => api.get<UnresolvedNames>(`/api/observations/unresolved/names?date=${date}`),
  })
}

/** 장면 하나를 아이(child) 또는 반 전체(class)로 정한다. 저장되면 목록을 다시 불러온다. */
export function useResolveObservation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { id: number; child_id: number | null; subject: 'child' | 'class' }) =>
      api.post(`/api/observations/${v.id}/resolve`, { child_id: v.child_id, subject: v.subject }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['unresolved'] }),
  })
}

/** 진행 중인 작업(queued·running·paused). 백엔드에 아직 없으면(404) 빈 목록 */
export function useActiveJobs(type: string, period: string) {
  return useQuery({
    queryKey: ['jobs', 'active', type, period],
    queryFn: async () => {
      try {
        return (await api.get<{ jobs: Job[] }>(`/api/jobs?type=${type}&period=${encodeURIComponent(period)}&active=1`)).jobs
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return []
        throw e
      }
    },
    retry: false,
    refetchOnMount: 'always',
  })
}

export function useRetryJob() {
  return useMutation({ mutationFn: (id: number) => api.post<Job>(`/api/jobs/${id}/retry`) })
}

export function useTranscribe() {
  return useMutation({
    mutationFn: (file: Blob) => {
      const fd = new FormData()
      fd.append('file', file, file.type.includes('mp4') ? 'voice.mp4' : file.type.includes('ogg') ? 'voice.ogg' : 'voice.webm')
      return api.post<{ text: string }>('/api/voice/transcribe', fd)
    },
  })
}

// ---------- 채팅 ----------

export interface ChatSessionItem {
  id: number
  title: string
  created_at: string
  updated_at: string
  /** 마지막 메시지 앞 60자 */
  last: string
}

export interface ChatLink {
  tab: string
  path: string
  label: string
  /** 알림장 한글 내보내기 API 경로. 있으면 이 link 옆에 한글 내보내기 단추를 둔다 */
  hangul?: string
  /** 한글 파일 이름(단추 글자·저장 이름) */
  file?: string
}

/** 저장된 도구 호출 */
export interface ChatToolSaved {
  name: string
  label: string
  input: Record<string, unknown>
  ok: boolean
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  links: ChatLink[]
  tools: ChatToolSaved[]
  status: 'done' | 'error'
  created_at: string
}

export interface ChatSessionData {
  session: ChatSessionItem
  messages: ChatMessage[]
  running: boolean
}

export function useChatSessions(limit?: number) {
  return useQuery({
    queryKey: ['chat', 'sessions', limit ?? 'all'],
    queryFn: () =>
      api
        .get<{ sessions: ChatSessionItem[] }>(`/api/chat/sessions${limit ? `?limit=${limit}` : ''}`)
        .then((r) => r.sessions),
  })
}

export function useChatSession(id: number | null) {
  return useQuery({
    queryKey: ['chat', 'session', id],
    queryFn: () => api.get<ChatSessionData>(`/api/chat/sessions/${id}`),
    enabled: id !== null,
    retry: false,
  })
}

export function useRefreshChat() {
  const qc = useQueryClient()
  return (id?: number) => {
    qc.invalidateQueries({ queryKey: ['chat', 'sessions'] })
    if (id !== undefined) qc.invalidateQueries({ queryKey: ['chat', 'session', id] })
  }
}

export function useCreateChatSession() {
  const refresh = useRefreshChat()
  return useMutation({
    mutationFn: () => api.post<ChatSessionItem>('/api/chat/sessions', {}),
    onSuccess: () => refresh(),
  })
}

export function usePostChatMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { id: number; text: string; files?: string[] }) =>
      api.post<{ message_id: number }>(`/api/chat/sessions/${v.id}/messages`, { text: v.text, files: v.files ?? [] }),
    // 첫 메시지로 제목이 바로 생기므로 사이드바 목록을 다시 읽는다
    onSuccess: () => qc.invalidateQueries({ queryKey: ['chat', 'sessions'] }),
  })
}

export interface ChatUpload {
  name: string
  path: string
  size: number
}

/** 채팅에 끌어다 놓은 파일 하나를 자료 폴더에 저장한다(화면은 원래 경로를 알 수 없다). */
export function useUploadChatFile() {
  return useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData()
      fd.append('file', file, file.name)
      return api.post<ChatUpload>('/api/chat/uploads', fd)
    },
  })
}

export function useDeleteChatSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/api/chat/sessions/${id}`),
    onSuccess: (_d, id) => {
      qc.removeQueries({ queryKey: ['chat', 'session', id] })
      qc.invalidateQueries({ queryKey: ['chat', 'sessions'] })
    },
  })
}

/** 스트리밍 중인 도구 호출 */
export interface ChatToolLive {
  id: string
  name: string
  label: string
  input: Record<string, unknown>
  status: 'running' | 'ok' | 'error'
  error?: string
}

export interface ChatStreamError {
  error: string
  kind?: string
  reset_at?: string
}

export interface ChatStreamState {
  text: string
  tools: ChatToolLive[]
  links: ChatLink[]
  error: ChatStreamError | null
  /** 연결이 열려 있고 아직 done·error·idle을 받지 못함 */
  live: boolean
}

const EMPTY_STREAM: ChatStreamState = { text: '', tools: [], links: [], error: null, live: false }

/**
 * 채팅 답 스트림(SSE). open()을 부르면 /events에 연결해 지금 턴을 처음부터 받는다.
 * done·error·idle이면 닫고 onFinish를 부른다. 연결이 끊기면 stillRunning()으로 확인해 아직 도는 중이면 잠시 뒤 다시 잇는다.
 */
export function useChatStream(id: number, onFinish: () => void, stillRunning: () => Promise<boolean>) {
  const [state, setState] = useState<ChatStreamState>(EMPTY_STREAM)
  const [nonce, setNonce] = useState(0)
  const finishRef = useRef(onFinish)
  const runningRef = useRef(stillRunning)
  finishRef.current = onFinish
  runningRef.current = stillRunning

  useEffect(() => {
    if (nonce === 0) return
    let closed = false
    let timer: ReturnType<typeof setTimeout> | undefined
    setState({ ...EMPTY_STREAM, live: true })
    const es = new EventSource(`/api/chat/sessions/${id}/events`)
    const parse = <T,>(ev: MessageEvent): T | null => {
      try {
        return JSON.parse(ev.data) as T
      } catch {
        return null
      }
    }
    const end = (patch: Partial<ChatStreamState>) => {
      closed = true
      es.close()
      setState((s) => ({ ...s, ...patch, live: false }))
      finishRef.current()
    }
    es.addEventListener('delta', (ev) => {
      const d = parse<{ text: string }>(ev as MessageEvent)
      if (d?.text) setState((s) => ({ ...s, text: s.text + d.text }))
    })
    es.addEventListener('tool', (ev) => {
      const t = parse<ChatToolLive>(ev as MessageEvent)
      if (!t) return
      setState((s) => {
        const i = s.tools.findIndex((x) => x.id === t.id)
        const tools = s.tools.slice()
        if (i >= 0) tools[i] = { ...tools[i], ...t }
        else tools.push(t)
        return { ...s, tools }
      })
    })
    es.addEventListener('link', (ev) => {
      const l = parse<ChatLink>(ev as MessageEvent)
      if (l) setState((s) => ({ ...s, links: [...s.links, l] }))
    })
    es.addEventListener('done', () => end({}))
    es.addEventListener('idle', () => end({}))
    es.addEventListener('error', (ev) => {
      // 서버가 보낸 error 이벤트(data 있음)와 연결 오류(data 없음)를 나눈다
      const data = (ev as MessageEvent).data
      if (typeof data !== 'string') return
      const e = parse<ChatStreamError>(ev as MessageEvent)
      end({ error: e ?? { error: '오류가 났습니다.' } })
    })
    es.onerror = async () => {
      if (closed) return
      closed = true
      es.close()
      let running = false
      try {
        running = await runningRef.current()
      } catch {
        // 확인하지 못하면 끝난 것으로 본다
      }
      if (running) timer = setTimeout(() => setNonce((n) => n + 1), 2000)
      else {
        setState((s) => ({ ...s, live: false }))
        finishRef.current()
      }
    }
    return () => {
      closed = true
      es.close()
      if (timer) clearTimeout(timer)
    }
  }, [id, nonce])

  const open = useCallback(() => setNonce((n) => n + 1), [])
  const clear = useCallback(() => setState(EMPTY_STREAM), [])
  return { stream: state, open, clear }
}

// ---------- 설정 · 정책 개정 (7단계) ----------

export type LlmCli = 'agy' | 'codex' | 'claude'
export type ModelRole = 'task' | 'transcribe' | 'chat' | 'review'
export interface ModelChoice {
  cli: LlmCli
  model: string
}
export interface Settings {
  models: Record<ModelRole, ModelChoice>
  observation_scenes: number
  policy_samples: number
  center_name: string
  teacher_name: string
  /** 한글 내보내기 파일을 두는 폴더(전체 경로) */
  export_dir: string
  /** 켜면 내보낼 때마다 저장 위치를 고른다(기본 경로에 두지 않음) */
  export_ask: boolean
  /** 보육 일지 `[태그]` 이름 → 한글 내보내기 색(#RRGGBB). 목록에 없는 태그는 검정 */
  tag_colors: Record<string, string>
}
export type SettingsPatch = {
  models?: Partial<Record<ModelRole, Partial<ModelChoice>>>
  observation_scenes?: number
  policy_samples?: number
  center_name?: string
  teacher_name?: string
  export_dir?: string
  export_ask?: boolean
  tag_colors?: Record<string, string>
}

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
}

export function useSaveSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (patch: SettingsPatch) => api.put<Settings>('/api/settings', patch),
    onSuccess: (data) => qc.setQueryData(['settings'], data),
  })
}

export interface TagUsage {
  name: string
  days: number
  lines: number
  documents: string[]
  items: { week: string; key: string; date: string; lines: number }[]
}

export function useTagUsage(name: string | null) {
  return useQuery({
    queryKey: ['tags', 'usage', name],
    queryFn: () => api.get<TagUsage>(`/api/tags/usage?name=${encodeURIComponent(name ?? '')}`),
    enabled: name !== null,
    gcTime: 0,
  })
}

export function useMergeTags() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { from: string; to: string }) =>
      api.post<{ changed: number; documents: string[]; settings: Settings }>('/api/tags/merge', v),
    onSuccess: (data) => {
      qc.setQueryData(['settings'], data.settings)
      return Promise.all(['tags', 'doc', 'docs', 'week', 'versions', 'version'].map((key) =>
        qc.invalidateQueries({ queryKey: [key] })))
    },
  })
}

export interface UsageBucket {
  group: string
  window: '5h' | 'weekly'
  remaining_fraction: number
  reset_time: string | null
}

export function useLlmUsage() {
  return useQuery({
    queryKey: ['llm', 'usage'],
    queryFn: () => api.get<{ buckets: UsageBucket[]; error?: string }>('/api/llm/usage'),
    staleTime: 0,
    refetchOnMount: 'always',
    retry: false,
  })
}

export interface CliStatus {
  cli: LlmCli
  found: boolean
  version: string | null
  error: string | null
}

export function useLlmStatus() {
  return useQuery({
    queryKey: ['llm', 'status'],
    queryFn: () => api.get<{ clis: CliStatus[] }>('/api/llm/status'),
    retry: false,
  })
}

export function useLlmModels() {
  return useQuery({
    queryKey: ['llm', 'models'],
    queryFn: () => api.get<Record<LlmCli, string[]>>('/api/llm/models'),
    staleTime: Infinity,
  })
}

export interface AdminInfo {
  data_dir: string
  db_path: string
  schema_version: number
  documents: number
}

export function useAdminInfo() {
  return useQuery({ queryKey: ['admin', 'info'], queryFn: () => api.get<AdminInfo>('/api/admin/info') })
}

export function useReindex() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<{ indexed: number }>('/api/admin/reindex'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'info'] }),
  })
}

export type PolicyDoc = 'notice' | 'journal_daily' | 'journal_weekly' | 'observation'
export type PolicyKind = 'policy' | 'style'
export type PolicyVersionRef = number | 'default'

export interface PolicyKindItem {
  kind: PolicyKind
  name: string
  version: PolicyVersionRef
  body: string
  default_body: string
  updated_at: string | null
}
export interface PolicyDocItem {
  doc: PolicyDoc
  name: string
  kinds: PolicyKindItem[]
}

export function usePolicy() {
  return useQuery({ queryKey: ['policy', 'list'], queryFn: () => api.get<{ docs: PolicyDocItem[] }>('/api/policy') })
}

export interface PolicyVersion {
  version: number
  body: string
  reason: string | null
  created_at: string
}

export function usePolicyVersions(doc: PolicyDoc, kind: PolicyKind, enabled = true) {
  return useQuery({
    queryKey: ['policy', 'versions', doc, kind],
    queryFn: () => api.get<{ versions: PolicyVersion[]; default_body: string }>(`/api/policy/${doc}/${kind}/versions`),
    enabled,
  })
}

export function usePolicyRestore(doc: PolicyDoc, kind: PolicyKind) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (version: PolicyVersionRef) => api.post<unknown>(`/api/policy/${doc}/${kind}/restore`, { version }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policy'] }),
  })
}

export type RevisionStatus = 'proposed' | 'applied' | 'discarded'
export type Recommend = 'apply' | 'revise' | 'discard'
export type Reflected = 'yes' | 'partly' | 'no' | 'na'

export interface RevisionListItem {
  id: number
  doc: PolicyDoc
  kind: PolicyKind
  request: string
  status: RevisionStatus
  created_at: string
  change: boolean | null
  recommend: Recommend | null
}

export function useRevisions(limit = 10) {
  return useQuery({
    queryKey: ['policy', 'revisions', limit],
    queryFn: () => api.get<{ revisions: RevisionListItem[] }>(`/api/policy/revisions?limit=${limit}`),
  })
}

export function useStartRevision() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { doc: PolicyDoc; kind: PolicyKind; request: string; rebaseline?: boolean; parent_id?: number | null }) =>
      api.post<{ revision_id: number; job_id: number }>('/api/policy/revisions', v),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policy', 'revisions'] }),
  })
}

export interface ReviewSample {
  label: string
  reflected: Reflected
  note: string
  unintended: string
  noise: string
}
export interface PolicyReview {
  samples: ReviewSample[]
  summary: string
  recommend: Recommend
}
export interface RevisionSample {
  generation_id: number
  period: string
  child_id: number | null
  label: string
  before: string
  after: string | null
  error: string | null
}
export interface RevisionDetail {
  id: number
  doc: PolicyDoc
  kind: PolicyKind
  request: string
  proposed: string | null
  explanation: string | null
  status: RevisionStatus
  created_at: string
  job_id?: number | null
  base_version?: PolicyVersionRef
  base_body?: string
  change?: boolean
  problems?: string[]
  rebaseline?: boolean
  parent_id?: number | null
  samples?: RevisionSample[]
  review?: PolicyReview | null
}
export interface RevisionData {
  revision: RevisionDetail
  current: { version: PolicyVersionRef; body: string }
  job: Job | null
}

export function useRevision(id: number) {
  return useQuery({
    queryKey: ['policy', 'revision', id],
    queryFn: () => api.get<RevisionData>(`/api/policy/revisions/${id}`),
  })
}

export function useRevisionAction(id: number, action: 'apply' | 'discard') {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<unknown>(`/api/policy/revisions/${id}/${action}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policy'] }),
  })
}

// ---------- 관찰 일지 이미지 ----------

export interface ObsImage {
  id: number
  url: string
  original_name: string
  mime: string
  size: number
  position: number
  created_at: string
}

/** 아이·달마다 최대 2장(백엔드 규칙과 같다) */
export const OBS_IMAGE_MAX = 2
export const OBS_IMAGE_MAX_BYTES = 20 * 1024 * 1024

export function useObservationImages(month: string, childId: number) {
  return useQuery({
    queryKey: ['obsimages', month, childId],
    queryFn: () => api.get<ObsImage[]>(`/api/observation/${encodeURIComponent(month)}/children/${childId}/images`),
    retry: false,
  })
}

export function useUploadObservationImages(month: string, childId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (files: File[]) => {
      const fd = new FormData()
      files.forEach((f) => fd.append('files', f, f.name))
      return api.post<ObsImage[]>(`/api/observation/${encodeURIComponent(month)}/children/${childId}/images`, fd)
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['obsimages', month, childId] }),
  })
}

export function useDeleteObservationImage(month: string, childId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.delete<{ id: number }>(`/api/observation/images/${id}`),
    onSettled: () => qc.invalidateQueries({ queryKey: ['obsimages', month, childId] }),
  })
}
