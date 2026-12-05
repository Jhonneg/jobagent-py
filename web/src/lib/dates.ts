/** Date and time in the browser's own time zone, in Portuguese, e.g. "5 de dez. de 2026, 08:03". */
export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'medium', timeStyle: 'short' })
}

/** The board's calendar date, e.g. "30/11/2026" (read as UTC: boards send midnight UTC). */
export function day(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR', { timeZone: 'UTC' })
}

/**
 * "publicada 30/11/2026 · encontrada 5 de dez. de 2026, 08:03". `publicada` is the board's date; `encontrada`
 * is when our daily scan first saw the job. When a board gives no date the pipeline uses the scan time as the
 * posted date too, so then only "encontrada" is shown (the same rule as the CLI's `date_label`).
 */
export function jobDates(job: { posted_at: string; first_seen: string }): string {
  const found = `encontrada ${dateTime(job.first_seen)}`
  return job.posted_at === job.first_seen ? found : `publicada ${day(job.posted_at)} · ${found}`
}
