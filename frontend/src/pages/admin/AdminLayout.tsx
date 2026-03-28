import React, { useEffect, useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { BarChart3, Users, Shield, FileText, Activity, Clock, LogOut } from 'lucide-react'
import { useAuth } from '../../state/AuthContext'

interface AdminLayoutProps {
  title: string
  children: React.ReactNode
}

const navItems = [
  { path: '/admin/overview', label: 'Overview', icon: BarChart3 },
  { path: '/admin/teams', label: 'Teams', icon: Users },
  { path: '/admin/audit', label: 'Audit Log', icon: FileText },
  { path: '/admin/health', label: 'Health', icon: Activity },
]

export default function AdminLayout({ title, children }: AdminLayoutProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const { isAdminAuthenticated, clearAdminSession, getAdminTimeRemaining } = useAuth()
  const [timeLeft, setTimeLeft] = useState(0)

  useEffect(() => {
    if (!isAdminAuthenticated()) {
      clearAdminSession()
      navigate('/admin')
    }
  }, [isAdminAuthenticated, clearAdminSession, navigate])

  useEffect(() => {
    const interval = setInterval(() => {
      const remaining = getAdminTimeRemaining()
      setTimeLeft(remaining)
      if (remaining <= 0) {
        clearAdminSession()
        navigate('/admin')
      }
    }, 1000)
    return () => clearInterval(interval)
  }, [getAdminTimeRemaining, clearAdminSession, navigate])

  const formatTime = (seconds: number) => {
    const m = Math.floor(seconds / 60)
    const s = seconds % 60
    return `${m}:${s.toString().padStart(2, '0')}`
  }

  const isWarning = timeLeft < 600 // <10 min

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-gray-900 text-white px-4 py-3 flex items-center gap-4">
        <Shield className="w-6 h-6 text-primary-400" />
        <h1 className="font-semibold flex-1">Admin — {title}</h1>
        <div className={`flex items-center gap-1 text-xs ${isWarning ? 'text-amber-400' : 'text-gray-400'}`}>
          <Clock className="w-3.5 h-3.5" />
          {formatTime(timeLeft)}
        </div>
        <button onClick={() => { clearAdminSession(); navigate('/admin') }} className="text-gray-400 hover:text-white ml-2" title="Sign out">
          <LogOut className="w-5 h-5" />
        </button>
      </header>
      <div className="flex">
        <nav className="w-48 bg-white border-r border-gray-200 min-h-[calc(100vh-52px)] p-3">
          {navItems.map((item) => (
            <button key={item.path} onClick={() => navigate(item.path)}
              className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm mb-1 transition-colors ${
                location.pathname === item.path ? 'bg-primary-50 text-primary-700 font-medium' : 'text-gray-600 hover:bg-gray-50'}`}>
              <item.icon className="w-4 h-4" />
              {item.label}
            </button>
          ))}
        </nav>
        <main className="flex-1 p-6">{children}</main>
      </div>
    </div>
  )
}
