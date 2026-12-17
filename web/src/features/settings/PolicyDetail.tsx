import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle } from 'lucide-react'
import { AutoTextarea } from '@/components/AutoTextarea'
import { JobProgress } from '@/components/JobProgress'
import { useJob } from '@/components/useJob'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import {
  ApiError,
  useRetryJob,
  useRevision,
  useRevisionAction,
  useStartRevision,
  type Reflected,
  type RevisionData,
  type RevisionSample,
  type ReviewSample,
} from '@/lib/api'
import { dateTime } from '@/lib/date'
import { cn } from '@/lib/utils'
import { LineDiff, WordDiff } from './PolicyDiff'
import { DOC_NAME, KIND_NAME, RECOMMEND_TEXT, STATUS_TEXT, versionText } from './PolicyList'

const REFLECTED_TEXT: Record<Reflected, string> = { yes: '반영됨', partly: '일부 반영', no: '반영 안 됨', na: '해당 없음' }
const REFLECTED_CLASS: Record<Reflected, string> = {
  yes: 'bg-success/15 text-success',
  partly: 'bg-accent text-foreground',
  no: 'bg-destructive/10 text-destructive',
  na: 'bg-muted text-muted-foreground',
}
const FINAL = new Set(['done', 'failed', 'paused'])

export function PolicyDetail() {
  const id = Number(useParams().id)
  if (!Number.isInteger(id) || id <= 0) {
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <p className="text-sm">주소가 올바르지 않습니다.</p>
        <Link to="/settings/policy" className="mt-2 inline-block text-sm underline">
          정책 개정으로
        </Link>
      </div>
    )
  }
  return <Detail key={id} id={id} />
}

function Detail({ id }: { id: number }) {
  const q = useRevision(id)
  return (
    <div className="mx-auto max-w-[1344px] px-10 py-8">
      <Link to="/settings/policy" className="text-xs text-muted-foreground hover:text-foreground">
        ← 정책 개정
      </Link>
      {q.isPending && <p className="mt-4 text-sm text-muted-foreground">불러오는 중…</p>}
      {q.isError && <ErrorText>{q.error.message}</ErrorText>}
      {q.data && <Body data={q.data} refetch={() => q.refetch()} id={id} />}
    </div>
  )
}

