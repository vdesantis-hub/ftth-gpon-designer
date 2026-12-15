import type { RoadOptions } from '../api'
import { DROP_COUNTS, FIBER_COUNTS, LAYING_COLORS, LAYING_LABELS, LAYING_TYPES, NODE_COLORS, NODE_KINDS, NODE_LABELS, type Tool } from '../network'
import { HelpLink } from '../help'

interface Props {
  tool: Tool
  onChange: (tool: Tool) => void
  /** Opzioni "Segui le strade"; assenti se il server non offre il servizio. */
  roads?: RoadOptions
  onRoadsChange?: (roads: RoadOptions) => void
}


const same = (a: Tool, b: Tool) => JSON.stringify(a) === JSON.stringify(b)

export default function Toolbar({ tool, onChange, roads, onRoadsChange }: Props) {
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
      <div className="tool-grid">
        {button({ type: 'select' }, 'Seleziona')}
        {button({ type: 'measure' }, '📏 Misura distanza')}
        {button({ type: 'area', purpose: 'status' }, "Stato in un'area")}
        {button({ type: 'area', purpose: 'delete' }, "🗑 Cancella in un'area")}
      </div>
      <h3>
        Nodi <HelpLink section="disegno" />
      </h3>
      <div className="tool-grid">{NODE_KINDS.map((k) => button({ type: 'node', kind: k }, NODE_LABELS[k], NODE_COLORS[k]))}</div>
      <h3>
        Tratte <HelpLink section="disegno" />
      </h3>
      <div className="tool-grid">
        {LAYING_TYPES.map((l) => button({ type: 'route', laying: l }, LAYING_LABELS[l], LAYING_COLORS[l], true))}
      </div>
      {roads && onRoadsChange && (
        <div className="road-options">
          <label className="check">
            <input type="checkbox" checked={roads.follow} onChange={(e) => onRoadsChange({ ...roads, follow: e.target.checked })} />
            Segui le strade
          </label>
          {(
            <div className="row" title="Lato e distanza per le tratte che disegni">
              <select
                value={roads.side}
                title="Lato rispetto al verso in cui disegni"
                onChange={(e) => onRoadsChange({ ...roads, side: e.target.value as RoadOptions['side'] })}
              >
                <option value="destra">a destra</option>
                <option value="sinistra">a sinistra</option>
                <option value="centro">al centro</option>
              </select>
              {roads.side !== 'centro' && (
                <label className="inline">
                  <input
                    type="number"
                    min={0.5}
                    max={30}
                    step={0.5}
                    value={roads.distance}
                    onChange={(e) => onRoadsChange({ ...roads, distance: Math.min(30, Math.max(0.5, Number(e.target.value) || 3)) })}
                  />
                  m dall'asse
                </label>
              )}
            </div>
          )}
          {roads.follow && (
            <p className="muted small">
              Clicca i punti principali: la tratta segue le strade di OpenStreetMap, sul lato scelto rispetto al verso in cui
              disegni. Per una tratta già disegnata: selezionala e scegli il lato nella sua scheda.
            </p>
          )}
        </div>
      )}
      <h3>
        Cavi ottici <HelpLink section="fibra" />
      </h3>
      <div className="tool-grid three">
        {FIBER_COUNTS.map((n) => button({ type: 'cable', fiberCount: n }, `${n} fo`, '#212529', true))}
      </div>
      <h3>
        Cavi drop <HelpLink section="fibra" />
      </h3>
      <div className="tool-grid">
        {DROP_COUNTS.map((n) => button({ type: 'cable', fiberCount: n }, `Drop ${n} fo`, '#6c757d', true))}
      </div>
    </div>
  )
}
