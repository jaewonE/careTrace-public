import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Popover } from '@/components/Popover'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import {
  useAdminInfo,
  useHolidayStatus,
  useRefreshHolidays,
  useMergeTags,
  useTagUsage,
  useReindex,
  useSaveSettings,
  useSettings,
} from '@/lib/api'
import { cn } from '@/lib/utils'
import { useOpenFolder } from './adminTools'

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-8">
      <h2 className="text-sm font-medium">{title}</h2>
      <div className="mt-3 rounded-lg border border-border p-4">{children}</div>
    </section>
  )
}

export function SettingsGeneral() {
  return (
    <div className="mx-auto max-w-[1152px] px-10 py-10">
      <h1 className="text-xl font-semibold tracking-tight">설정</h1>
      <UserInfoCard />
      <Section title="공개용 데모">문서 생성과 채팅, 받아쓰기는 가상 응답을 사용합니다. 한글 파일에는 예시 문장만 담깁니다.</Section>
      <NumberCard />
      <TagColorCard />
      <DataCard />
      <HolidayStatus />
    </div>
  )
}

function UserInfoCard() {
  const settings = useSettings()
  const save = useSaveSettings()
  const [center, setCenter] = useState('')
  const [teacher, setTeacher] = useState('')
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    if (settings.data) {
      setCenter(settings.data.center_name)
      setTeacher(settings.data.teacher_name)
    }
  }, [settings.data])

  const fields = [
    { id: 'center-name', label: '어린이집', hint: '문서에 들어가는 어린이집 이름', value: center, set: setCenter },
    { id: 'teacher-name', label: '사용자 이름', hint: '관찰 일지의 관찰 교사', value: teacher, set: setTeacher },
  ]

  return (
    <Section title="사용자 정보">
      {settings.isPending && <p className="text-sm text-muted-foreground">불러오는 중…</p>}
      {settings.isError && <ErrorText>{settings.error.message}</ErrorText>}
      {settings.data && (
        <>
          <div className="grid gap-4">
            {fields.map((f) => (
              <div key={f.id} className="flex flex-wrap items-center gap-3 text-sm">
                <label htmlFor={f.id} className="grid flex-1 gap-0.5">
                  <span className="font-medium">{f.label}</span>
                  <span id={`${f.id}-hint`} className="text-xs text-muted-foreground">{f.hint}</span>
                </label>
                <Input
                  id={f.id}
                  aria-describedby={`${f.id}-hint`}
                  className="w-48"
                  maxLength={40}
                  value={f.value}
                  onChange={(e) => {
                    setSaved(false)
                    f.set(e.target.value)
                  }}
                />
              </div>
            ))}
          </div>
          <ErrorText>{save.error?.message}</ErrorText>
          <div className="mt-4 flex items-center gap-3">
            <Button
              size="sm"
              disabled={save.isPending || !center.trim() || !teacher.trim()}
              onClick={() => save.mutate(
                { center_name: center, teacher_name: teacher },
                { onSuccess: () => setSaved(true) },
              )}
            >
              저장
            </Button>
            {saved && <span role="status" className="text-xs text-success">저장했습니다</span>}
          </div>
        </>
      )}
    </Section>
  )
}

function HolidayStatus() {
  const status = useHolidayStatus()
  const refresh = useRefreshHolidays()
  return (
    <div className="mt-5 text-xs text-muted-foreground">
      <div className="flex flex-wrap items-center gap-2">
        <span>공휴일: {status.data ? `${status.data.year}년 ${status.data.count}일 등록` : status.isError ? '등록 정보를 불러오지 못했습니다' : '불러오는 중…'}</span>
        <Button size="sm" variant="ghost" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
          {refresh.isPending ? '받는 중…' : '지금 다시 받기'}
        </Button>
      </div>
      <ErrorText>{refresh.error?.message || refresh.data?.error || status.error?.message}</ErrorText>
      {refresh.data && !refresh.data.error && <p role="status">{refresh.data.count}일을 받았습니다.</p>}
    </div>
  )
}

