import axios from 'axios'
import { parseApiError } from '../utils/errors'

const API_BASE = '/api'

// ── Types ────────────────────────────────────────────

export interface AuthRequest {
  password: string
}

export interface AuthResponse {
  token: string
  expires_in: number
  team: string
}

export interface AdminAuthResponse {
  token: string
  expires_in: number
}

export interface ChatMessage {
  role: string
  content: string
}

export interface ChatRequest {
  query: string
  user_name: string
  session_id: string
  history: ChatMessage[]
  image_data?: string
  image_type?: string
}

export interface Source {
  filename: string
  excerpt: string
  score: number
}

export interface ChatResponse {
  answer: string
  sources: Source[]
  followups: string[]
  show_sources: boolean
}

export interface FileInfo {
  filename: string
  size: number
  uploaded_at: string
  content_type: string
  index_status: string
  chunk_count: number
}

export interface FileListResponse {
  files: FileInfo[]
  total_count: number
  total_size: number
}

export interface UploadResult {
  filename: string
  status: string
  message: string
  chunk_count: number
}

export interface UploadResponse {
  results: UploadResult[]
  success_count: number
  error_count: number
}

export interface DeleteResult {
  filename: string
  status: string
  message: string
}

export interface DeleteResponse {
  results: DeleteResult[]
  success_count: number
  error_count: number
}

export interface TeamStats {
  total_documents: number
  total_chunks: number
  total_size: number
  active_users: number
  total_queries: number
}

export interface FeedbackRequest {
  session_id: string
  user_name: string
  question: string
  answer_excerpt: string
  rating: string
  comment?: string
}

export interface TopSearch {
  query: string
  normalised_query: string
  count: number
  is_trending: boolean
  is_suppressed: boolean
  topic: string
  team?: string
}

export interface TopSearchGroup {
  topic: string
  searches: TopSearch[]
}

export interface TopSearchesResponse {
  groups: TopSearchGroup[]
  total_shown: number
  limit: number
}

export interface PublicTeamInfo {
  slug: string
  display_name: string
  document_count: number
}

export interface TeamsListResponse {
  teams: PublicTeamInfo[]
}

export interface TeamConfig {
  welcome_message: string
  show_sources: boolean
  max_results: number
  top_searches_count: number
}

export interface FeaturesResponse {
  team: string
  config: TeamConfig
  supported_file_types: string[]
  max_file_size_mb: number
  conversation_history_turns: number
}

export interface TeamInfo {
  slug: string
  display_name: string
  enabled: boolean
  document_count: number
  total_size: number
  active_users: number
  total_queries: number
}

export interface AdminOverview {
  total_teams: number
  total_documents: number
  total_queries: number
  active_users: number
  teams: TeamInfo[]
}

export interface CreateTeamRequest {
  slug: string
  display_name: string
  password: string
  confirm_password: string
  welcome_message?: string
  show_sources?: boolean
  max_results?: number
  top_searches_count?: number
  enabled?: boolean
}

export interface UpdateTeamRequest {
  welcome_message?: string
  show_sources?: boolean
  max_results?: number
  top_searches_count?: number
  enabled?: boolean
}

export interface AuditEntry {
  id: string
  action: string
  target_team: string
  detail: string
  performed_at: string
  ip_address: string
  success: boolean
}

export interface AuditLogResponse {
  entries: AuditEntry[]
  total: number
}

export interface HealthService {
  name: string
  status: string
  latency_ms: number
  detail: string
}

export interface HealthResponse {
  status: string
  services: HealthService[]
  timestamp: string
}

export interface ReindexResponse {
  total_files: number
  success_count: number
  error_count: number
  errors: string[]
}

export interface TopQuestion {
  question: string
  count: number
  last_asked: string
}

export interface FeedbackEntry {
  id: string
  session_id: string
  user_name: string
  question: string
  answer_excerpt: string
  rating: string
  comment?: string
  created_at: string
  team: string
}

// ── Auth ─────────────────────────────────────────────

function authHeader(token: string) {
  return { Authorization: `Bearer ${token}` }
}

