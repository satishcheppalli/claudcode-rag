import React from 'react'
import { TrendingUp, Search } from 'lucide-react'
import type { TopSearchGroup } from '../api'

interface TopSearchesPillsProps {
  groups: TopSearchGroup[]
  onPillClick: (query: string) => void
  loading?: boolean
}

export default function TopSearchesPills({ groups, onPillClick, loading }: TopSearchesPillsProps) {
  if (loading) {
    return (
      <div className="space-y-3">
        {[1, 2].map((i) => (
          <div key={i}>
            <div className="skeleton h-4 w-24 mb-2" />
            <div className="flex flex-wrap gap-2">
              {[1, 2, 3].map((j) => (
                <div key={j} className="skeleton h-8 w-28 rounded-full" />
              ))}
            </div>
          </div>
        ))}
      </div>
    )
  }

  if (!groups.length) return null

  return (
    <div className="space-y-4">
      <h3 className="text-sm font-medium text-gray-500 uppercase tracking-wider flex items-center gap-2">
        <Search className="w-4 h-4" />
        Popular Searches
      </h3>
      {groups.map((group) => (
        <div key={group.topic}>
          <p className="text-xs font-medium text-gray-400 mb-2">{group.topic}</p>
          <div className="flex flex-wrap gap-2">
            {group.searches.map((search) => (
              <button
                key={search.normalised_query}
                onClick={() => onPillClick(search.query)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm
                           bg-white border border-gray-200 text-gray-700 hover:bg-primary-50
                           hover:border-primary-200 hover:text-primary-700 transition-colors"
              >
                {search.query}
                {search.is_trending && (
                  <TrendingUp className="w-3.5 h-3.5 text-orange-500" />
                )}
                <span className="text-xs text-gray-400">({search.count})</span>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}
