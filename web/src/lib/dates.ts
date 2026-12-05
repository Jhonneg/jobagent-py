/** Date and time in the browser's own time zone, e.g. "5 Dec 2026, 08:03". */
export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
}

/**
 * "posted 2026-11-30 · found 5 Dec 2026, 08:03". `posted` is the board's date; `found` is when our daily
 * scan first saw the job. When a board gives no date the pipeline uses the scan time as the posted date
 * too, so then only "found" is shown (the same rule as the CLI's `date_label`).
 */
export function jobDates(job: { posted_at: string; first_seen: string }): string {
  const found = `found ${dateTime(job.first_seen)}`
  return job.posted_at === job.first_seen ? found : `posted ${job.posted_at.slice(0, 10)} · ${found}`
}
