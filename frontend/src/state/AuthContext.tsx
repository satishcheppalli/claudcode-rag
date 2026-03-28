import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'

interface AuthState {
  team: string | null
  token: string | null
  expiresAt: number | null
  userName: string | null
  sessionId: string | null
}

interface AdminAuthState {
  token: string | null
  expiresAt: number | null
}

interface AuthContextValue {
  auth: AuthState
  adminAuth: AdminAuthState
  setTeamSession: (team: string, token: string, expiresIn: number) => void
  clearTeamSession: () => void
  setUserName: (name: string) => void
  setAdminSession: (token: string, expiresIn: number) => void
  clearAdminSession: () => void
  isTeamAuthenticated: () => boolean
  isAdminAuthenticated: () => boolean
  getTimeRemaining: () => number
  getAdminTimeRemaining: () => number
}

const AuthContext = createContext<AuthContextValue | null>(null)

function generateSessionId(): string {
  return crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36)
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [auth, setAuth] = useState<AuthState>(() => {
    try {
      const stored = sessionStorage.getItem('rag-auth')
      if (stored) {
        const parsed = JSON.parse(stored)
        if (parsed.expiresAt && Date.now() < parsed.expiresAt) return parsed
      }
    } catch {}
    return { team: null, token: null, expiresAt: null, userName: null, sessionId: null }
  })

  const [adminAuth, setAdminAuth] = useState<AdminAuthState>(() => {
    try {
      const stored = sessionStorage.getItem('rag-admin-auth')
      if (stored) {
        const parsed = JSON.parse(stored)
        if (parsed.expiresAt && Date.now() < parsed.expiresAt) return parsed
      }
    } catch {}
    return { token: null, expiresAt: null }
  })

  useEffect(() => {
    if (auth.token) {
      sessionStorage.setItem('rag-auth', JSON.stringify(auth))
    } else {
      sessionStorage.removeItem('rag-auth')
    }
  }, [auth])

  useEffect(() => {
    if (adminAuth.token) {
      sessionStorage.setItem('rag-admin-auth', JSON.stringify(adminAuth))
    } else {
      sessionStorage.removeItem('rag-admin-auth')
    }
  }, [adminAuth])

  const setTeamSession = useCallback((team: string, token: string, expiresIn: number) => {
    setAuth({
      team,
      token,
      expiresAt: Date.now() + expiresIn * 1000,
      userName: auth.userName,
      sessionId: auth.sessionId || generateSessionId(),
    })
  }, [auth.userName, auth.sessionId])

  const clearTeamSession = useCallback(() => {
    setAuth({ team: null, token: null, expiresAt: null, userName: null, sessionId: null })
    sessionStorage.removeItem('rag-auth')
  }, [])

  const setUserName = useCallback((name: string) => {
    setAuth((prev) => ({
      ...prev,
      userName: name,
      sessionId: prev.sessionId || generateSessionId(),
    }))
  }, [])

  const setAdminSession = useCallback((token: string, expiresIn: number) => {
    setAdminAuth({ token, expiresAt: Date.now() + expiresIn * 1000 })
  }, [])

  const clearAdminSession = useCallback(() => {
    setAdminAuth({ token: null, expiresAt: null })
    sessionStorage.removeItem('rag-admin-auth')
  }, [])

  const isTeamAuthenticated = useCallback(() => {
    return !!auth.token && !!auth.expiresAt && Date.now() < auth.expiresAt
  }, [auth.token, auth.expiresAt])

  const isAdminAuthenticated = useCallback(() => {
    return !!adminAuth.token && !!adminAuth.expiresAt && Date.now() < adminAuth.expiresAt
  }, [adminAuth.token, adminAuth.expiresAt])

  const getTimeRemaining = useCallback(() => {
    if (!auth.expiresAt) return 0
    return Math.max(0, Math.floor((auth.expiresAt - Date.now()) / 1000))
  }, [auth.expiresAt])

  const getAdminTimeRemaining = useCallback(() => {
    if (!adminAuth.expiresAt) return 0
    return Math.max(0, Math.floor((adminAuth.expiresAt - Date.now()) / 1000))
  }, [adminAuth.expiresAt])

  return (
    <AuthContext.Provider
      value={{
        auth,
        adminAuth,
        setTeamSession,
        clearTeamSession,
        setUserName,
        setAdminSession,
        clearAdminSession,
        isTeamAuthenticated,
        isAdminAuthenticated,
        getTimeRemaining,
        getAdminTimeRemaining,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