function NumberCard() {
  const settings = useSettings()
  const save = useSaveSettings()
  const [scenes, setScenes] = useState('')
  const [samples, setSamples] = useState('')
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    if (settings.data) {
      setScenes(String(settings.data.observation_scenes))
      setSamples(String(settings.data.policy_samples))
    }
  }, [settings.data])

  const fields = [
    { label: '관찰일지 장면 수', hint: '아이마다 고르는 놀이 장면, 1~2개', value: scenes, set: setScenes, min: 1, max: 2 },
    { label: '정책 시험 표본 수', hint: '정책을 바꿀 때 지난 기록으로 시험할 기간 수, 1~5개', value: samples, set: setSamples, min: 1, max: 5 },
  ]
  const inRange = fields.every((f) => {
    const n = Number(f.value)
    return Number.isInteger(n) && n >= f.min && n <= f.max
  })

  return (
    <Section title="숫자 설정">
      <div className="grid gap-4">
        {fields.map((f) => (
          <div key={f.label} className="flex flex-wrap items-center gap-3 text-sm">
            <label className="grid flex-1 gap-0.5">
              <span className="font-medium">{f.label}</span>
              <span className="text-xs text-muted-foreground">{f.hint}</span>
            </label>
            <Input
              type="number"
              min={f.min}
              max={f.max}
              className="w-20"
              aria-label={f.label}
              value={f.value}
              onChange={(e) => {
                setSaved(false)
                f.set(e.target.value)
              }}
            />
          </div>
        ))}
      </div>
      <ErrorText>{save.error?.message}</ErrorText>
      <div className="mt-4 flex items-center gap-3">
        <Button
          size="sm"
          disabled={save.isPending || !inRange}
          onClick={() =>
            save.mutate(
              { observation_scenes: Number(scenes), policy_samples: Number(samples) },
              { onSuccess: () => setSaved(true) },
            )
          }
        >
          저장
        </Button>
        {saved && <span className="text-xs text-success">저장했습니다</span>}
      </div>
    </Section>
  )
}

function ExportDirRow() {
  const settings = useSettings()
  const save = useSaveSettings()
  const open = useOpenFolder()
  const [dir, setDir] = useState('')
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    if (settings.data) setDir(settings.data.export_dir)
  }, [settings.data])

  if (!settings.data) return null
  const ask = settings.data.export_ask
  return (
    <div className="mt-4 border-t border-border pt-4 text-sm">
      <div className="mb-4 flex items-center gap-3">
        <div className="grid flex-1 gap-0.5">
          <span className="font-medium">다운로드 전에 저장 위치 확인</span>
          <span id="export-ask-hint" className="text-xs text-muted-foreground">
            켜면 내보낼 때마다 저장할 위치를 고릅니다. 아래 기본 경로에는 저장되지 않습니다.
          </span>
        </div>
        <Switch
          label="다운로드 전에 저장 위치 확인"
          checked={ask}
          disabled={save.isPending}
          onChange={(v) => save.mutate({ export_ask: v })}
        />
      </div>
      <div className={cn(ask && 'pointer-events-none opacity-50')} aria-disabled={ask}>
      <label htmlFor="export-dir" className="grid gap-0.5">
        <span className="font-medium">한글 내보내기 경로</span>
        <span id="export-dir-hint" className="text-xs text-muted-foreground">
          보육 일지와 관찰 일지를 한글 파일(.hwpx)로 내보내 저장하는 폴더입니다. 전체 경로로 적습니다.
        </span>
      </label>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Input
          id="export-dir"
          aria-describedby="export-dir-hint"
          disabled={ask}
          className="min-w-64 flex-1 font-mono text-xs"
          value={dir}
          onChange={(e) => {
            setSaved(false)
            setDir(e.target.value)
          }}
        />
        <Button
          size="sm"
          disabled={ask || save.isPending || !dir.trim() || dir.trim() === settings.data.export_dir}
          onClick={() => save.mutate({ export_dir: dir }, { onSuccess: () => setSaved(true) })}
        >
          저장
        </Button>
        <Button size="sm" variant="outline" disabled={ask || open.isPending} onClick={() => open.mutate('hangul')}>
          폴더 열기
        </Button>
        {saved && <span role="status" className="text-xs text-success">저장했습니다</span>}
      </div>
      </div>
      <ErrorText>{save.error?.message || open.error?.message}</ErrorText>
    </div>
  )
}

