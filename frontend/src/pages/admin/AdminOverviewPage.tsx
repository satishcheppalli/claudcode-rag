import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { BarChart3, FileText, Users, Search, RefreshCw, Clock } from 'lucide-react'
import { getAdminOverview, type AdminOverview } from '../../api'
import { type ApiError } from '../../utils/errors'
import { useAuth } from '../../state/AuthContext'
import ErrorMessage from '../../components/ErrorMessage'
import AdminLayout from './AdminLayout'

export default function AdminOverviewPage() {
  const { adminAuth } = useAuth()
  const [data, setData] = useState<AdminOverview | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(true)

  const fetch = async () => {
    if (!adminAuth.token) return
    setLoading(true)
    setError(null)
    try {
      const res = await getAdminOverview(adminAuth.token)
      setData(res)
    } catch (err) { setError(err as ApiError) }
    finally { setLoading(false) }
  }

  useEffect(() => { fetch() }, [adminAuth.token])

  return (
    <AdminLayout title="Overview">
      {error && <ErrorMessage error={error} onRetry={fetch} className="mb-4" />}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        {[
          { label: 'Teams', value: data?.total_teams ?? '—', icon: Users, color: 'text-blue-500' },
          { label: 'Documents', value: data?.total_documents ?? '—', icon: FileText, color: 'text-green-500' },
          { label: 'Total Queries', value: data?.total_queries ?? '—', icon: Search, color: 'text-purple-500' },
          { label: 'Active Users', value: data?.active_users ?? '—', icon: BarChart3, color: 'text-orange-500' },
        ].map((s) => (
          <div key={s.label} className="card flex items-center gap-4">
            <s.icon className={`w-8 h-8 ${s.color}`} />
            <div>
              <p className="text-2xl font-bold text-gray-900">{loading ? '—' : s.value}</p>
              <p className="text-xs text-gray-500">{s.label}</p>
            </div>
          </div>
        ))}
      </div>
      {data?.teams && (
        <div className="card">
          <h2 className="font-semibold text-gray-900 mb-4">Teams</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-gray-500 border-b">
                <th className="pb-2 font-medium">Team</th>
                <th className="pb-2 font-medium">Status</th>
                <th className="pb-2 font-medium">Docs</th>
                <th className="pb-2 font-medium">Queries</th>
                <th className="pb-2 font-medium">Active Users</th>
              </tr></thead>
              <tbody>
                {data.teams.map((t) => (
                  <tr key={t.slug} className="border-b border-gray-50 hover:bg-gray-50">
                    <td className="py-2 font-medium text-gray-900">{t.display_name}</td>
                    <td className="py-2">
                      <span className={`text-xs px-2 py-0.5 rounded-full ${t.enabled ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                        {t.enabled ? 'Active' : 'Disabled'}
                      </span>
                    </td>
                    <td className="py-2 text-gray-600">{t.document_count}</td>
                    <td className="py-2 text-gray-600">{t.total_queries}</td>
                    <td className="py-2 text-gray-600">{t.active_users}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </AdminLayout>
  )
}
