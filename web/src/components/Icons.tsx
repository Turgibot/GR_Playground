import type { SVGProps } from 'react'

function Svg(props: SVGProps<SVGSVGElement>) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    />
  )
}

export const HomeIcon = () => (
  <Svg>
    <path d="M3 10.5 12 3l9 7.5" />
    <path d="M5 9.5V21h14V9.5" />
  </Svg>
)

export const FlaskIcon = () => (
  <Svg>
    <path d="M9 3h6" />
    <path d="M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3" />
    <path d="M7.5 15h9" />
  </Svg>
)

export const ChartIcon = () => (
  <Svg>
    <path d="M4 20V4" />
    <path d="M4 20h16" />
    <rect x="7" y="11" width="3" height="6" />
    <rect x="12" y="7" width="3" height="10" />
    <rect x="17" y="13" width="3" height="4" />
  </Svg>
)

export const CompareIcon = () => (
  <Svg>
    <rect x="3" y="4" width="7" height="16" rx="1.5" />
    <rect x="14" y="4" width="7" height="16" rx="1.5" />
    <path d="M6.5 9v6M17.5 12v3" />
  </Svg>
)

export const ChevronIcon = ({ flipped }: { flipped?: boolean }) => (
  <Svg style={{ transform: flipped ? 'rotate(180deg)' : undefined }}>
    <path d="m15 6-6 6 6 6" />
  </Svg>
)

export const PlayIcon = () => (
  <Svg width="16" height="16">
    <path d="M7 4.5v15l12-7.5z" fill="currentColor" />
  </Svg>
)

export const StepIcon = () => (
  <Svg width="16" height="16">
    <path d="M5 4.5v15l10-7.5z" fill="currentColor" />
    <path d="M19 5v14" />
  </Svg>
)

export const ResetIcon = () => (
  <Svg width="16" height="16">
    <path d="M4 12a8 8 0 1 0 2.6-5.9" />
    <path d="M4 4v5h5" />
  </Svg>
)

export const StepBackIcon = () => (
  <Svg width="16" height="16">
    <path d="M19 4.5v15L9 12z" fill="currentColor" />
    <path d="M5 5v14" />
  </Svg>
)

export const ContinueIcon = () => (
  <Svg width="16" height="16">
    <path d="M4 4.5v15l8-7.5z" fill="currentColor" />
    <path d="M12 4.5v15l8-7.5z" fill="currentColor" />
  </Svg>
)

export const PauseIcon = () => (
  <Svg width="16" height="16">
    <path d="M8 5v14M16 5v14" strokeWidth="3" />
  </Svg>
)

export const StopIcon = () => (
  <Svg width="16" height="16">
    <rect x="6" y="6" width="12" height="12" rx="1.5" fill="currentColor" />
  </Svg>
)
