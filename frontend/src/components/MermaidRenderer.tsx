import React, { useEffect, useRef, useState } from 'react'
import mermaid from 'mermaid'

mermaid.initialize({
  startOnLoad: false,
  theme: 'neutral',
  securityLevel: 'loose',
})

interface MermaidRendererProps {
  chart: string
}

export default function MermaidRenderer({ chart }: MermaidRendererProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const render = async () => {
      if (!containerRef.current || !chart) return
      try {
        const id = `mermaid-${Math.random().toString(36).slice(2)}`
        const { svg } = await mermaid.render(id, chart)
        if (containerRef.current) {
          containerRef.current.innerHTML = svg
        }
        setError(false)
      } catch {
        setError(true)
      }
    }
    render()
  }, [chart])

  if (error) {
    return (
      <div className="bg-gray-50 rounded-lg p-4 text-sm text-gray-500 border border-gray-200">
        <pre className="whitespace-pre-wrap font-mono text-xs">{chart}</pre>
      </div>
    )
  }

  return (
    <div ref={containerRef} className="my-4 flex justify-center overflow-x-auto" />
  )
}