function DataCard() {
  const info = useAdminInfo()
  const reindex = useReindex()
  const open = useOpenFolder()
  const [confirmReindex, setConfirmReindex] = useState(false)
  return (
    <Section title="자료">
      {info.isPending && <p className="text-sm text-muted-foreground">불러오는 중…</p>}
      {info.isError && <ErrorText>{info.error.message}</ErrorText>}
      {info.data && (
        <dl className="divide-y divide-border text-sm">
          <div className="flex items-baseline gap-4 pb-2">
            <dt className="w-28 shrink-0 text-muted-foreground">자료 폴더</dt>
            <dd className="min-w-0 break-all font-mono text-xs">{info.data.data_dir}</dd>
          </div>
          <div className="flex items-baseline gap-4 py-2">
            <dt className="w-28 shrink-0 text-muted-foreground">스키마 판</dt>
            <dd>{info.data.schema_version}</dd>
          </div>
          <div className="flex items-baseline gap-4 pt-2">
            <dt className="w-28 shrink-0 text-muted-foreground">문서 수</dt>
            <dd>{info.data.documents}</dd>
          </div>
        </dl>
      )}
      <ExportDirRow />
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-border pt-4">
        <Button size="sm" variant="outline" disabled={open.isPending} onClick={() => open.mutate('data')}>
          폴더 열기
        </Button>
        <Button size="sm" variant="outline" disabled={open.isPending} onClick={() => open.mutate('exports')}>
          내보낸 파일 폴더
        </Button>
        <ErrorText>{open.error?.message}</ErrorText>
        <Button size="sm" variant="outline" className="ml-auto" disabled={reindex.isPending} onClick={() => setConfirmReindex(true)}>
          {reindex.isPending ? '다시 만드는 중…' : '색인 다시 만들기'}
        </Button>
      </div>
      {(reindex.data || reindex.error) && (
        <div className="mt-2 text-right">
          {reindex.data && <span className="text-xs text-success">{reindex.data.indexed}개를 색인했습니다</span>}
          <ErrorText>{reindex.error?.message}</ErrorText>
        </div>
      )}
      <Dialog
        open={confirmReindex}
        onClose={() => setConfirmReindex(false)}
        title="색인을 다시 만들까요?"
        description="모든 문서의 검색 색인을 처음부터 다시 만듭니다. 문서 수가 많으면 시간이 걸릴 수 있습니다."
      >
        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={() => setConfirmReindex(false)}>취소</Button>
          <Button
            size="sm"
            onClick={() => {
              setConfirmReindex(false)
              reindex.mutate()
            }}
          >
            다시 만들기
          </Button>
        </div>
      </Dialog>
    </Section>
  )
}

type TagRow = { key: number; name: string; color: string }

function toRows(map: Record<string, string>): TagRow[] {
  return Object.entries(map).map(([name, color], i) => ({ key: i, name, color }))
}

