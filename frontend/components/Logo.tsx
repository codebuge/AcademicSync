import { useId } from 'react'

/** An "A" whose crossbar is a rising GPA curve, shaped like an "S". Same drawing as app/icon.svg. */
export function Logo({ size = 24 }: { size?: number }) {
  const gap = useId()
  const curve = 'M26 43C40 43 38 21 56 20'
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" strokeWidth="8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <mask id={gap} maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">
        <path fill="#fff" d="M0 0h64v64H0z" />
        <path d={curve} stroke="#000" strokeWidth="14" />
      </mask>
      <path mask={`url(#${gap})`} stroke="#fff" d="M8 56 28 8 48 56" />
      <path stroke="#34d399" d={curve} />
    </svg>
  )
}
