import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { SkillCount } from '../api/client'
import { useMarket, useMissingSkills, useSkills } from '../api/hooks'
import { modeLabel } from '../lib/labels'

const COLOR = 'var(--color-primary)' // the theme's primary colour
// Bars are drawn without the grow-in animation: the numbers show at once (and in screenshots).

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="card bg-base-100 shadow-sm">
      <div className="card-body">
        <h2 className="card-title text-base">{title}</h2>
        {children}
      </div>
    </div>
  )
}

type BarsProps = { data: { name: string; value: number }[]; horizontal?: boolean; labelWidth?: number }

function Bars({ data, horizontal = false, labelWidth = 110 }: BarsProps) {
  const height = horizontal ? Math.max(160, data.length * 24) : 220
  return (
    <ResponsiveContainer width="100%" height={height}>
      {horizontal ? (
        <BarChart data={data} layout="vertical" margin={{ left: 20 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis type="number" allowDecimals={false} />
          <YAxis type="category" dataKey="name" width={labelWidth} interval={0} tick={{ fontSize: 12 }} />
          <Tooltip />
          <Bar dataKey="value" name="total" fill={COLOR} isAnimationActive={false} />
        </BarChart>
      ) : (
        <BarChart data={data}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="name" interval={0} tick={{ fontSize: 12 }} />
          <YAxis allowDecimals={false} />
          <Tooltip />
          <Bar dataKey="value" name="total" fill={COLOR} isAnimationActive={false} />
        </BarChart>
      )}
    </ResponsiveContainer>
  )
}

const skills = (rows: SkillCount[] | undefined) => (rows ?? []).map((r) => ({ name: r.skill, value: r.count }))

export default function StatsPage() {
  const market = useMarket()
  const top = useSkills()
  const missing = useMissingSkills()

  if (market.isPending) return <span className="loading loading-dots" />
  if (market.isError) return <div className="alert alert-error">Não foi possível carregar as estatísticas: {market.error.message}</div>
  const m = market.data

  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">O mercado nas suas vagas</h1>
      <div className="stats stats-vertical md:stats-horizontal bg-base-100 shadow-sm">
        <div className="stat"><div className="stat-title">Vagas guardadas</div><div className="stat-value">{m.jobs}</div></div>
        <div className="stat"><div className="stat-title">Lidas pelo LLM</div><div className="stat-value">{m.read_by_llm}</div></div>
        <div className="stat"><div className="stat-title">Batem com suas regras</div><div className="stat-value text-success">{m.matches}</div></div>
        <div className="stat"><div className="stat-title">Júnior ou estágio</div><div className="stat-value">{Math.round(m.junior_share * 100)}%</div></div>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Habilidades mais pedidas"><Bars horizontal data={skills(top.data)} /></Card>
        <Card title="Habilidades pedidas que você ainda não lista"><Bars horizontal data={skills(missing.data)} /></Card>
        <Card title="Modelo de trabalho (% das vagas lidas pelo LLM)">
          <Bars data={Object.entries(m.mode_share).map(([name, v]) => ({ name: modeLabel(name), value: Math.round(v * 100) }))} />
        </Card>
        <Card title="Distância de casa">
          <Bars horizontal labelWidth={170} data={Object.entries(m.commute_bands).map(([name, value]) => ({ name, value }))} />
        </Card>
        <Card title="Vagas por semana">
          <Bars data={m.per_week.map((w) => ({ name: w.week.slice(5), value: w.count }))} />
        </Card>
      </div>
    </section>
  )
}
