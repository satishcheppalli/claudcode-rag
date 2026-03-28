import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, Copy, Check, ChevronDown, ChevronUp, Image as ImageIcon,
  Loader2, MessageSquare, Send, ThumbsDown, ThumbsUp, X, FileText, Users, Search,
} from 'lucide-react'
import { sendMessage, submitFeedback, getTeamStats, type ChatResponse, type Source, type TeamStats } from '../api'
import { type ApiError } from '../utils/errors'
import { useAuth } from '../state/AuthContext'
import { useToast } from '../state/ToastContext'
import ErrorBoundary from '../components/ErrorBoundary'
import ErrorMessage from '../components/ErrorMessage'
import MermaidRenderer from '../components/MermaidRenderer'

interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: Source[]
  followups?: string[]
  showSources?: boolean
  feedback?: 'up' | 'down' | null
  feedbackComment?: string
  imagePreview?: string
}

export default function ChatPage() {
  const { team } = useParams<{ team: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const { auth } = useAuth()
  const { showToast } = useToast()
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [stats, setStats] = useState<TeamStats | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [feedbackModal, setFeedbackModal] = useState<string | null>(null)
  const [feedbackComment, setFeedbackComment] = useState('')
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [imagePreview, setImagePreview] = useState<string | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const userName = auth.userName || 'there'
  const sessionId = auth.sessionId || ''

  useEffect(() => {
    if (!auth.userName) {
      navigate(`/${team}/welcome`)
      return
    }
    if (team) {
      getTeamStats(team).then(setStats).catch(() => {})
    }
  }, [team, auth.userName, navigate])

  useEffect(() => {
    const initialQuery = (location.state as any)?.initialQuery
    if (initialQuery && messages.length === 0) {
      handleSend(initialQuery)
      window.history.replaceState({}, document.title)
    }
  }, [location.state])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const handleSend = useCallback(async (overrideQuery?: string) => {
    const query = overrideQuery || input.trim()
    if (!query && !imageFile) return
    if (loading) return

    const userMsg: Message = {
      id: Math.random().toString(36).slice(2),
      role: 'user',
      content: query,
      imagePreview: imagePreview || undefined,
    }

    setMessages((prev) => [...prev, userMsg])
    setInput('')
    setError(null)
    setLoading(true)

    let imageData: string | undefined
    let imageType: string | undefined
    if (imageFile) {
      try {
        const buffer = await imageFile.arrayBuffer()
        imageData = btoa(String.fromCharCode(...new Uint8Array(buffer)))
        imageType = imageFile.type
      } catch { /* ignore */ }
    }
    setImageFile(null)
    setImagePreview(null)

    try {
      const history = messages.slice(-12).map((m) => ({ role: m.role, content: m.content }))
      const response = await sendMessage(team!, {
        query, user_name: userName, session_id: sessionId,
        history, image_data: imageData, image_type: imageType,
      })

      const assistantMsg: Message = {
        id: Math.random().toString(36).slice(2),
        role: 'assistant',
        content: response.answer,
        sources: response.sources,
        followups: response.followups,
        showSources: false,
        feedback: null,
      }
      setMessages((prev) => [...prev, assistantMsg])
    } catch (err) {
      const apiErr = err as ApiError
      if (apiErr.isAuthError) {
        showToast('warning', 'Your session has timed out. Redirecting...')
        setTimeout(() => navigate(`/${team}/welcome`), 3000)
      } else {
        setError(apiErr)
      }
    } finally {
      setLoading(false)
    }
  }, [input, imageFile, imagePreview, loading, messages, team, userName, sessionId, navigate, showToast])

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend() }
  }

  const handleCopy = (id: string, content: string) => {
    navigator.clipboard.writeText(content)
    setCopiedId(id)
    setTimeout(() => setCopiedId(null), 2000)
  }

  const handleFeedback = async (msgId: string, rating: 'up' | 'down') => {
    const msg = messages.find((m) => m.id === msgId)
    if (!msg) return
    if (rating === 'down') { setFeedbackModal(msgId); return }
    setMessages((prev) => prev.map((m) => (m.id === msgId ? { ...m, feedback: rating } : m)))
    try {
      const userMsg = messages[messages.indexOf(msg) - 1]
      await submitFeedback(team!, {
        session_id: sessionId, user_name: userName,
        question: userMsg?.content || '', answer_excerpt: msg.content.slice(0, 500), rating,
      })
    } catch { /* non-fatal */ }
  }

  const submitFeedbackWithComment = async () => {
    if (!feedbackModal) return
    const msg = messages.find((m) => m.id === feedbackModal)
    if (!msg) return
    setMessages((prev) => prev.map((m) => m.id === feedbackModal ? { ...m, feedback: 'down', feedbackComment } : m))
    setFeedbackModal(null)
    try {
      const idx = messages.findIndex((m) => m.id === feedbackModal)
      const userMsg = idx > 0 ? messages[idx - 1] : null
      await submitFeedback(team!, {
        session_id: sessionId, user_name: userName,
        question: userMsg?.content || '', answer_excerpt: msg.content.slice(0, 500),
        rating: 'down', comment: feedbackComment,
      })
    } catch { /* non-fatal */ }
    setFeedbackComment('')
  }

  const handleImageSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (file.size > 10 * 1024 * 1024) {
      showToast('error', 'This image is too large (max 10 MB). Please use a smaller image.')
      return
    }
    const validTypes = ['image/jpeg', 'image/png', 'image/gif', 'image/bmp', 'image/svg+xml']
    if (!validTypes.includes(file.type)) {
      showToast('error', 'This file type is not supported for images. Please use JPG, PNG, GIF, BMP, or SVG.')
      return
    }
    setImageFile(file)
    const reader = new FileReader()
    reader.onload = () => setImagePreview(reader.result as string)
    reader.readAsDataURL(file)
  }

  const toggleSources = (id: string) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, showSources: !m.showSources } : m)))
  }

  const renderContent = (content: string) => {
    const parts: React.ReactNode[] = []
    const mermaidRegex = /```mermaid\n([\s\S]*?)```/g
    let lastIndex = 0
    let match
    while ((match = mermaidRegex.exec(content)) !== null) {
      if (match.index > lastIndex) {
        parts.push(<div key={lastIndex} className="prose prose-sm max-w-none whitespace-pre-wrap">{content.slice(lastIndex, match.index)}</div>)
      }
      parts.push(<ErrorBoundary key={match.index}><MermaidRenderer chart={match[1]} /></ErrorBoundary>)
      lastIndex = match.index + match[0].length
    }
    if (lastIndex < content.length) {
      parts.push(<div key={lastIndex} className="prose prose-sm max-w-none whitespace-pre-wrap">{content.slice(lastIndex)}</div>)
    }
    return parts
  }

  return (
    <div className="flex flex-col h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-4 py-3 flex items-center gap-4">
        <button onClick={() => navigate(`/${team}/welcome`)} className="text-gray-500 hover:text-gray-700">
          <ArrowLeft className="w-5 h-5" />
        </button>
        <div className="flex-1">
          <h1 className="font-semibold text-gray-900 capitalize">{team?.replace('-', ' ')}</h1>
          <p className="text-xs text-gray-500">Chatting as {userName}</p>
        </div>
        {stats && (
          <div className="hidden md:flex items-center gap-4 text-xs text-gray-500">
            <span className="flex items-center gap-1"><FileText className="w-3.5 h-3.5" /> {stats.total_documents} docs</span>
            <span className="flex items-center gap-1"><Users className="w-3.5 h-3.5" /> {stats.active_users} active</span>
            <span className="flex items-center gap-1"><Search className="w-3.5 h-3.5" /> {stats.total_queries} queries</span>
          </div>
        )}
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="max-w-3xl mx-auto space-y-6">
          {messages.length === 0 && (
            <div className="text-center py-12 text-gray-400">
              <MessageSquare className="w-12 h-12 mx-auto mb-3 opacity-50" />
              <p>Ask me anything about your team's documents!</p>
            </div>
          )}
          {messages.map((msg) => (
            <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[80%] ${msg.role === 'user'
                ? 'bg-primary-600 text-white rounded-2xl rounded-br-sm px-4 py-3'
                : 'bg-white border border-gray-200 rounded-2xl rounded-bl-sm px-4 py-3 shadow-sm'}`}>
                {msg.imagePreview && <img src={msg.imagePreview} alt="Attached" className="max-w-[200px] rounded-lg mb-2" />}
                {msg.role === 'assistant' ? renderContent(msg.content) : <p className="whitespace-pre-wrap">{msg.content}</p>}
                {msg.role === 'assistant' && msg.sources && msg.sources.length > 0 && (
                  <div className="mt-3 pt-3 border-t border-gray-100">
                    <button onClick={() => toggleSources(msg.id)} className="flex items-center gap-1 text-xs text-gray-500 hover:text-gray-700">
                      {msg.showSources ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      {msg.sources.length} source{msg.sources.length !== 1 ? 's' : ''}
                    </button>
                    {msg.showSources && (
                      <div className="mt-2 space-y-2">
                        {msg.sources.map((s, i) => (
                          <div key={i} className="text-xs bg-gray-50 rounded-lg p-2">
                            <p className="font-medium text-gray-700">{s.filename}</p>
                            <p className="text-gray-500 mt-1 line-clamp-2">{s.excerpt}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {msg.role === 'assistant' && (
                  <div className="mt-3 flex items-center gap-2">
                    <button onClick={() => handleCopy(msg.id, msg.content)} className="p-1 text-gray-400 hover:text-gray-600 rounded" title="Copy">
                      {copiedId === msg.id ? <Check className="w-4 h-4 text-green-500" /> : <Copy className="w-4 h-4" />}
                    </button>
                    <button onClick={() => handleFeedback(msg.id, 'up')} className={`p-1 rounded ${msg.feedback === 'up' ? 'text-green-500' : 'text-gray-400 hover:text-gray-600'}`}>
                      <ThumbsUp className="w-4 h-4" />
                    </button>
                    <button onClick={() => handleFeedback(msg.id, 'down')} className={`p-1 rounded ${msg.feedback === 'down' ? 'text-red-500' : 'text-gray-400 hover:text-gray-600'}`}>
                      <ThumbsDown className="w-4 h-4" />
                    </button>
                  </div>
                )}
                {msg.role === 'assistant' && msg.followups && msg.followups.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {msg.followups.map((q, i) => (
                      <button key={i} onClick={() => handleSend(q)} className="text-xs bg-primary-50 text-primary-700 px-3 py-1.5 rounded-full hover:bg-primary-100 transition-colors border border-primary-100">
                        {q}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          {loading && (
            <div className="flex justify-start">
              <div className="bg-white border border-gray-200 rounded-2xl rounded-bl-sm px-4 py-3 shadow-sm">
                <div className="flex items-center gap-2 text-gray-500">
                  <Loader2 className="w-4 h-4 animate-spin" /><span className="text-sm">Thinking...</span>
                </div>
              </div>
            </div>
          )}
          {error && <ErrorMessage error={error} onRetry={() => { const last = messages.filter(m => m.role === 'user').pop(); if (last) handleSend(last.content) }} />}
          <div ref={messagesEndRef} />
        </div>
      </div>

      <div className="bg-white border-t border-gray-200 px-4 py-3">
        <div className="max-w-3xl mx-auto">
          {imagePreview && (
            <div className="mb-2 relative inline-block">
              <img src={imagePreview} alt="Attached" className="h-16 rounded-lg border" />
              <button onClick={() => { setImageFile(null); setImagePreview(null) }} className="absolute -top-2 -right-2 bg-red-500 text-white rounded-full p-0.5">
                <X className="w-3 h-3" />
              </button>
            </div>
          )}
          <div className="flex items-end gap-2">
            <input type="file" ref={fileInputRef} onChange={handleImageSelect} accept="image/jpeg,image/png,image/gif,image/bmp,image/svg+xml" className="hidden" />
            <button onClick={() => fileInputRef.current?.click()} className="p-2 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100" title="Attach image">
              <ImageIcon className="w-5 h-5" />
            </button>
            <textarea ref={inputRef} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={handleKeyDown}
              placeholder="Ask a question..." rows={1} className="input-field flex-1 resize-none max-h-32" disabled={loading} />
            <button onClick={() => handleSend()} disabled={loading || (!input.trim() && !imageFile)} className="btn-primary p-2">
              <Send className="w-5 h-5" />
            </button>
          </div>
        </div>
      </div>

      {feedbackModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl p-6 w-full max-w-md shadow-2xl">
            <h3 className="font-semibold text-gray-900 mb-2">What could be improved?</h3>
            <textarea value={feedbackComment} onChange={(e) => setFeedbackComment(e.target.value)}
              placeholder="Optional feedback..." rows={3} className="input-field mb-4" autoFocus />
            <div className="flex gap-3 justify-end">
              <button onClick={() => { setFeedbackModal(null); setFeedbackComment('') }} className="btn-secondary">Cancel</button>
              <button onClick={submitFeedbackWithComment} className="btn-primary">Submit</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
