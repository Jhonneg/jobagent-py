import { NavLink, Outlet } from 'react-router'
import { useHealth } from '../api/hooks'
import { dateTime } from '../lib/dates'

const links = [
  { to: '/', label: 'Compatíveis' },
  { to: '/saved', label: 'Salvas' },
  { to: '/rejected', label: 'Reprovadas' },
  { to: '/dismissed', label: 'Descartadas' },
  { to: '/stats', label: 'Estatísticas' },
  { to: '/chat', label: 'Chat' },
]

export default function Layout() {
  const health = useHealth()
  return (
    <div className="min-h-screen bg-base-200">
      <nav className="navbar bg-base-100 shadow-sm px-4 gap-2 flex-wrap">
        <span className="text-xl font-bold mr-4">job-agent</span>
        <ul className="menu menu-horizontal gap-1 p-0">
          {links.map((l) => (
            <li key={l.to}>
              <NavLink to={l.to} end className={({ isActive }) => (isActive ? 'menu-active' : '')}>
                {l.label}
              </NavLink>
            </li>
          ))}
        </ul>
        <span className="ml-auto text-sm opacity-70">
          {health.isError && <span className="text-error">API fora do ar: rode `jobagent serve`</span>}
          {health.data &&
            `${health.data.jobs} vagas · ${health.data.storage} · última busca ${
              health.data.last_run ? dateTime(health.data.last_run) : 'nunca'
            }`}
        </span>
      </nav>
      <main className="mx-auto max-w-6xl p-4">
        <Outlet />
      </main>
      <footer className="p-4 text-center text-xs opacity-60">
        Nada aqui é enviado: os rascunhos são para você ler, corrigir e enviar por conta própria.
      </footer>
    </div>
  )
}
