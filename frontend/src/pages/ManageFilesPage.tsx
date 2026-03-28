import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, FileText, Filter, Lock, Loader2, Plus, RefreshCw, Search,
  Trash2, Upload, X, HardDrive, Users, BarChart3,
} from 'lucide-react'
import {
  teamLogin, getFiles, uploadFiles, deleteFiles, getTeamStats, getTopSearches,
  getTopQuestions, suppressQuery,
  type FileInfo, type TeamStats, type TopSearchGroup, type UploadResult, type TopQuestion,
} from '../api'
import { type ApiError } from '../utils/errors'
import { useAuth } from '../state/AuthContext'
import { useToast } from '../state/ToastContext'
import ErrorMessage from '../components/ErrorMessage'
import ErrorBoundary from '../components/ErrorBoundary'
import { formatBytes, formatDate } from '../utils/format'

export default function ManageFilesPage() {
  const { team } = useParams<{ team: string }>()
  const navigate = useNavigate()
  const { auth, setTeamSession, clearTeamSession, isTeamAuthenticated } = useAuth()
  const { showToast } = useToast()

  // Auth state
  const [password, setPassword] = useState('')
  const [authError, setAuthError] = useState<ApiError | null>(null)
  const [authLoading, setAuthLoading] = useState(false)

  // Data state
  const [files, setFiles] = useState<FileInfo[]>([])
  const [stats, setStats] = useState<TeamStats | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedFiles, setSelectedFiles] = useState<Set<string>>(new Set())
  const [uploadResults, setUploadResults] = useState<UploadResult[]>([])
  const [uploading, setUploading] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [filesLoading, setFilesLoading] = useState(false)
  const [filesError, setFilesError] = useState<ApiError | null>(null)
  const [topSearches, setTopSearches] = useState<TopSearchGroup[]>([])
  const [topQuestions, setTopQuestions] = useState<TopQuestion[]>([])
  const fileInputRef = useRef<HTMLInputElement>(null)

  const isAuth = isTeamAuthenticated() && auth.team === team

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!password.trim()) return
    setAuthLoading(true)
    setAuthError(null)
    try {
      const res = await teamLogin(team!, password)
      setTeamSession(team!, res.token, res.expires_in)
      setPassword('')
    } catch (err) {
      setAuthError(err as ApiError)
    } finally {
      setAuthLoading(false)
    }
  }

  const fetchFiles = useCallback(async () => {
    if (!isAuth || !auth.token) return
    setFilesLoading(true)
    setFilesError(null)
    try {
      const data = await getFiles(team!, auth.token)
      setFiles(data.files)
    } catch (err) {
      const apiErr = err as ApiError
      if (apiErr.isAuthError) {
        clearTeamSession()
        setAuthError({ message: 'Your session has expired. Please enter your password again.', code: 'SessionExpired', isRetryable: false, isAuthError: true })
        return
      }
      setFilesError(apiErr)
    } finally {
      setFilesLoading(false)
    }
  }, [isAuth, auth.token, team, clearTeamSession])

  useEffect(() => {
    if (isAuth) {
      fetchFiles()
      getTeamStats(team!).then(setStats).catch(() => {})
      getTopSearches(team!).then((d) => setTopSearches(d.groups)).catch(() => {})
      if (auth.token) {
        getTopQuestions(team!, auth.token).then((d) => setTopQuestions(d.questions)).catch(() => {})
      }
    }
  }, [isAuth, team, auth.token, fetchFiles])

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files
    if (!fileList || !auth.token) return
    setUploading(true)
    setUploadResults([])
    try {
      const res = await uploadFiles(team!, Array.from(fileList), auth.token)
      setUploadResults(res.results)
      if (res.success_count > 0) {
        showToast('success', `${res.success_count} file(s) uploaded successfully.`)
      }
      if (res.error_count > 0) {
        showToast('warning', `${res.error_count} file(s) had issues. See details below.`)
      }
      fetchFiles()
    } catch (err) {
      const apiErr = err as ApiError
      if (apiErr.isAuthError) {
        clearTeamSession()
        setAuthError({ message: 'Your session has expired. Please enter your password again.', code: 'SessionExpired', isRetryable: false, isAuthError: true })
      } else {
        showToast('error', apiErr.message)
      }
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const handleDelete = async () => {
    if (selectedFiles.size === 0 || !auth.token) return
    setDeleting(true)
    try {
      const res = await deleteFiles(team!, Array.from(selectedFiles), auth.token)
      if (res.success_count === selectedFiles.size) {
        showToast('success', `${res.success_count} file(s) deleted.`)
      } else if (res.success_count > 0) {
        showToast('warning', `${res.success_count} deleted, ${res.error_count} failed. Please retry.`)
      } else {
        showToast('error', 'Could not delete files. Please try again.')
      }
      setSelectedFiles(new Set())
      fetchFiles()
    } catch (err) {
      const apiErr = err as ApiError
      if (apiErr.isAuthError) {
        clearTeamSession()
      } else {
        showToast('error', apiErr.message)
      }
    } finally {
      setDeleting(false)
    }
  }

  const handleSuppress = async (normQuery: string, suppress: boolean) => {
    if (!auth.token) return
    try {
      await suppressQuery(team!, normQuery, suppress, auth.token)
      showToast('success', suppress ? 'Query suppressed.' : 'Query unsuppressed.')
      getTopSearches(team!).then((d) => setTopSearches(d.groups)).catch(() => {})
    } catch (err) {
      showToast('error', 'Could not update. Try again.')
    }
  }

  const filteredFiles = files.filter((f) =>
    f.filename.toLowerCase().includes(searchQuery.toLowerCase())
  )

  const totalSize = files.reduce((acc, f) => acc + f.size, 0)

  const toggleFile = (filename: string) => {
    setSelectedFiles((prev) => {
      const next = new Set(prev)
      if (next.has(filename)) next.delete(filename)
      else next.add(filename)
      return next
    })
  }

  const statusBadge = (status: string) => {
    const colors: Record<string, string> = {
      indexed: 'bg-green-100 text-green-700',
      processing: 'bg-yellow-100 text-yellow-700',
      failed: 'bg-red-100 text-red-700',
    }
    return (
      <span className={`text-xs px-2 py-0.5 rounded-full ${colors[status] || 'bg-gray-100 text-gray-600'}`}>
        {status}
      </span>
    )
  }

  // Password gate
  if (!isAuth) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-primary-50 via-white to-blue-50 flex items-center justify-center p-4">
        <div className="w-full max-w-sm">
          <div className="text-center mb-6">
            <Lock className="w-10 h-10 text-primary-600 mx-auto mb-3" />
            <h1 className="text-xl font-bold text-gray-900">Manage Files</h1>
            <p className="text-sm text-gray-600 mt-1 capitalize">{team?.replace('-', ' ')}</p>
          </div>
          <div className="card">
            <form onSubmit={handleLogin}>
              <label className="block text-sm font-medium text-gray-700 mb-2">Upload Password</label>
              <input type="password" value={password} onChange={(e) => { setPassword(e.target.value); if (authError) setAuthError(null) }}
                placeholder="Enter password" className="input-field mb-3" autoFocus />
              {authError && <ErrorMessage error={authError} className="mb-3" />}
              <button type="submit" disabled={authLoading || !password.trim()} className="btn-primary w-full flex items-center justify-center gap-2">
                {authLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
                {authLoading ? 'Verifying...' : 'Sign In'}
              </button>
            </form>
          </div>
          <div className="mt-4 text-center">
            <button onClick={() => navigate(`/${team}/welcome`)} className="text-sm text-gray-400 hover:text-gray-600">
              Back to chat
            </button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-4 py-3 flex items-center gap-4">
        <button onClick={() => navigate(`/${team}/welcome`)} className="text-gray-500 hover:text-gray-700">
          <ArrowLeft className="w-5 h-5" />
        </button>
        <h1 className="font-semibold text-gray-900 capitalize flex-1">{team?.replace('-', ' ')} — Manage Files</h1>
      </header>

      <div className="max-w-5xl mx-auto px-4 py-6 space-y-6">
        {/* Stats */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="card flex items-center gap-3">
            <FileText className="w-8 h-8 text-primary-500" />
            <div>
              <p className="text-2xl font-bold text-gray-900">{files.length}</p>
              <p className="text-xs text-gray-500">Documents</p>
            </div>
          </div>
          <div className="card flex items-center gap-3">
            <HardDrive className="w-8 h-8 text-primary-500" />
            <div>
              <p className="text-2xl font-bold text-gray-900">{formatBytes(totalSize)}</p>
              <p className="text-xs text-gray-500">Total Size</p>
            </div>
          </div>
          <div className="card flex items-center gap-3">
            <Users className="w-8 h-8 text-primary-500" />
            <div>
              <p className="text-2xl font-bold text-gray-900">{stats?.active_users ?? '—'}</p>
              <p className="text-xs text-gray-500">Active Users</p>
            </div>
          </div>
        </div>

        {/* Upload */}
        <div className="card">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-gray-900">Upload Files</h2>
            <input type="file" ref={fileInputRef} onChange={handleUpload} multiple className="hidden"
              accept=".pdf,.docx,.doc,.pptx,.ppt,.jpg,.jpeg,.png,.gif,.bmp,.tiff,.svg" />
            <button onClick={() => fileInputRef.current?.click()} disabled={uploading} className="btn-primary inline-flex items-center gap-2">
              {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
              {uploading ? 'Uploading...' : 'Choose Files'}
            </button>
          </div>
          {uploadResults.length > 0 && (
            <div className="space-y-2">
              {uploadResults.map((r, i) => (
                <div key={i} className={`text-sm px-3 py-2 rounded-lg ${
                  r.status === 'success' ? 'bg-green-50 text-green-700' :
                  r.status === 'duplicate' ? 'bg-amber-50 text-amber-700' :
                  'bg-red-50 text-red-700'}`}>
                  <span className="font-medium">{r.filename}</span>: {r.message || r.status}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Files list */}
        <div className="card">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-gray-900">Files ({filteredFiles.length})</h2>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input type="text" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter files..." className="input-field pl-9 py-1.5 text-sm w-48" />
              </div>
              <button onClick={fetchFiles} className="btn-secondary p-2" title="Refresh">
                <RefreshCw className={`w-4 h-4 ${filesLoading ? 'animate-spin' : ''}`} />
              </button>
              {selectedFiles.size > 0 && (
                <button onClick={handleDelete} disabled={deleting} className="btn-danger inline-flex items-center gap-1.5 text-sm">
                  {deleting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
                  Delete ({selectedFiles.size})
                </button>
              )}
            </div>
          </div>
          {filesError && <ErrorMessage error={filesError} onRetry={fetchFiles} className="mb-4" />}
          {filesLoading && !files.length ? (
            <div className="space-y-2">{[1,2,3].map(i => <div key={i} className="skeleton h-12 w-full rounded-lg" />)}</div>
          ) : filteredFiles.length === 0 ? (
            <div className="text-center py-8 text-gray-400">
              <FileText className="w-10 h-10 mx-auto mb-2 opacity-50" />
              <p>{files.length === 0 ? 'No files uploaded yet.' : 'No files match your filter.'}</p>
            </div>
          ) : (
            <div className="divide-y divide-gray-100">
              {filteredFiles.map((f) => (
                <div key={f.filename} className="flex items-center gap-3 py-3 hover:bg-gray-50 px-2 rounded-lg">
                  <input type="checkbox" checked={selectedFiles.has(f.filename)}
                    onChange={() => toggleFile(f.filename)} className="rounded border-gray-300" />
                  <FileText className="w-5 h-5 text-gray-400 flex-shrink-0" />
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-gray-900 truncate">{f.filename}</p>
                    <p className="text-xs text-gray-500">{formatBytes(f.size)} · {formatDate(f.uploaded_at)} · {f.chunk_count} chunks</p>
                  </div>
                  {statusBadge(f.index_status)}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Top Questions */}
        {topQuestions.length > 0 && (
          <div className="card">
            <h2 className="font-semibold text-gray-900 mb-3">Top Questions (Last 7 days)</h2>
            <div className="space-y-2">
              {topQuestions.slice(0, 10).map((q, i) => (
                <div key={i} className="flex items-center justify-between text-sm py-1">
                  <span className="text-gray-700 truncate flex-1">{q.question}</span>
                  <span className="text-gray-400 text-xs ml-2">{q.count}x</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
