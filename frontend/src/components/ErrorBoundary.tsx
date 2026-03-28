import React, { Component, type ReactNode } from 'react'
import { AlertCircle, RefreshCw } from 'lucide-react'

interface Props {
  children: ReactNode
  fallbackMessage?: string
}

interface State {
  hasError: boolean
}

export default class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError(): State {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('ErrorBoundary caught:', error, info)
  }

  handleRefresh = () => {
    window.location.reload()
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex flex-col items-center justify-center p-8 text-center">
          <AlertCircle className="w-12 h-12 text-red-400 mb-4" />
          <h3 className="text-lg font-semibold text-gray-900 mb-2">
            {this.props.fallbackMessage || 'Something went wrong displaying this section.'}
          </h3>
          <p className="text-gray-600 mb-4">Please refresh the page.</p>
          <button onClick={this.handleRefresh} className="btn-primary inline-flex items-center gap-2">
            <RefreshCw className="w-4 h-4" />
            Refresh page
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
