# job-agent dashboard

React + TypeScript (Vite), Tailwind CSS + daisyUI (coffee theme), TanStack Query, React Router, Recharts.
It talks to the job-agent API (`jobagent serve` on http://127.0.0.1:8000). See the main README for the whole project.

```bash
npm install
npm run dev          # http://localhost:5173 (start `jobagent serve` first)
npm run gen:api      # regenerate src/api/schema.ts after an API change
npm test             # component tests (mocked API)
npm run typecheck && npm run lint
npm run test:smoke   # against a running API
```

`src/api/schema.ts` is generated from the API's OpenAPI schema: do not edit it by hand.
