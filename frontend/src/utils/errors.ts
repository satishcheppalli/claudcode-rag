import axios from 'axios'

export interface ApiError {
  message: string
  code: string
  isRetryable: boolean
  isAuthError: boolean
}

export function parseApiError(err: unknown): ApiError {
  if (axios.isAxiosError(err)) {
    if (!err.response) {
      if (err.code === 'ECONNABORTED') {
        return {
          message: 'The request took too long. Please try again.',
          code: 'TimeoutError',
          isRetryable: true,
          isAuthError: false,
        }
      }
      return {
        message:
          "We're having trouble connecting. Please check your internet connection and try again.",
        code: 'NetworkError',
        isRetryable: true,
        isAuthError: false,
      }
    }
    const status = err.response.status
    const backendMessage = err.response.data?.message

    if (status === 401) {
      return {
        message: backendMessage || 'Your session has expired. Please log in again.',
        code: err.response.data?.code || 'AuthError',
        isRetryable: false,
        isAuthError: true,
      }
    }
    if (status === 403) {
      return {
        message: backendMessage || "You don't have permission to do that.",
        code: 'ForbiddenError',
        isRetryable: false,
        isAuthError: false,
      }
    }
    if (status === 404) {
      return {
        message: backendMessage || 'The requested resource could not be found.',
        code: 'NotFoundError',
        isRetryable: false,
        isAuthError: false,
      }
    }
    if (status === 409) {
      return {
        message: backendMessage || 'This item already exists.',
        code: 'ConflictError',
        isRetryable: false,
        isAuthError: false,
      }
    }
    if (status === 413) {
      return {
        message: backendMessage || 'The file is too large.',
        code: 'FileTooLargeError',
        isRetryable: false,
        isAuthError: false,
      }
    }
    if (status === 422) {
      return {
        message: backendMessage || 'Please check your input and try again.',
        code: 'ValidationError',
        isRetryable: false,
        isAuthError: false,
      }
    }
    if (status === 429) {
      return {
        message: backendMessage || 'Too many attempts. Please wait and try again.',
        code: 'RateLimitError',
        isRetryable: true,
        isAuthError: false,
      }
    }
    if (status >= 500) {
      return {
        message:
          backendMessage ||
          "Something went wrong on our end. Please try again in a moment.",
        code: 'ServerError',
        isRetryable: true,
        isAuthError: false,
      }
    }
    return {
      message: backendMessage || 'An unexpected error occurred. Please try again.',
      code: 'UnknownError',
      isRetryable: true,
      isAuthError: false,
    }
  }
  return {
    message: 'An unexpected error occurred. Please try again.',
    code: 'UnknownError',
    isRetryable: true,
    isAuthError: false,
  }
}