export async function adminLogin(password: string): Promise<AdminAuthResponse> {
  try {
    const res = await axios.post(`${API_BASE}/admin/auth`, { password }, { timeout: 10000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function teamLogin(team: string, password: string): Promise<AuthResponse> {
  try {
    const res = await axios.post(`${API_BASE}/${team}/auth`, { password }, { timeout: 10000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Teams ────────────────────────────────────────────

export async function getTeams(): Promise<TeamsListResponse> {
  try {
    const res = await axios.get(`${API_BASE}/teams`, { timeout: 10000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getFeatures(team: string): Promise<FeaturesResponse> {
  try {
    const res = await axios.get(`${API_BASE}/config/features/${team}`, { timeout: 10000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Chat ─────────────────────────────────────────────

export async function sendMessage(team: string, request: ChatRequest): Promise<ChatResponse> {
  try {
    const res = await axios.post(`${API_BASE}/${team}/chat`, request, { timeout: 60000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Files ────────────────────────────────────────────

export async function uploadFiles(team: string, files: File[], token: string): Promise<UploadResponse> {
  try {
    const formData = new FormData()
    files.forEach((f) => formData.append('files', f))
    const res = await axios.post(`${API_BASE}/${team}/upload`, formData, {
      timeout: 120000,
      headers: { ...authHeader(token), 'Content-Type': 'multipart/form-data' },
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getFiles(team: string, token: string): Promise<FileListResponse> {
  try {
    const res = await axios.get(`${API_BASE}/${team}/files`, {
      timeout: 15000,
      headers: authHeader(token),
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function deleteFiles(team: string, filenames: string[], token: string): Promise<DeleteResponse> {
  try {
    const res = await axios.delete(`${API_BASE}/${team}/delete`, {
      timeout: 30000,
      headers: authHeader(token),
      data: { filenames },
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Stats ────────────────────────────────────────────

export async function getTeamStats(team: string): Promise<TeamStats> {
  try {
    const res = await axios.get(`${API_BASE}/${team}/stats`, { timeout: 10000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Feedback ─────────────────────────────────────────

export async function submitFeedback(team: string, feedback: FeedbackRequest): Promise<void> {
  try {
    await axios.post(`${API_BASE}/${team}/feedback`, feedback, { timeout: 10000 })
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Top Searches ─────────────────────────────────────

export async function getTopSearches(team: string): Promise<TopSearchesResponse> {
  try {
    const res = await axios.get(`${API_BASE}/${team}/top-searches`, { timeout: 10000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getTopQuestions(team: string, token: string, days = 7, limit = 20): Promise<{ questions: TopQuestion[]; total: number }> {
  try {
    const res = await axios.get(`${API_BASE}/${team}/top-questions`, {
      timeout: 20000,
      headers: authHeader(token),
      params: { days, limit },
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function suppressQuery(team: string, normalisedQuery: string, suppress: boolean, token: string): Promise<void> {
  try {
    await axios.post(
      `${API_BASE}/${team}/suppress-query`,
      { normalised_query: normalisedQuery, suppress },
      { timeout: 10000, headers: authHeader(token) },
    )
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function updateTeamConfig(team: string, config: Partial<TeamConfig>, token: string): Promise<void> {
  try {
    await axios.patch(`${API_BASE}/${team}/config`, config, {
      timeout: 10000,
      headers: authHeader(token),
    })
  } catch (err) {
    throw parseApiError(err)
  }
}

// ── Admin ────────────────────────────────────────────

export async function getAdminOverview(token: string): Promise<AdminOverview> {
  try {
    const res = await axios.get(`${API_BASE}/admin/overview`, {
      timeout: 20000,
      headers: authHeader(token),
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getAdminTeams(token: string): Promise<{ teams: TeamInfo[] }> {
  try {
    const res = await axios.get(`${API_BASE}/admin/teams`, {
      timeout: 10000,
      headers: authHeader(token),
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function createTeam(data: CreateTeamRequest, token: string): Promise<{ slug: string }> {
  try {
    const res = await axios.post(`${API_BASE}/admin/teams`, data, {
      timeout: 30000,
      headers: authHeader(token),
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function updateTeam(slug: string, data: UpdateTeamRequest, token: string): Promise<void> {
  try {
    await axios.patch(`${API_BASE}/admin/teams/${slug}`, data, {
      timeout: 10000,
      headers: authHeader(token),
    })
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function renameTeam(slug: string, newSlug: string, newDisplayName: string, token: string): Promise<void> {
  try {
    await axios.post(
      `${API_BASE}/admin/teams/${slug}/rename`,
      { new_slug: newSlug, new_display_name: newDisplayName },
      { timeout: 60000, headers: authHeader(token) },
    )
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function resetTeamPassword(slug: string, newPassword: string, confirmPassword: string, token: string): Promise<void> {
  try {
    await axios.post(
      `${API_BASE}/admin/teams/${slug}/reset-password`,
      { new_password: newPassword, confirm_password: confirmPassword },
      { timeout: 10000, headers: authHeader(token) },
    )
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function invalidateSessions(slug: string, token: string): Promise<void> {
  try {
    await axios.post(`${API_BASE}/admin/teams/${slug}/invalidate-sessions`, {}, {
      timeout: 10000,
      headers: authHeader(token),
    })
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function reindexTeam(slug: string, token: string): Promise<ReindexResponse> {
  try {
    const res = await axios.post(`${API_BASE}/admin/teams/${slug}/reindex`, {}, {
      timeout: 300000,
      headers: authHeader(token),
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function adminSuppressQuery(slug: string, normalisedQuery: string, suppress: boolean, token: string): Promise<void> {
  try {
    await axios.post(
      `${API_BASE}/admin/teams/${slug}/suppress-query`,
      { normalised_query: normalisedQuery, suppress },
      { timeout: 10000, headers: authHeader(token) },
    )
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function deleteTeam(slug: string, token: string): Promise<void> {
  try {
    await axios.delete(`${API_BASE}/admin/teams/${slug}`, {
      timeout: 30000,
      headers: authHeader(token),
    })
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getAuditLog(token: string, limit = 100, offset = 0): Promise<AuditLogResponse> {
  try {
    const res = await axios.get(`${API_BASE}/admin/audit-log`, {
      timeout: 20000,
      headers: authHeader(token),
      params: { limit, offset },
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getAdminTopSearches(token: string, limit = 20): Promise<{ searches: TopSearch[]; total: number }> {
  try {
    const res = await axios.get(`${API_BASE}/admin/top-searches`, {
      timeout: 10000,
      headers: authHeader(token),
      params: { limit },
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function getAdminHealth(token: string): Promise<HealthResponse> {
  try {
    const res = await axios.get(`${API_BASE}/admin/health`, {
      timeout: 15000,
      headers: authHeader(token),
    })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}

export async function basicHealth(): Promise<{ status: string }> {
  try {
    const res = await axios.get(`${API_BASE}/health`, { timeout: 15000 })
    return res.data
  } catch (err) {
    throw parseApiError(err)
  }
}
