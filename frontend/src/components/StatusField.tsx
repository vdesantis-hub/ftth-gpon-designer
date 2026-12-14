import { ELEMENT_STATUSES, STATUS_COLORS, STATUS_LABELS, type ElementStatus } from '../network'

/** Stato di un nodo, una tratta o un cavo: si salva subito alla scelta. */
export function StatusField({
  value,
  disabled,
  onChange,
  onHistory,
  onReport,
}: {
  value: ElementStatus
  disabled?: boolean
  onChange: (s: ElementStatus) => void
  onHistory?: () => void
  onReport?: () => void
}) {
  return (
    <div className="panel status-field">
      <span className="swatch-dot" style={{ background: STATUS_COLORS[value] }} />
      <label className="inline">
        Stato
        <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as ElementStatus)}>
          {ELEMENT_STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABELS[s]}
            </option>
          ))}
        </select>
      </label>
      {(onReport || onHistory) && (
        <div className="status-links">
          {onReport && (
            <button className="link small" onClick={onReport} title="Segnala un guasto o un intervento e vedi i clienti coinvolti">
              ⚠ Segnala guasto o intervento
            </button>
          )}
          {onHistory && (
            <button className="link small" onClick={onHistory}>
              Storico
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** Legenda dei colori per stato. */
export function StatusLegend() {
  return (
    <p className="status-legend small">
      {ELEMENT_STATUSES.map((s) => (
        <span key={s}>
          <span className="swatch-dot" style={{ background: STATUS_COLORS[s] }} />
          {STATUS_LABELS[s]}
        </span>
      ))}
    </p>
  )
}