function TagColorCard() {
  const settings = useSettings()
  const save = useSaveSettings()
  const [rows, setRows] = useState<TagRow[]>([])
  const [saved, setSaved] = useState(false)
  const [removing, setRemoving] = useState<TagRow | null>(null)
  const [merging, setMerging] = useState<{ from: string; to: string } | null>(null)
  const merge = useMergeTags()
  const usage = useTagUsage(merging?.from ?? null)
  const nextKey = useRef(1000)

  useEffect(() => {
    if (settings.data) setRows(toRows(settings.data.tag_colors))
  }, [settings.data])

  const edit = (key: number, p: Partial<TagRow>) => {
    setSaved(false)
    setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...p } : r)))
  }
  const nameError = (r: TagRow): string => {
    const n = r.name.trim()
    if (!n) return '이름을 적어 주세요'
    if (n.length > 30) return '30자 이하로 적어 주세요'
    if (/[\[\]\n\r]/.test(n)) return '[ ] 는 쓸 수 없습니다'
    if (rows.some((o) => o.key !== r.key && o.name.trim() === n)) return '같은 이름이 있습니다'
    return ''
  }
  const invalid = rows.some((r) => nameError(r) || !/^#[0-9A-Fa-f]{6}$/.test(r.color))
  const changed = settings.data
    ? JSON.stringify(rows.map((r) => [r.name.trim(), r.color.toUpperCase()])) !==
      JSON.stringify(Object.entries(settings.data.tag_colors).map(([n, c]) => [n, c.toUpperCase()]))
    : false

  const savedNames = settings.data ? Object.keys(settings.data.tag_colors) : []

  return (
    <Section title="태그 설정">
      {settings.isPending && <p className="text-sm text-muted-foreground">불러오는 중…</p>}
      {settings.isError && <ErrorText>{settings.error.message}</ErrorText>}
      {settings.data && (
        <>
          <p className="text-xs text-muted-foreground">
            태그별 색상을 저장합니다. 공개용 한글 예시는 그림책 놀이의 색을 제목에 사용합니다.
          </p>
          <ul className="mt-3 grid gap-2">
            {rows.map((r) => {
              const err = nameError(r)
              const valid = /^#[0-9A-Fa-f]{6}$/.test(r.color)
              return (
                <li key={r.key} className="grid gap-1">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <Input
                      aria-label="태그 이름"
                      aria-invalid={!!err}
                      className="w-48"
                      maxLength={40}
                      value={r.name}
                      onChange={(e) => edit(r.key, { name: e.target.value })}
                    />
                    <span
                      className="size-6 shrink-0 rounded border border-border"
                      style={{ backgroundColor: valid ? r.color : 'transparent' }}
                      aria-hidden
                    />
                    <input
                      type="color"
                      aria-label={`${r.name || '태그'} 색 고르기`}
                      className="h-8 w-10 cursor-pointer rounded border border-input bg-background p-0.5"
                      value={valid ? r.color.toLowerCase() : '#000000'}
                      onChange={(e) => edit(r.key, { color: e.target.value.toUpperCase() })}
                    />
                    <Input
                      aria-label={`${r.name || '태그'} 색 #RRGGBB`}
                      aria-invalid={!valid}
                      className="w-28 font-mono text-xs"
                      maxLength={7}
                      value={r.color}
                      onChange={(e) => edit(r.key, { color: e.target.value })}
                    />
                    <Popover
                      align="left"
                      panelClassName="min-w-[200px] p-1"
                      trigger={(props) => (
                        <Button
                          size="sm"
                          variant="outline"
                          {...props}
                          disabled={changed || invalid || merge.isPending || !settings.data?.tag_colors[r.name.trim()] || savedNames.length < 2}
                          title={changed ? '저장하지 않은 변경이 있습니다. 먼저 저장하세요' : '다른 태그로 합치기'}
                        >
                          통합
                        </Button>
                      )}
                    >
                      {(close) => (
                        <div className="grid" role="group" aria-label={`'${r.name}'을 통합할 태그`}>
                          <p className="px-2 py-1 text-xs text-muted-foreground">'{r.name}'을 합칠 태그</p>
                          {savedNames
                            .filter((n) => n !== r.name.trim())
                            .map((n) => (
                              <button
                                key={n}
                                type="button"
                                className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                                onClick={() => {
                                  close()
                                  merge.reset()
                                  setMerging({ from: r.name.trim(), to: n })
                                }}
                              >
                                <span
                                  className="size-3 shrink-0 rounded-full border border-border"
                                  style={{ backgroundColor: settings.data?.tag_colors[n] }}
                                  aria-hidden
                                />
                                {n}
                              </button>
                            ))}
                        </div>
                      )}
                    </Popover>
                    <Button size="sm" variant="outline" onClick={() => setRemoving(r)}>
                      지우기
                    </Button>
                  </div>
                  {err && <p className="text-xs text-destructive">{err}</p>}
                  {!valid && <p className="text-xs text-destructive">색은 #RRGGBB 형식으로 적어 주세요</p>}
                </li>
              )
            })}
            {rows.length === 0 && <li className="text-sm text-muted-foreground">등록된 태그가 없습니다. 모든 태그가 검정으로 나갑니다.</li>}
          </ul>
          {changed && savedNames.length >= 2 && (
            <p className="mt-2 text-xs text-muted-foreground">저장하지 않은 변경이 있으면 통합할 수 없습니다. 먼저 저장하세요.</p>
          )}
          <ErrorText>{save.error?.message}</ErrorText>
          <div className="mt-4 flex items-center gap-3">
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setSaved(false)
                setRows((rs) => [...rs, { key: nextKey.current++, name: '', color: '#000000' }])
              }}
            >
              태그 추가
            </Button>
            <Button
              size="sm"
              disabled={save.isPending || invalid || !changed}
              onClick={() =>
                save.mutate(
                  { tag_colors: Object.fromEntries(rows.map((r) => [r.name.trim(), r.color.toUpperCase()])) },
                  { onSuccess: () => setSaved(true) },
                )
              }
            >
              저장
            </Button>
            {saved && <span role="status" className="text-xs text-success">저장했습니다</span>}
          </div>
        </>
      )}
      <Dialog
        open={merging !== null}
        onClose={() => setMerging(null)}
        title="태그를 통합할까요?"
        description={
          merging
            ? usage.data
              ? `‘${merging.from}’를 ‘${merging.to}’로 통합할까요? 일지 ${usage.data.days}곳의 ‘${merging.from}’ 태그가 ‘${merging.to}’로 바뀌고 ‘${merging.from}’는 목록에서 빠집니다. 바뀐 일지는 버전 기록에 남습니다.`
              : `‘${merging.from}’ 태그가 쓰인 일지를 세는 중…`
            : undefined
        }
      >
        {usage.isError && <ErrorText>{usage.error.message}</ErrorText>}
        <ErrorText>{merge.error?.message}</ErrorText>
        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={() => setMerging(null)}>취소</Button>
          <Button
            size="sm"
            disabled={!usage.data || merge.isPending}
            onClick={() => merging && merge.mutate(merging, { onSuccess: () => setMerging(null) })}
          >
            통합
          </Button>
        </div>
      </Dialog>
      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title="태그를 지울까요?"
        description={`'${removing?.name}' 태그를 목록에서 지웁니다. 저장하면 이 태그는 검정으로 내보냅니다.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={() => setRemoving(null)}>취소</Button>
          <Button
            size="sm"
            onClick={() => {
              if (removing) {
                setSaved(false)
                setRows((rs) => rs.filter((r) => r.key !== removing.key))
              }
              setRemoving(null)
            }}
          >
            지우기
          </Button>
        </div>
      </Dialog>
    </Section>
  )
}
