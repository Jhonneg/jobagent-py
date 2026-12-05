/**
 * Portuguese names for the values the API sends in English (work mode, seniority, verdict, job state).
 * The API keeps English values because they are stored in the database and used as filters; only the
 * words on screen change. An unknown value is shown as it is.
 */
const MODE: Record<string, string> = { remote: 'remoto', hybrid: 'híbrido', onsite: 'presencial', unknown: 'não informado' }
const SENIORITY: Record<string, string> = {
  intern: 'estágio', junior: 'júnior', mid: 'pleno', senior: 'sênior', unknown: 'senioridade não informada',
}
const STATUS: Record<string, string> = { pass: 'aprovada', reject: 'reprovada' }

export const modeLabel = (mode: string) => MODE[mode] ?? mode
export const seniorityLabel = (level: string) => SENIORITY[level] ?? level
export const statusLabel = (status: string) => STATUS[status] ?? status
