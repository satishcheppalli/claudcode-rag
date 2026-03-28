import React, { useEffect, useState } from 'react'
import { getAdminHealth, type HealthResponse } from '../../api'
import { type ApiError } from '../../utils/errors'
import { useAuth } from '../../state/AuthContext'
import ErrorMessage from '../../components/ErrorMessage'
import AdminLayout from './AdminLayout'
import { RefreshCw, CheckCircle, XCircle, AlertTriangle } from 'lucide-react'

export default function AdminHealthPage() {
  const { adminAuth } = useAuth()
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)

  const fetchData = async () => {
    if (!adminAuth.token) return
    setLoading(true); setError(null)
    try { setHealth(await getAdminHealth(adminAuth.token)) }
    catch (err) { setError(err as ApiError) }
    finally { setLoading(false) }
  }

  useEffect(() => { fetchData() }, [adminAuth.token])

  const statusIcon = (status: string) => {
    if (status === 'healthy') return <CheckCircle className="w-5 h-5 text-green-500" />
    if (status === 'degraded') return <AlertTriangle className="w-5 h-5 text-amber-500" />
    return <XCircle className="w-5 h-5 text-red-500" />
  }

  const statusColor = (status: string) => {
    if (status === 'healthy') return 'bg-green-50 border-green-200'
    if (status === 'degraded') return 'bg-amber-50 border-amber-200'
    return 'bg-red-50 border-red-200'
  }

  return (
    <AdminLayout title="Health Check">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold text-gray-900">System Health</h2>
          {health && (
            <span className={`text-xs px-2 py-1 rounded-full font-medium ${
              health.status === 'healthy' ? 'bg-green-100 text-green-700' :
              health.status === 'degraded' ? 'bg-amber-100 text-amber-700' :
              'bg-red-100 text-red-700'}`}>
              {health.status.toUpperCase()}
            </span>
          )}
        </div>
        <button onClick={fetchData} className="btn-secondary inline-flex items-center gap-2 text-sm">
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>
      {error && <ErrorMessage error={error} onRetry={fetchData} className="mb-4" />}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {loading && !health ? (
          [1, 2, 3, 4, 5].map((i) => <div key={i} className="skeleton h-24 rounded-xl" />)
        ) : health?.services.map((svc) => (
          <div key={svc.name} className={`rounded-xl border p-4 ${statusColor(svc.status)}`}>
            <div className="flex items-center gap-3 mb-2">
              {statusIcon(svc.status)}
              <h3 className="font-medium text-gray-900">{svc.name}</h3>
            </div>
            <div className="text-sm text-gray-600">
              <p>Latency: {svc.latency_ms > 0 ? `${svc.latency_ms}ms` : '—'}</p>
              {svc.detail && <p className="text-xs text-gray-500 mt-1 truncate">{svc.detail}</p>}
            </div>
          </div>
        ))}
      </div>
    </AdminLayout>
  )
}
