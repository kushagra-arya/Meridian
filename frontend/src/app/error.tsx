"use client"
export default function ErrorView({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="empty">
      <h1>Research view unavailable</h1>
      <p>The response could not be displayed. Check the API and refresh the snapshot.</p>
      <button className="control" onClick={reset}>
        Retry view
      </button>
      <a href="/" className="textlink">
        Return to overview
      </a>
    </main>
  )
}
