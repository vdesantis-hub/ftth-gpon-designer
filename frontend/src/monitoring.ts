import type { OntLevel } from './api'

/** Colori dell'anello attorno ai nodi ONT (null = nessun anello). */
export const ONT_LEVEL_COLORS: Record<OntLevel, string | null> = {
  ok: '#2f9e44',
  segnale_basso: '#f08c00',
  offline: '#e03131',
  spento: '#7048e8',
  sconosciuto: '#adb5bd',
  non_trovato: '#adb5bd',
  senza_seriale: null,
}

export const ONT_LEVEL_LABELS: Record<OntLevel, string> = {
  ok: 'Online',
  segnale_basso: 'Segnale basso',
  offline: 'Offline (fibra)',
  spento: 'Spento dal cliente',
  sconosciuto: 'Stato sconosciuto',
  non_trovato: "Seriale non trovato nell'ACS",
  senza_seriale: 'Senza seriale',
}

/** Potenza in dBm con la virgola, o — se manca. */
export const dbm = (v: number | null | undefined) => (typeof v === 'number' ? `${v.toFixed(1).replace('.', ',')} dBm` : '—')
