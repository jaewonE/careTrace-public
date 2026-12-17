import type { ReactNode } from 'react'

export function Placeholder({
  title,
  params,
  children,
}: {
  title: string
  params?: string
  children?: ReactNode
}) {
  return (
    <div className="mx-auto max-w-[1152px] px-10 py-10">
      <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
      {params && <p className="mt-1 font-mono text-xs text-muted-foreground">{params}</p>}
      <p className="mt-3 text-sm text-muted-foreground">준비 중입니다.</p>
      {children}
    </div>
  )
}
