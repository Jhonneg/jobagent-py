import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { expect, test } from 'vitest'
import type { Job } from '../api/client'
import { mockApi, renderPage } from '../test/utils'
import JobPage from './JobPage'

const ID = 'github:backend-br/vagas#12493'
const job: Job = {
  id: ID, source: 'backend-br/vagas', url: 'https://github.com/backend-br/vagas/issues/12493',
  title: 'Desenvolvedor Back-end Júnior', company: 'MKdigital', labels: [], posted_at: '2026-11-07T00:00:00Z',
  snippet: '', body: '', first_seen: '2026-12-02T00:00:00Z', state: 'new', application: null,
  extracted: { is_developer_role: true, company: 'MKdigital', remote_region: 'Brazil', city: null, mode: 'remote',
    seniority: 'junior', years_required: null, stack: ['python', 'java'], degree_required: true,
    english_level: 'unknown', contract: 'PJ', salary: null },
  verdict: { status: 'pass', reasons: [], flags: ['remote'], score: 63, commute: null, overlap: ['python'] },
}

test('prepare shows the cover note, highlights claim-check warnings and previews the CV sandboxed', async () => {
  const calls = mockApi({
    [`GET /jobs/${ID}`]: () => job,
    [`POST /jobs/${ID}/prepare`]: () => ({
      generated_at: '2026-12-02T12:00:00Z', lang: 'pt', used_llm: true, cover: 'Olá, equipe da MKdigital!',
      selection: {
        variant: 'backend', project_ids: [], skills: {}, matched_tech: [], posting_terms: { 'Node.js': 'NodeJS' },
        keywords: [
          { keyword: 'Node.js', term: 'NodeJS', kind: 'tech', status: 'on_cv' },
          { keyword: 'WebSockets', term: 'WebSockets', kind: 'tech', status: 'in_facts' },
          { keyword: 'Java', term: 'Java', kind: 'tech', status: 'missing' },
        ],
      },
      warnings: ['Menciona "java", que não está nos seus dados. Remova ou confirme.'],
    }),
  })
  renderPage(<Routes><Route path="/job" element={<JobPage />} /></Routes>, { route: `/job?id=${encodeURIComponent(ID)}` })

  expect(await screen.findByText(job.title)).toBeInTheDocument()
  expect(screen.getByText('Ainda sem rascunho', { exact: false })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Preparar candidatura' }))

  expect(await screen.findByText('Olá, equipe da MKdigital!')).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('"java", que não está nos seus dados')
  const report = screen.getByRole('region', { name: 'Palavras-chave ATS' })
  expect(report).toHaveTextContent('Palavras-chave ATS: 1 de 3 no seu currículo')
  expect(report).toHaveTextContent(/No seu currículo.*NodeJS.*No seu perfil, mas fora deste currículo.*WebSockets.*Fora do seu perfil.*Java/)
  const frame = screen.getByTitle('Prévia do currículo')
  expect(frame).toHaveAttribute('sandbox', '')
  expect(frame.getAttribute('src')).toContain('/cv')
  expect(calls.map((c) => `${c.method} ${c.path}`)).toContain(`POST /jobs/${ID}/prepare`)
})
