import { useEffect, useState, type CSSProperties } from 'react'
import { api, type SplicePlan } from '../api'
import { NODE_LABELS, STATUS_LABELS, type NodeProps, type SplitterInfo } from '../network'

/** Ultimo contenuto letto per ogni nodo: si mostra subito al passaggio successivo, poi si aggiorna. */
const cache = new Map<string, SplicePlan>()

interface Props {
  projectId: number
  node: NodeProps
  splitters: SplitterInfo[]
  /** Posizione del cursore nella mappa, in pixel. */
  x: number
  y: number
  /** Dimensioni della mappa, per non uscire dai bordi. */
  width: number
  height: number
}

function splitterSource(s: SplitterInfo) {
  if (!s.source) return 'ingresso non collegato'
  if ('olt' in s.source) return `da OLT ${s.source.olt.node_code ?? ''} porta ${s.source.olt.port}`.replace('  ', ' ')
  return `da splitter 1:${s.source.splitter.ratio} ${s.source.splitter.node_code ?? ''} uscita ${s.source.splitter.output}`.replace('  ', ' ')
}

/** Anteprima del contenuto di un nodo (ODF, splitter, cartelle, cavi) al passaggio del mouse. */
export default function NodePreview({ projectId, node, splitters, x, y, width, height }: Props) {
  const key = `${projectId}:${node.id}`
  const [plan, setPlan] = useState<{ key: string; plan: SplicePlan } | null>(null)
  const [failed, setFailed] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    // Breve attesa: passando sopra la mappa non si chiede il contenuto di ogni nodo sfiorato.
    const timer = window.setTimeout(() => {
      api.splicePlan(projectId, node.id).then(
        (p) => {
          cache.set(key, p)
          if (!cancelled) setPlan({ key, plan: p })
        },
        () => !cancelled && setFailed(key),
      )
    }, 150)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [projectId, node.id, key])

  const current = plan?.key === key ? plan.plan : (cache.get(key) ?? null)
  const own = splitters.filter((s) => s.node_id === node.id)

  // Il riquadro sta a destra e sotto il cursore; vicino ai bordi si sposta dall'altra parte.
  const style: CSSProperties = {}
  if (x > width - 340) style.right = width - x + 14
  else style.left = x + 14
  if (y > height / 2) style.bottom = height - y + 14
  else style.top = y + 14

  let body
  if (!current) {
    body = <div className="node-preview-muted">{failed === key ? 'Contenuto non disponibile.' : 'Caricamento…'}</div>
  } else {
    const { odfs, trays, cables, patches } = current
    const closures = current.closures ?? []
    const empty = !odfs.length && !own.length && !trays.length && !closures.length
    body = (
      <>
        {odfs.length > 0 && (
          <section>
            <h4>ODF</h4>
            <ul>
              {odfs.map((o) => {
                const attested = [...new Set(o.ports.map((p) => p.end.cable_code))]
                return (
                  <li key={o.id}>
                    <strong>ODF {o.number}</strong>
                    {o.name ? ` «${o.name}»` : ''}: {o.used}/{o.capacity} porte occupate
                    {attested.length > 0 && <div className="node-preview-muted">Cavi attestati: {attested.join(', ')}</div>}
                  </li>
                )
              })}
            </ul>
            {patches.length > 0 && (
              <div className="node-preview-muted">
                {patches.length} {patches.length === 1 ? 'bretella' : 'bretelle'} tra porte
              </div>
            )}
          </section>
        )}
        {own.length > 0 && (
          <section>
            <h4>Splitter</h4>
            <ul>
              {own.map((s) => (
                <li key={s.id}>
                  <strong>1:{s.ratio}</strong> (livello {s.level}): {s.used_outputs.length}/{s.ratio} uscite usate
                  <div className="node-preview-muted">{splitterSource(s)}</div>
                </li>
              ))}
            </ul>
          </section>
        )}
        {closures.map((c) => {
          const inside = trays.filter((t) => t.closure_id === c.id)
          return (
            <section key={`m${c.id}`}>
              <h4>
                Muffola {c.number}
                {c.name ? ` «${c.name}»` : ''}
              </h4>
              {c.model && <div className="node-preview-muted">{c.model}</div>}
              {inside.length === 0 ? (
                <div className="node-preview-muted">Nessuna cartella.</div>
              ) : (
                <ul>
                  {inside.map((t) => (
                    <li key={t.id}>
                      Cartella {t.number}: {t.used}/{t.capacity} giunti
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )
        })}
        {trays.some((t) => t.closure_id === null) && (
          <section>
            <h4>Cartelle di giunzione</h4>
            <ul>
              {trays
                .filter((t) => t.closure_id === null)
                .map((t) => (
                  <li key={t.id}>
                    Cartella {t.number}: {t.used}/{t.capacity} giunti
                  </li>
                ))}
            </ul>
          </section>
        )}
        {cables.length > 0 && (
          <section>
            <h4>Cavi</h4>
            <ul>
              {cables.map((c) => {
                const used = c.fibers.filter((f) => f.status !== 'libera').length
                return (
                  <li key={c.id}>
                    {c.code} ({c.fiber_count} fo{c.toward ? `, verso ${c.toward}` : ''}): {used} usate
                  </li>
                )
              })}
            </ul>
          </section>
        )}
        {empty && <div className="node-preview-muted">Nessuna muffola, ODF, splitter o cartella di giunzione.</div>}
      </>
    )
  }

  return (
    <div className="node-preview" style={style} role="tooltip">
      <div className="node-preview-head">
        <span>{NODE_LABELS[node.kind]}</span> <strong>{node.code ?? `#${node.id}`}</strong>
        <span className="node-preview-status">{STATUS_LABELS[node.status]}</span>
      </div>
      {body}
    </div>
  )
}
