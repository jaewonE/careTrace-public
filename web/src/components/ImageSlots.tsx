import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from 'react'
import { ImagePlus, Loader2, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

export interface SlotImage {
  id: number
  url: string
  original_name: string
}

const IMAGE_EXT = /\.(jpe?g|png|webp|gif)$/i

function hasFiles(e: { dataTransfer: DataTransfer | null }) {
  return Array.from(e.dataTransfer?.types ?? []).includes('Files')
}

/**
 * 가로 두 칸 이미지 영역. 이미지는 왼쪽부터 차고, 빈 칸은 업로드 영역이다(눌러서 고르기 · 끌어 놓기).
 * 파일을 화면 어디로든 끌고 들어오면 빈 칸이 강조되고, 칸 위에 올리면 더 진해진다.
 */
export function ImageSlots({
  images,
  max = 2,
  maxBytes,
  label,
  onUpload,
  onDelete,
  uploading,
  error,
}: {
  images: SlotImage[]
  max?: number
  maxBytes: number
  /** 접근성 이름 앞부분(예: "하나 관찰 일지") */
  label: string
  onUpload: (files: File[]) => Promise<unknown>
  onDelete: (id: number) => Promise<unknown>
  uploading?: boolean
  error?: string | null
}) {
  const left = Math.max(0, max - images.length)
  const [pageDrag, setPageDrag] = useState(false)
  const [overSlot, setOverSlot] = useState<number | null>(null)
  const [local, setLocal] = useState<string | null>(null)
  const [view, setView] = useState<SlotImage | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  // 화면 어디로든 파일을 끌고 들어오면 업로드 영역을 강조한다
  useEffect(() => {
    if (left === 0) return
    let depth = 0
    const enter = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return
      depth += 1
      setPageDrag(true)
    }
    const leave = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return
      depth = Math.max(0, depth - 1)
      if (depth === 0) setPageDrag(false)
    }
    const end = () => {
      depth = 0
      setPageDrag(false)
      setOverSlot(null)
    }
    window.addEventListener('dragenter', enter)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', end)
    window.addEventListener('dragend', end)
    return () => {
      window.removeEventListener('dragenter', enter)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', end)
      window.removeEventListener('dragend', end)
    }
  }, [left])

  async function take(list: FileList | File[] | null) {
    const files = Array.from(list ?? [])
    if (files.length === 0 || uploading) return
    setLocal(null)
    const ok: File[] = []
    const notes: string[] = []
    for (const f of files) {
      if (!f.type.startsWith('image/') && !IMAGE_EXT.test(f.name)) notes.push(`${f.name}: 이미지 파일이 아닙니다`)
      else if (f.size > maxBytes) notes.push(`${f.name}: ${Math.round(maxBytes / 1024 / 1024)}MB를 넘습니다`)
      else ok.push(f)
    }
    if (ok.length > left) notes.push(`남은 칸이 ${left}개라 앞의 ${left}장만 올립니다`)
    if (notes.length) setLocal(notes.join(' · '))
    const send = ok.slice(0, left)
    if (send.length === 0) return
    try {
      await onUpload(send)
    } catch {
      // 오류 글은 error로 받는다
    }
  }

  function drop(e: DragEvent) {
    e.preventDefault()
    setOverSlot(null)
    setPageDrag(false)
    void take(e.dataTransfer.files)
  }

  function key(e: KeyboardEvent) {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      fileRef.current?.click()
    }
  }

  const slots = Array.from({ length: max }, (_, i) => images[i] ?? null)
  const message = local ?? error

  return (
    <div className="mb-6">
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        multiple={left > 1}
        hidden
        tabIndex={-1}
        onChange={(e) => {
          void take(e.target.files)
          e.target.value = ''
        }}
      />
      <div className="grid grid-cols-2 gap-3">
        {slots.map((img, i) =>
          img ? (
            <div key={img.id} className="group relative aspect-[4/3] overflow-hidden rounded-md border border-border bg-muted">
              <button
                type="button"
                onClick={() => setView(img)}
                aria-label={`${label} 이미지 ${i + 1} 크게 보기`}
                className="block size-full focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset"
              >
                <img src={img.url} alt={img.original_name || `${label} 이미지 ${i + 1}`} className="size-full object-cover" />
              </button>
              <Button
                size="icon"
                variant="outline"
                aria-label={`${label} 이미지 ${i + 1} 삭제`}
                title="삭제"
                onClick={() => void onDelete(img.id).catch(() => {})}
                className={cn(
                  'absolute top-2 right-2 bg-background/90 opacity-0 transition-opacity',
                  'group-hover:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100',
                )}
              >
                <Trash2 className="size-4" />
              </Button>
            </div>
          ) : (
            <div
              key={`empty-${i}`}
              role="button"
              tabIndex={0}
              aria-disabled={uploading || undefined}
              aria-label={`${label} 이미지 추가`}
              onClick={() => !uploading && fileRef.current?.click()}
              onKeyDown={key}
              onDragEnter={(e) => hasFiles(e) && (e.preventDefault(), setOverSlot(i))}
              onDragOver={(e) => hasFiles(e) && (e.preventDefault(), setOverSlot(i))}
              onDragLeave={() => setOverSlot((o) => (o === i ? null : o))}
              onDrop={drop}
              className={cn(
                'flex aspect-[4/3] cursor-pointer flex-col items-center justify-center gap-2 rounded-md border border-dashed px-4 text-center text-[13px] leading-[19.5px] transition-colors',
                'focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                overSlot === i
                  ? 'border-solid border-foreground bg-accent text-foreground'
                  : pageDrag
                    ? 'border-foreground/60 bg-accent/50 text-foreground'
                    : 'border-input text-muted-foreground hover:bg-accent/40',
                uploading && 'cursor-progress opacity-70',
              )}
            >
              {uploading && i === images.length ? (
                <>
                  <Loader2 className="size-5 animate-spin" aria-hidden />
                  <span role="status">올리는 중…</span>
                </>
              ) : (
                <>
                  <ImagePlus className="size-5" aria-hidden />
                  <span>
                    {overSlot === i
                      ? '여기에 놓으면 올라갑니다'
                      : pageDrag
                        ? '여기로 끌어 놓으세요'
                        : `사진을 끌어 놓거나 눌러서 추가 (최대 ${max}장)`}
                  </span>
                </>
              )}
            </div>
          ),
        )}
      </div>
      {message && (
        <div className="mt-2">
          <ErrorText>{message}</ErrorText>
        </div>
      )}
      <Dialog open={!!view} onClose={() => setView(null)} title={view?.original_name || '이미지'} className="w-[56rem]">
        {view && <img src={view.url} alt={view.original_name} className="max-h-[70vh] w-full rounded-md object-contain" />}
        <div className="flex justify-end">
          <Button size="sm" variant="outline" onClick={() => setView(null)}>
            닫기
          </Button>
        </div>
      </Dialog>
    </div>
  )
}