function Body({ data, refetch, id }: { data: RevisionData; refetch: () => unknown; id: number }) {
  const navigate = useNavigate()
  const rev = data.revision
  const jobId = data.job?.id ?? rev.job_id ?? null
  const live = useJob(jobId)
  const job = live.job ?? data.job
  const retry = useRetryJob()
  const apply = useRevisionAction(id, 'apply')
  const discard = useRevisionAction(id, 'discard')
  const again = useStartRevision()
  const [confirmApply, setConfirmApply] = useState(false)
  const [side, setSide] = useState(false)
  const [moreOpen, setMoreOpen] = useState(false)
  const [more, setMore] = useState('')

  // 작업이 바뀔 때마다 개정 내용을 다시 받는다(시험 결과가 하나씩 채워진다)
  useEffect(() => {
    if (live.job) refetch()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live.job?.updated_at, live.job?.status])

  const jobFinal = !job || FINAL.has(job.status)
  const jobDone = !job || job.status === 'done'
  const problems = rev.problems ?? []
  const review = rev.review
  const samples = rev.samples ?? []
  const changed = rev.change !== false
  const reviewOf = (s: RevisionSample): ReviewSample | undefined =>
    review?.samples.find((r) => r.label === s.label) ?? review?.samples[samples.indexOf(s)]

  const canApply = rev.status === 'proposed' && !!rev.proposed && rev.change === true && problems.length === 0 && jobDone
  const applyError = apply.error
  const conflict = applyError instanceof ApiError && applyError.status === 409

  return (
    <>
      <header className="mt-2">
        <h1 className="text-xl font-semibold tracking-tight">
          {DOC_NAME[rev.doc]} · {KIND_NAME[rev.kind]}
        </h1>
        <p className="mt-1 text-xs text-muted-foreground">
          {STATUS_TEXT[rev.status]} · {dateTime(rev.created_at)}
          {rev.base_version !== undefined && ` · 기준 ${versionText(rev.base_version)}`}
          {rev.rebaseline && ' · 기준 다시 만듦'}
          {rev.parent_id ? (
            <>
              {' · '}
              <Link to={`/settings/policy/${rev.parent_id}`} className="underline">
                이전 제안
              </Link>
            </>
          ) : null}
        </p>
      </header>

      <Block title="의견">
        <p className="text-sm leading-relaxed whitespace-pre-wrap">{rev.request}</p>
      </Block>

      {job && (
        <div className="mt-6">
          <JobProgress
            job={job}
            retrying={retry.isPending}
            retryError={retry.error?.message}
            onRetry={() =>
              retry.mutate(job.id, {
                onSuccess: (j) => {
                  live.setJob(j)
                  live.reconnect()
                },
              })
            }
          />
        </div>
      )}

      {rev.explanation && (
        <Block title="설명">
          <p className="text-sm leading-relaxed whitespace-pre-wrap">{rev.explanation}</p>
        </Block>
      )}

      {problems.length > 0 && (
        <div role="alert" className="mt-6 rounded-lg border border-destructive/40 bg-destructive/5 p-4 text-sm">
          <p className="flex items-center gap-1.5 font-medium text-destructive">
            <AlertTriangle className="size-4" aria-hidden />
            제안에 문제가 있어 적용할 수 없습니다
          </p>
          <ul className="mt-2 list-disc pl-5">
            {problems.map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ul>
        </div>
      )}

      {rev.change === false && jobFinal && (
        <p className="mt-6 text-sm text-muted-foreground">바꿀 것이 없다고 보았습니다. 의견을 더해 다시 해 볼 수 있습니다.</p>
      )}

      {changed && rev.proposed != null && (
        <Block title="블록 바뀐 곳">
          <p className="mb-2 text-xs text-muted-foreground">
            <span className="text-diff-del">-</span> 지금 블록({versionText(data.current.version)}), <span className="text-diff-add">+</span> 제안
          </p>
          <LineDiff before={data.current.body} after={rev.proposed} />
        </Block>
      )}

      {changed && samples.length > 0 && (
        <section className="mt-8" aria-label="시험 결과">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-medium">지난 기록으로 시험</h2>
            <div className="inline-flex rounded-md border border-border p-0.5" role="group" aria-label="보기 방식">
              {[
                { v: false, t: '한 줄 보기' },
                { v: true, t: '좌우 보기' },
              ].map((o) => (
                <button
                  key={o.t}
                  type="button"
                  aria-pressed={side === o.v}
                  onClick={() => setSide(o.v)}
                  className={cn('rounded px-2.5 py-1 text-xs', side === o.v ? 'bg-accent font-medium' : 'text-muted-foreground')}
                >
                  {o.t}
                </button>
              ))}
            </div>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            <del className="text-diff-del">줄 그은 글</del>은 이전 글에만, <ins className="text-diff-add">밑줄 친 글</ins>은 새 글에만 있습니다.
            {rev.rebaseline ? ' 이전 글도 지금 블록으로 다시 만들었습니다.' : ' 낱말·순서가 조금 달라지는 것은 모델의 흔들림일 수 있습니다.'}
          </p>
          <div className="mt-3 grid gap-5">
            {samples.map((s, i) => (
              <SampleCard key={`${s.generation_id}-${i}`} sample={s} review={reviewOf(s)} side={side} />
            ))}
          </div>
        </section>
      )}
      {changed && samples.length === 0 && jobFinal && rev.proposed != null && (
        <p className="mt-6 text-sm text-muted-foreground">시험할 지난 기록이 없습니다. 시험 없이 적용할 수 있습니다.</p>
      )}

      {review && (
        <Block title="종합">
          <p className="text-sm leading-relaxed whitespace-pre-wrap">{review.summary}</p>
          <p className="mt-2 text-sm font-medium">{RECOMMEND_TEXT[review.recommend]}</p>
        </Block>
      )}

      {rev.status === 'proposed' && (
        <div className="mt-8 border-t border-border pt-5">
          <ErrorText>{conflict ? `${applyError.message}. 화면을 새로 고치고 다시 제안받으세요.` : applyError?.message}</ErrorText>
          <ErrorText>{discard.error?.message}</ErrorText>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button disabled={!canApply} onClick={() => setConfirmApply(true)}>
              적용
            </Button>
            <Button
              variant="outline"
              disabled={discard.isPending}
              onClick={() => discard.mutate(undefined, { onSuccess: () => refetch() })}
            >
              버리기
            </Button>
            <Button variant="outline" disabled={!jobFinal} onClick={() => setMoreOpen((v) => !v)} aria-expanded={moreOpen}>
              의견 더해 다시
            </Button>
          </div>
          {!canApply && jobFinal && (
            <p className="mt-2 text-xs text-muted-foreground">
              {rev.change === false ? '바꾼 것이 없어 적용할 수 없습니다.' : problems.length > 0 ? '문제를 고친 제안이 필요합니다.' : !rev.proposed ? '제안이 아직 없습니다.' : !jobDone ? '작업이 끝나지 않았습니다.' : ''}
            </p>
          )}
          {moreOpen && (
            <div className="mt-3 grid gap-2">
              <AutoTextarea
                value={more}
                onChange={(e) => setMore(e.target.value)}
                minRows={3}
                aria-label="더할 의견"
                placeholder="이 제안에 더할 의견을 적어 주세요."
              />
              <ErrorText>{again.error?.message}</ErrorText>
              <div>
                <Button
                  size="sm"
                  disabled={!more.trim() || again.isPending}
                  onClick={() =>
                    again.mutate(
                      { doc: rev.doc, kind: rev.kind, request: more.trim(), rebaseline: rev.rebaseline, parent_id: rev.id },
                      { onSuccess: (r) => navigate(`/settings/policy/${r.revision_id}`) },
                    )
                  }
                >
                  다시 시작
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
      {rev.status !== 'proposed' && (
        <p className="mt-8 border-t border-border pt-5 text-sm text-muted-foreground">
          이 제안은 {rev.status === 'applied' ? '적용했습니다.' : '버렸습니다.'}
        </p>
      )}

      <Dialog
        open={confirmApply}
        onClose={() => setConfirmApply(false)}
        title="이 블록을 적용할까요?"
        description="앞으로 만드는 글부터 새 블록을 씁니다. 이미 쓴 글은 바뀌지 않고, 지금 판은 기록에 남습니다."
      >
        <ErrorText>{applyError?.message}</ErrorText>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setConfirmApply(false)}>
            취소
          </Button>
          <Button
            disabled={apply.isPending}
            onClick={() =>
              apply.mutate(undefined, {
                onSuccess: () => {
                  setConfirmApply(false)
                  refetch()
                },
                onError: () => setConfirmApply(false),
              })
            }
          >
            적용
          </Button>
        </div>
      </Dialog>
    </>
  )
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-6">
      <h2 className="mb-2 text-sm font-medium">{title}</h2>
      {children}
    </section>
  )
}

function SampleCard({ sample, review, side }: { sample: RevisionSample; review?: ReviewSample; side: boolean }) {
  return (
    <article className="rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">{sample.label}</h3>
        {review && <span className={cn('rounded px-1.5 py-0.5 text-xs', REFLECTED_CLASS[review.reflected])}>{REFLECTED_TEXT[review.reflected]}</span>}
      </div>
      <div className="mt-3">
        {sample.error ? (
          <p className="text-sm text-destructive">실패: {sample.error}</p>
        ) : sample.after == null ? (
          <p className="text-sm text-muted-foreground">아직 만드는 중입니다.</p>
        ) : (
          <WordDiff before={sample.before} after={sample.after} side={side} />
        )}
      </div>
      {review && (
        <dl className="mt-3 grid gap-1.5 text-sm">
          {review.note && (
            <div>
              <dt className="inline text-xs text-muted-foreground">반영 </dt>
              <dd className="inline">{review.note}</dd>
            </div>
          )}
          {review.unintended && (
            <div>
              <dt className="inline text-xs font-medium text-destructive">의도하지 않은 변화 </dt>
              <dd className="inline">{review.unintended}</dd>
            </div>
          )}
          {review.noise && (
            <div>
              <dt className="inline text-xs text-muted-foreground">흔들림 </dt>
              <dd className="inline text-muted-foreground">{review.noise}</dd>
            </div>
          )}
        </dl>
      )}
    </article>
  )
}
