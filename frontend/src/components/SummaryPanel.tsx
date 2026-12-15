import { LAYING_LABELS, NODE_KINDS, NODE_LABELS, formatMeters, type NetworkSummary } from '../network'
import { HelpLink } from '../help'

export default function SummaryPanel({ summary }: { summary: NetworkSummary | null }) {
  if (!summary) return null
  const nodes = NODE_KINDS.filter((k) => summary.nodes[k] > 0)
  const routes = summary.routes.filter((r) => r.routes > 0)
  return (
    <div className="summary">
      <h3>
        Riepilogo rete <HelpLink section="schede" />
      </h3>
      {nodes.length === 0 && routes.length === 0 && <p className="muted small">Nessun elemento disegnato.</p>}
      {routes.length > 0 && (
        <table className="compact">
          <tbody>
            {routes.map((r) => (
              <tr key={r.laying}>
                <td>{LAYING_LABELS[r.laying]}</td>
                <td className="num">{formatMeters(r.length_m)}</td>
              </tr>
            ))}
            <tr className="total">
              <td>Totale tratte</td>
              <td className="num">{formatMeters(summary.total_route_length_m)}</td>
            </tr>
          </tbody>
        </table>
      )}
      {summary.ducts.length > 0 && (
        <table className="compact">
          <tbody>
            {summary.ducts.map((d) => (
              <tr key={`${d.kind}-${d.diameter_mm}`}>
                <td>
                  {d.kind === 'tubo' ? 'Tubo' : 'Minitubo'} Ø{d.diameter_mm} mm
                </td>
                <td className="num">{formatMeters(d.length_m)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {nodes.length > 0 && (
        <table className="compact">
          <tbody>
            {nodes.map((k) => (
              <tr key={k}>
                <td>{NODE_LABELS[k]}</td>
                <td className="num">{summary.nodes[k]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
