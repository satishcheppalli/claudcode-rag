import React, { useEffect, useState } from 'react'
import { getAuditLog, type AuditEntry } from '../../api'
import { type ApiError } from '../../utils/errors'
import { useAuth } from '../../state/AuthContext'
import ErrorMessage from '../../components/ErrorMessage'
import AdminLayout from './AdminLayout'
import { formatDate } from '../../utils/format'
import { CheckCircle, XCircle, RefreshCw } from 'lucide-react'

export default function AdminAuditPage() {
  const { adminAuth } = useAuth()
  const [entries, setEntries] = useState<AuditEntry[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)

  const fetchData = async () => {
    if (!adminAuth.token) return
    setLoading(true); setError(null)
    try {
      const res = await getAuditLog(adminAuth.token)
      setEntries(res.entries); setTotal(res.total)
    } catch (err) { setError(err as ApiError) }
    finally { setLoading(false) }
  }

  useEffect(() => { fetchData() }, [adminAuth.token])

  return (
    <AdminLayout title="Audit Log">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg font-semibold text-gray-900">Audit Log ({total})</h2>
        <button onClick={fetchData} className="btn-secondary inline-flex items-center gap-2 text-sm">
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>
      {error && <ErrorMessage error={error} onRetry={fetchData} className="mb-4" />}
      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-gray-500 border-b">
              <th className="pb-2 font-medium">Time</th>
              <th className="pb-2 font-medium">Action</th>
              <th className="pb-2 font-medium">Team</th>
              <th className="pb-2 font-medium">Detail</th>
              <th className="pb-2 font-medium">Status</th>
              <th className="pb-2 font-medium">IP</th>
            </tr>
          </thead>
          <tbody>
            {loading && !entries.length ? (
              <tr><td colSpan={6} className="py-8 text-center text-gray-400">Loading...</td></tr>
            ) : entries.length === 0 ? (
              <tr><td colSpan={6} className="py-8 text-center text-gray-400">No audit entries yet.</td></tr>
            ) : entries.map((e) => (
              <tr key={e.id} className="border-b border-gray-50 hover:bg-gray-50">
                <td className="py-2 text-gray-600 whitespace-nowrap">{formatDate(e.performed_at)}</td>
                <td className="py-2 font-medium text-gray-900">{e.action}</td>
                <td className="py-2 text-gray-600">{e.target_team}</td>
                <td className="py-2 text-gray-600 max-w-xs truncate">{e.detail}</td>
                <td className="py-2">{e.success ? <CheckCircle className="w-4 h-4 text-green-500" /> : <XCircle className="w-4 h-4 text-red-500" />}</td>
                <td className="py-2 text-gray-400 text-xs">{e.ip_address}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </AdminLayout>
  )
}
