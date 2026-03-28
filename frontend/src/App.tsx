import React from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from './state/AuthContext'
import { ToastProvider } from './state/ToastContext'
import ToastContainer from './components/Toast'
import ErrorBoundary from './components/ErrorBoundary'
import LandingPage from './pages/LandingPage'
import WelcomePage from './pages/WelcomePage'
import ChatPage from './pages/ChatPage'
import ManageFilesPage from './pages/ManageFilesPage'
import AdminLoginPage from './pages/admin/AdminLoginPage'
import AdminOverviewPage from './pages/admin/AdminOverviewPage'
import AdminTeamsPage from './pages/admin/AdminTeamsPage'
import AdminAuditPage from './pages/admin/AdminAuditPage'
import AdminHealthPage from './pages/admin/AdminHealthPage'

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <ErrorBoundary>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/admin" element={<AdminLoginPage />} />
              <Route path="/admin/overview" element={<AdminOverviewPage />} />
              <Route path="/admin/teams" element={<AdminTeamsPage />} />
              <Route path="/admin/audit" element={<AdminAuditPage />} />
              <Route path="/admin/health" element={<AdminHealthPage />} />
              <Route path="/:team/welcome" element={<WelcomePage />} />
              <Route path="/:team/chat" element={<ChatPage />} />
              <Route path="/:team/managefiles" element={<ManageFilesPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </ErrorBoundary>
          <ToastContainer />
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  )
}
