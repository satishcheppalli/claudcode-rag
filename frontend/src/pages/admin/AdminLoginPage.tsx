import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Lock, Loader2, Shield } from 'lucide-react'
import { adminLogin } from '../../api'
import { type ApiError } from '../../utils/errors'
import { useAuth } from '../../state/AuthContext'
import ErrorMessage from '../../components/ErrorMessage'

export default function AdminLoginPage() {
  const navigate = useNavigate()
  const { setAdminSession } = useAuth()
  const [password, setPassword] = useState('')
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!password.trim()) return
    setLoading(true)
    setError(null)
    try {
      const res = await adminLogin(password)
      setAdminSession(res.token, res.expires_in)
      navigate('/admin/overview')
    } catch (err) {
      setError(err as ApiError)
      setPassword('')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-gray-800 to-gray-900 flex items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="text-center mb-6">
          <Shield className="w-12 h-12 text-primary-400 mx-auto mb-3" />
          <h1 className="text-2xl font-bold text-white">Admin Access</h1>
          <p className="text-gray-400 text-sm mt-1">RAG Platform Administration</p>
        </div>
        <div className="bg-white rounded-xl shadow-2xl p-6">
          <form onSubmit={handleSubmit}>
            <label className="block text-sm font-medium text-gray-700 mb-2">Admin Password</label>
            <input type="password" value={password} onChange={(e) => { setPassword(e.target.value); if (error) setError(null) }}
              placeholder="Enter admin password" className="input-field mb-3" autoFocus />
            {error && <ErrorMessage error={error} className="mb-3" />}
            <button type="submit" disabled={loading || !password.trim()} className="btn-primary w-full flex items-center justify-center gap-2">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Lock className="w-4 h-4" />}
              {loading ? 'Verifying...' : 'Sign In'}
            </button>
          </form>
        </div>
        <div className="mt-4 text-center">
          <button onClick={() => navigate('/')} className="text-sm text-gray-500 hover:text-gray-300">Back to teams</button>
        </div>
      </div>
    </div>
  )
}
