import { NavLink, Outlet } from 'react-router'
import { useHealth } from '../api/hooks'
import { dateTime } from '../lib/dates'

const links = [
  { to: '/', label: 'Matches' },
  { to: '/saved', label: 'Saved' },
  { to: '/rejected', label: 'Rejected' },
  { to: '/dismissed', label: 'Dismissed' },
  { to: '/stats', label: 'Stats' },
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
          {health.isError && <span className="text-error">API offline: run `jobagent serve`</span>}
          {health.data &&
            `${health.data.jobs} jobs · ${health.data.storage} · last scan ${
              health.data.last_run ? dateTime(health.data.last_run) : 'never'
            }`}
        </span>
      </nav>
      <main className="mx-auto max-w-6xl p-4">
        <Outlet />
      </main>
      <footer className="p-4 text-center text-xs opacity-60">
        Nothing here is ever sent: drafts are for you to read, fix and send yourself.
      </footer>
    </div>
  )
}
