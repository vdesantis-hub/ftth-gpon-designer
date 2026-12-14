import { DROP_COUNTS, FIBER_COUNTS, LAYING_COLORS, LAYING_LABELS, LAYING_TYPES, NODE_COLORS, NODE_KINDS, NODE_LABELS, type Tool } from '../network'

interface Props {
  tool: Tool
  onChange: (tool: Tool) => void
}

const same = (a: Tool, b: Tool) => JSON.stringify(a) === JSON.stringify(b)

export default function Toolbar({ tool, onChange }: Props) {
  const button = (t: Tool, label: string, color?: string, line = false) => (
    <button
      key={label}
      className={`tool ${same(tool, t) ? 'active' : ''}`}
      onClick={() => onChange(same(tool, t) ? { type: 'select' } : t)}
      title={label}
    >
      {color && <span className={line ? 'swatch-line' : 'swatch-dot'} style={{ background: color }} />}
      {label}
    </button>
  )
  return (
    <div className="toolbar">
      {button({ type: 'select' }, 'Seleziona')}
      <h3>Nodi</h3>
      <div className="tool-grid">{NODE_KINDS.map((k) => button({ type: 'node', kind: k }, NODE_LABELS[k], NODE_COLORS[k]))}</div>
      <h3>Tratte</h3>
      <div className="tool-grid">
        {LAYING_TYPES.map((l) => button({ type: 'route', laying: l }, LAYING_LABELS[l], LAYING_COLORS[l], true))}
      </div>
      <h3>Cavi ottici</h3>
      <div className="tool-grid three">
        {FIBER_COUNTS.map((n) => button({ type: 'cable', fiberCount: n }, `${n} fo`, '#212529', true))}
      </div>
      <h3>Cavi drop</h3>
      <div className="tool-grid">
        {DROP_COUNTS.map((n) => button({ type: 'cable', fiberCount: n }, `Drop ${n} fo`, '#6c757d', true))}
      </div>
    </div>
  )
}
