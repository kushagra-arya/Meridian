export function Mark() {
  return (
    <svg width="34" height="34" viewBox="0 0 40 40" className="mark" aria-hidden="true">
      <g fill="none" transform="rotate(26 20 20)" stroke="currentColor" strokeWidth="1.9">
        <circle cx="20" cy="20" r="16.5" />
        <ellipse cx="20" cy="20" rx="9" ry="16.5" />
        <path d="M20 2v36M3.5 20h33M6.4 10.7q13.6 6 27.2 0M6.4 29.3q13.6-6 27.2 0" />
      </g>
      <circle cx="33.7" cy="10.6" r="3.7" fill="var(--signal)" stroke="var(--paper)" strokeWidth="1.4" />
    </svg>
  )
}
