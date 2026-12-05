import type { KeywordHit } from '../api/client'

const GROUPS: { status: KeywordHit['status']; title: string; hint: string; badge: string }[] = [
  { status: 'on_cv', title: 'No seu currículo', hint: 'escritas do jeito que a vaga escreve', badge: 'badge-success' },
  {
    status: 'in_facts',
    title: 'No seu perfil, mas fora deste currículo',
    hint: 'são verdade para você, mas os projetos escolhidos para este currículo não as mostram',
    badge: 'badge-warning',
  },
  {
    status: 'missing',
    title: 'Fora do seu perfil',
    hint: 'nunca entram no currículo; coloque no master.json só se puder defender numa entrevista',
    badge: 'badge-ghost',
  },
]

/** Which of the posting's keywords the CV covers, as an applicant tracking system (ATS) would see it. */
export default function KeywordReport({ keywords }: { keywords: KeywordHit[] }) {
  if (keywords.length === 0) return null
  const onCv = keywords.filter((k) => k.status === 'on_cv').length
  return (
    <section className="flex flex-col gap-2" aria-label="Palavras-chave ATS">
      <h3 className="font-semibold">
        Palavras-chave ATS: {onCv} de {keywords.length} no seu currículo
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
