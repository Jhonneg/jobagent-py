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
        <Route index element={<JobsPage title="Matches" query={{ status: 'pass', state: 'new' }} empty="No new matches. Run `jobagent run` to collect postings." />} />
        <Route path="rejected" element={<JobsPage title="Rejected" query={{ status: 'reject' }} empty="Nothing rejected." showReasons />} />
        <Route path="saved" element={<JobsPage title="Saved" query={{ status: 'all', state: 'saved' }} empty="Nothing saved yet." />} />
        <Route path="dismissed" element={<JobsPage title="Dismissed" query={{ status: 'all', state: 'dismissed' }} empty="Nothing dismissed." />} />
        {/* Job ids contain "/" and "#", so the id travels in the query string: /job?id=... */}
        <Route path="job" element={<JobPage />} />
        <Route path="stats" element={<StatsPage />} />
        <Route path="chat" element={<ChatPage />} />
      </Route>
    </Routes>
  )
}
