import { Route, Routes } from 'react-router'
import Layout from './components/Layout'
import ChatPage from './pages/ChatPage'
import JobPage from './pages/JobPage'
import JobsPage from './pages/JobsPage'
import StatsPage from './pages/StatsPage'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<JobsPage title="Vagas compatíveis" query={{ status: 'pass', state: 'new' }} empty="Nenhuma vaga nova. Rode `jobagent run` para buscar vagas." />} />
        <Route path="rejected" element={<JobsPage title="Reprovadas" query={{ status: 'reject' }} empty="Nenhuma vaga reprovada." showReasons />} />
        <Route path="saved" element={<JobsPage title="Salvas" query={{ status: 'all', state: 'saved' }} empty="Nenhuma vaga salva ainda." />} />
        <Route path="dismissed" element={<JobsPage title="Descartadas" query={{ status: 'all', state: 'dismissed' }} empty="Nenhuma vaga descartada." />} />
        {/* Job ids contain "/" and "#", so the id travels in the query string: /job?id=... */}
        <Route path="job" element={<JobPage />} />
        <Route path="stats" element={<StatsPage />} />
        <Route path="chat" element={<ChatPage />} />
      </Route>
    </Routes>
  )
}
