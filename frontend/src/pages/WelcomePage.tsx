import React, { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowRight, MessageSquare, User } from 'lucide-react'
import { getFeatures, getTopSearches, type TopSearchGroup, type FeaturesResponse } from '../api'
import { useAuth } from '../state/AuthContext'
import ErrorBoundary from '../components/ErrorBoundary'
import TopSearchesPills from '../components/TopSearchesPills'

export default function WelcomePage() {
  const { team } = useParams<{ team: string }>()
  const navigate = useNavigate()
  const { auth, setUserName } = useAuth()
  const [name, setName] = useState(auth.userName || '')
  const [nameError, setNameError] = useState('')
  const [features, setFeatures] = useState<FeaturesResponse | null>(null)
  const [topSearches, setTopSearches] = useState<TopSearchGroup[]>([])
  const [topSearchesLoading, setTopSearchesLoading] = useState(true)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!team) return
    getFeatures(team).then(setFeatures).catch(() => {})
    setTopSearchesLoading(true)
    getTopSearches(team)
      .then((data) => setTopSearches(data.groups))
      .catch(() => {})
      .finally(() => setTopSearchesLoading(false))
  }, [team])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) {
      setNameError('Please enter your name to continue.')
      inputRef.current?.focus()
      return
    }
    if (name.length > 100) {
      setNameError('Please use 100 characters or fewer.')
      return
    }
    setNameError('')
    setUserName(name.trim())
    navigate(`/${team}/chat`)
  }

  const handlePillClick = (query: string) => {
    if (!name.trim()) {
      setNameError('Please enter your name to continue.')
      inputRef.current?.classList.add('animate-shake')
      setTimeout(() => inputRef.current?.classList.remove('animate-shake'), 500)
      inputRef.current?.focus()
      return
    }
    setUserName(name.trim())
    navigate(`/${team}/chat`, { state: { initialQuery: query } })
  }

  const welcomeMessage = features?.config.welcome_message || "Hello, I'm your AI assistant"

  return (
    <div className="min-h-screen bg-gradient-to-br from-primary-50 via-white to-blue-50 flex items-center justify-center p-4">
      <div className="w-full max-w-lg">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 bg-primary-100 rounded-2xl mb-4">
            <MessageSquare className="w-7 h-7 text-primary-600" />
          </div>
          <h1 className="text-2xl font-bold text-gray-900 mb-2">{welcomeMessage}</h1>
          <p className="text-gray-600">
            for <span className="font-medium capitalize">{team?.replace('-', ' ')}</span>
          </p>
        </div>

        <div className="card mb-6">
          <form onSubmit={handleSubmit}>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              <User className="w-4 h-4 inline mr-1.5" />
              What's your name?
            </label>
            <div className="flex gap-3">
              <input
                ref={inputRef}
                type="text"
                value={name}
                onChange={(e) => {
                  setName(e.target.value)
                  if (nameError) setNameError('')
                }}
                placeholder="Enter your name"
                className="input-field flex-1"
                autoFocus
              />
              <button type="submit" className="btn-primary inline-flex items-center gap-2">
                Start
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
            {nameError && (
              <p className="text-sm text-red-600 mt-2">{nameError}</p>
            )}
          </form>
        </div>

        <ErrorBoundary>
          <TopSearchesPills
            groups={topSearches}
            onPillClick={handlePillClick}
            loading={topSearchesLoading}
          />
        </ErrorBoundary>

        <div className="mt-6 text-center">
          <button
            onClick={() => navigate(`/${team}/managefiles`)}
            className="text-sm text-gray-400 hover:text-gray-600 transition-colors"
          >
            Manage files
          </button>
        </div>
      </div>
    </div>
  )
}
