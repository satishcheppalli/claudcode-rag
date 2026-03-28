import React from 'react'
import { AlertCircle, X, RefreshCw } from 'lucide-react'
import type { ApiError } from '../utils/errors'

interface ErrorMessageProps {
  error: ApiError | null
  onRetry?: () => void
  onDismiss?: () => void
  className?: string
}

export default function ErrorMessage({ error, onRetry, onDismiss, className = '' }: ErrorMessageProps) {
  if (!error) return null

  const isWarning = error.code === 'RateLimitError' || error.code === 'TimeoutError'
  const bgColor = isWarning ? 'bg-amber-50 border-amber-200' : 'bg-red-50 border-red-200'
  const textColor = isWarning ? 'text-amber-800' : 'text-red-800'
  const iconColor = isWarning ? 'text-amber-500' : 'text-red-500'

  return (
    <div className={`rounded-lg border p-4 ${bgColor} ${className} animate-fade-in`}>
      <div className="flex items-start gap-3">
        <AlertCircle className={`w-5 h-5 mt-0.5 flex-shrink-0 ${iconColor}`} />
        <div className="flex-1 min-w-0">
          <p className={`text-sm ${textColor}`}>{error.message}</p>
          {error.isRetryable && onRetry && (
            <button
              onClick={onRetry}
              className={`mt-2 inline-flex items-center gap-1.5 text-sm font-medium ${textColor} hover:underline`}
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Try again
            </button>
          )}
        </div>
        {onDismiss && (
          <button
            onClick={onDismiss}
            className={`flex-shrink-0 ${textColor} hover:opacity-70`}
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>
    </div>
  )
}
