import React from 'react'

export default function SkeletonCard() {
  return (
    <div className="card animate-pulse">
      <div className="skeleton h-6 w-32 mb-4" />
      <div className="skeleton h-4 w-48 mb-2" />
      <div className="skeleton h-4 w-24" />
    </div>
  )
}
