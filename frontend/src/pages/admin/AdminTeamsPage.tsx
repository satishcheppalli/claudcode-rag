import React, { useEffect, useState } from 'react'
import { Plus, Trash2, Loader2 } from 'lucide-react'
import {
  getAdminTeams, createTeam, updateTeam, deleteTeam, reindexTeam,
  type TeamInfo, type CreateTeamRequest,
} from '../../api'
import { type ApiError } from '../../utils/errors'
import { useAuth } from '../../state/AuthContext'
import { useToast } from '../../state/ToastContext'
import ErrorMessage from '../../components/ErrorMessage'
import AdminLayout from './AdminLayout'

export default function AdminTeamsPage() {
  const { adminAuth } = useAuth()
  const { showToast } = useToast()
  const [teams, setTeams] = useState<TeamInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [createForm, setCreateForm] = useState({ slug: '', display_name: '', password: '', confirm_password: '' })
  const [createError, setCreateError] = useState<ApiError | null>(null)
  const [createLoading, setCreateLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null)
  const [deleteSlugInput, setDeleteSlugInput] = useState('')

  const fetchTeams = async () => {
    if (!adminAuth.token) return
    setLoading(true); setError(null)
    try { const res = await getAdminTeams(adminAuth.token); setTeams(res.teams) }
    catch (err) { setError(err as ApiError) }
    finally { setLoading(false) }
  }

  useEffect(() => { fetchTeams() }, [adminAuth.token])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!adminAuth.token) return
    setCreateLoading(true); setCreateError(null)
    try {
      await createTeam(
        { ...createForm, show_sources: true, max_results: 5, top_searches_count: 5, enabled: true } as CreateTeamRequest,
        adminAuth.token,
      )
      showToast('success', `Team '${createForm.slug}' created.`)
      setShowCreate(false)
      setCreateForm({ slug: '', display_name: '', password: '', confirm_password: '' })
      fetchTeams()
    } catch (err) { setCreateError(err as ApiError) }
    finally { setCreateLoading(false) }
  }

  const handleDelete = async (slug: string) => {
    if (deleteSlugInput !== slug) { showToast('error', `Please type '${slug}' to confirm.`); return }
    if (!adminAuth.token) return
    setActionLoading(slug)
    try {
      await deleteTeam(slug, adminAuth.token)
      showToast('success', `Team '${slug}' deleted.`)
      setDeleteConfirm(null); setDeleteSlugInput('')
      fetchTeams()
    } catch (err) { showToast('error', (err as ApiError).message) }
    finally { setActionLoading(null) }
  }

  const handleToggle = async (slug: string, enabled: boolean) => {
    if (!adminAuth.token) return
    setActionLoading(slug)
    try {
      await updateTeam(slug, { enabled: !enabled }, adminAuth.token)
      showToast('success', `Team '${slug}' ${!enabled ? 'enabled' : 'disabled'}.`)
      fetchTeams()
    } catch (err) { showToast('error', (err as ApiError).message) }
    finally { setActionLoading(null) }
  }

  const handleReindex = async (slug: string) => {
    if (!adminAuth.token) return
    setActionLoading(slug)
    try {
      const res = await reindexTeam(slug, adminAuth.token)
      showToast('success', `Reindexed: ${res.success_count}/${res.total_files} files.`)
    } catch (err) { showToast('error', (err as ApiError).message) }
    finally { setActionLoading(null) }
  }

  return (
    <AdminLayout title="Teams">
      <div className="flex items-center justify-between mb-6">
        <h2 className="text-lg font-semibold text-gray-900">All Teams</h2>
        <button onClick={() => setShowCreate(true)} className="btn-primary inline-flex items-center gap-2">
          <Plus className="w-4 h-4" /> New Team
        </button>
      </div>
      {error && <ErrorMessage error={error} onRetry={fetchTeams} className="mb-4" />}

      {showCreate && (
        <div className="card mb-6">
          <h3 className="font-semibold text-gray-900 mb-4">Create Team</h3>
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Slug</label>
              <input value={createForm.slug} onChange={(e) => setCreateForm((p) => ({ ...p, slug: e.target.value }))} className="input-field" placeholder="finance" />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Display Name</label>
              <input value={createForm.display_name} onChange={(e) => setCreateForm((p) => ({ ...p, display_name: e.target.value }))} className="input-field" placeholder="Finance Team" />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Password</label>
              <input type="password" value={createForm.password} onChange={(e) => setCreateForm((p) => ({ ...p, password: e.target.value }))} className="input-field" />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Confirm Password</label>
              <input type="password" value={createForm.confirm_password} onChange={(e) => setCreateForm((p) => ({ ...p, confirm_password: e.target.value }))} className="input-field" />
            </div>
            {createError && <div className="sm:col-span-2"><ErrorMessage error={createError} /></div>}
            <div className="sm:col-span-2 flex gap-3 justify-end">
              <button type="button" onClick={() => setShowCreate(false)} className="btn-secondary">Cancel</button>
              <button type="submit" disabled={createLoading} className="btn-primary inline-flex items-center gap-2">
                {createLoading && <Loader2 className="w-4 h-4 animate-spin" />} Create
              </button>
            </div>
          </form>
        </div>
      )}

      {loading ? (
        <div className="space-y-2">{[1, 2, 3].map((i) => <div key={i} className="skeleton h-16 rounded-lg" />)}</div>
      ) : (
        <div className="space-y-3">
          {teams.map((t) => (
            <div key={t.slug} className="card flex items-center gap-4">
              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <h3 className="font-medium text-gray-900">{t.display_name}</h3>
                  <span className={`text-xs px-2 py-0.5 rounded-full ${t.enabled ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                    {t.enabled ? 'Active' : 'Disabled'}
                  </span>
                </div>
                <p className="text-xs text-gray-500 mt-1">
                  {t.slug} · {t.document_count} docs · {t.total_queries} queries · {t.active_users} active
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button onClick={() => handleToggle(t.slug, t.enabled)} disabled={actionLoading === t.slug} className="btn-secondary text-xs py-1 px-2">
                  {t.enabled ? 'Disable' : 'Enable'}
                </button>
                <button onClick={() => handleReindex(t.slug)} disabled={actionLoading === t.slug} className="btn-secondary text-xs py-1 px-2">
                  {actionLoading === t.slug ? <Loader2 className="w-3 h-3 animate-spin" /> : 'Reindex'}
                </button>
                <button onClick={() => setDeleteConfirm(t.slug)} className="btn-danger text-xs py-1 px-2">
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {deleteConfirm && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl p-6 w-full max-w-md shadow-2xl">
            <h3 className="font-semibold text-red-600 mb-2">Delete Team: {deleteConfirm}</h3>
            <p className="text-sm text-gray-600 mb-4">This will permanently delete all data. Type the team slug to confirm.</p>
            <input value={deleteSlugInput} onChange={(e) => setDeleteSlugInput(e.target.value)} placeholder={deleteConfirm} className="input-field mb-4" />
            {deleteSlugInput && deleteSlugInput !== deleteConfirm && (
              <p className="text-sm text-red-600 mb-2">The team name you entered does not match. Please type '{deleteConfirm}' exactly.</p>
            )}
            <div className="flex gap-3 justify-end">
              <button onClick={() => { setDeleteConfirm(null); setDeleteSlugInput('') }} className="btn-secondary">Cancel</button>
              <button onClick={() => handleDelete(deleteConfirm)} disabled={actionLoading === deleteConfirm || deleteSlugInput !== deleteConfirm}
                className="btn-danger inline-flex items-center gap-2">
                {actionLoading === deleteConfirm && <Loader2 className="w-4 h-4 animate-spin" />} Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </AdminLayout>
  )
}
