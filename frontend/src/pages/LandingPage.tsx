import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Database, FileText, Users } from 'lucide-react'
import { getTeams, type PublicTeamInfo } from '../api'
import { parseApiError, type ApiError } from '../utils/errors'
import ErrorMessage from '../components/ErrorMessage'
import SkeletonCard from '../components/SkeletonCard'

export default function LandingPage() {
  const navigate = useNavigate()
  const [teams, setTeams] = useState<PublicTeamInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)

  const fetchTeams = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getTeams()
      setTeams(data.teams)
    } catch (err) {
      setError(err as ApiError)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchTeams()
  }, [])

  return (
    <div className="min-h-screen bg-gradient-to-br from-primary-50 via-white to-blue-50">
      <div className="max-w-5xl mx-auto px-4 py-16">
        <div className="text-center mb-12">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-primary-100 rounded-2xl mb-6">
            <Database className="w-8 h-8 text-primary-600" />
          </div>
          <h1 className="text-4xl font-bold text-gray-900 mb-3">RAG Platform</h1>
          <p className="text-lg text-gray-600 max-w-2xl mx-auto">
            Ask questions about your team's documents and get AI-powered answers
            with source references.
          </p>
        </div>

        {error && (
          <div className="max-w-md mx-auto mb-8">
            <ErrorMessage
              error={{ ...error, message: "We couldn't load the team list right now. Please try again." }}
              onRetry={fetchTeams}
            />
          </div>
        )}

        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {[1, 2, 3].map((i) => (
              <SkeletonCard key={i} />
            ))}
          </div>
        ) : teams.length === 0 && !error ? (
          <div className="text-center py-12">
            <Users className="w-12 h-12 text-gray-300 mx-auto mb-4" />
            <p className="text-gray-500">No teams are configured. Contact your administrator.</p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {teams.map((team) => (
              <button
                key={team.slug}
                onClick={() => navigate(`/${team.slug}/welcome`)}
                className="card text-left hover:shadow-md hover:border-primary-200 transition-all duration-200 group"
              >
                <div className="flex items-center gap-3 mb-3">
                  <div className="w-10 h-10 bg-primary-100 rounded-lg flex items-center justify-center group-hover:bg-primary-200 transition-colors">
                    <FileText className="w-5 h-5 text-primary-600" />
                  </div>
                  <h2 className="text-lg font-semibold text-gray-900">{team.display_name}</h2>
                </div>
                <p className="text-sm text-gray-500">
                  {team.document_count} document{team.document_count !== 1 ? 's' : ''} available
                </p>
              </button>
            ))}
          </div>
        )}

        <div className="mt-12 text-center">
          <button
            onClick={() => navigate('/admin')}
            className="text-sm text-gray-400 hover:text-gray-600 transition-colors"
          >
            Admin access
          </button>
        </div>
      </div>
    </div>
  )
}
