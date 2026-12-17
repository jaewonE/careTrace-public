import { useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { ErrorText, Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { api, useRefreshPeople, type Child } from '@/lib/api'

export function NewChildDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="아이 등록" description="현재 반에 활성 아이로 들어갑니다.">
      <Form onClose={onClose} />
    </Dialog>
  )
}

function Form({ onClose }: { onClose: () => void }) {
  const refresh = useRefreshPeople()
  const [name, setName] = useState('')
  const [shortName, setShortName] = useState('')
  const [shortTouched, setShortTouched] = useState(false)
  const [sex, setSex] = useState('')
  const [birth, setBirth] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [error, setError] = useState('')
  const [created, setCreated] = useState(false)
  const seq = useRef(0)
  const createdRef = useRef(false)

  async function onName(v: string) {
    setName(v)
    if (shortTouched) return
    const mine = ++seq.current
    try {
      const r = await api.get<{ short_name: string }>(`/api/children/short-name?name=${encodeURIComponent(v)}`)
      if (mine === seq.current) setShortName(r.short_name)
    } catch {
      // 미리 보기만 실패한 것이라 무시한다
    }
  }

  const save = useMutation({
    mutationFn: async () => {
      const child = await api.post<Child>('/api/children', {
        name,
        short_name: shortName.trim() || null,
        sex: sex || null,
        birth_date: birth || null,
      })
      createdRef.current = true
      setCreated(true)
      await refresh()
      if (photo) {
        const fd = new FormData()
        fd.append('file', photo)
        await api.put(`/api/children/${child.id}/photo`, fd)
      }
    },
    onSuccess: async () => {
      await refresh()
      onClose()
    },
    onError: async (e: Error) => {
      await refresh()
      setError(createdRef.current ? `아이는 등록했지만 사진을 올리지 못했습니다. ${e.message}` : e.message)
    },
  })

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        setError('')
        save.mutate()
      }}
    >
      <Field label="이름">
        <Input value={name} onChange={(e) => onName(e.target.value)} placeholder="예: 예하늘" autoFocus required />
      </Field>
      <Field label="부르는 이름" hint="알림장·일지 글과 프롬프트에 쓰는 이름. 고치면 이름을 바꿔도 덮어쓰지 않습니다.">
        <Input
          value={shortName}
          onChange={(e) => {
            setShortName(e.target.value)
            setShortTouched(true)
          }}
        />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="성별">
          <select
            value={sex}
            onChange={(e) => setSex(e.target.value)}
            className="h-9 rounded-md border border-input bg-background px-2 text-sm"
          >
            <option value="">선택 안 함</option>
            <option value="여">여</option>
            <option value="남">남</option>
          </select>
        </Field>
        <Field label="생년월일 (선택)">
          <Input type="date" value={birth} onChange={(e) => setBirth(e.target.value)} />
        </Field>
      </div>
      <Field label="사진 (선택)" hint="jpg, png, webp · 5MB까지">
        <Input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
          className="h-auto py-1.5"
        />
      </Field>
      <ErrorText>{error}</ErrorText>
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose}>
          {created ? '닫기' : '취소'}
        </Button>
        {!created && (
          <Button type="submit" disabled={save.isPending || !name.trim()}>
            등록
          </Button>
        )}
      </div>
    </form>
  )
}
