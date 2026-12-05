import type { KeywordHit } from '../api/client'

const GROUPS: { status: KeywordHit['status']; title: string; hint: string; badge: string }[] = [
  { status: 'on_cv', title: 'On your CV', hint: 'written the way the posting writes them', badge: 'badge-success' },
  {
    status: 'in_facts',
    title: 'In your profile, not on this CV',
    hint: 'true for you, but the projects chosen for this CV do not show them',
    badge: 'badge-warning',
  },
  {
    status: 'missing',
    title: 'Not in your profile',
    hint: 'never added to the CV; add them to master.json only if you can defend them in an interview',
    badge: 'badge-ghost',
  },
]

/** Which of the posting's keywords the CV covers, as an applicant tracking system (ATS) would see it. */
export default function KeywordReport({ keywords }: { keywords: KeywordHit[] }) {
  if (keywords.length === 0) return null
  const onCv = keywords.filter((k) => k.status === 'on_cv').length
  return (
    <section className="flex flex-col gap-2" aria-label="ATS keywords">
      <h3 className="font-semibold">
        ATS keywords: {onCv} of {keywords.length} on your CV
      </h3>
      {GROUPS.map((g) => {
        const hits = keywords.filter((k) => k.status === g.status)
        if (hits.length === 0) return null
        return (
          <div key={g.status}>
            <div className="text-sm">
              <span className="font-medium">{g.title}</span> <span className="opacity-60">({g.hint})</span>
            </div>
            <div className="mt-1 flex flex-wrap gap-1">
              {hits.map((k) => (
                <span key={k.keyword} className={`badge badge-sm ${g.badge}`} title={k.keyword}>
                  {k.term}
                </span>
              ))}
            </div>
          </div>
        )
      })}
    </section>
  )
}
