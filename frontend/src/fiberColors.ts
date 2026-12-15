/** Codice colori TIA/EIA-598 di fibre e tubetti (come nel backend, app/services/splices.py). */
export const TIA_COLORS: { name: string; hex: string }[] = [
  { name: 'blu', hex: '#1c7ed6' },
  { name: 'arancione', hex: '#fd7e14' },
  { name: 'verde', hex: '#2f9e44' },
  { name: 'marrone', hex: '#8b5a2b' },
  { name: 'grigio', hex: '#868e96' },
  { name: 'bianco', hex: '#ffffff' },
  { name: 'rosso', hex: '#e03131' },
  { name: 'nero', hex: '#212529' },
  { name: 'giallo', hex: '#fcc419' },
  { name: 'viola', hex: '#7048e8' },
  { name: 'rosa', hex: '#f783ac' },
  { name: 'acqua', hex: '#22b8cf' },
]

export const FIBERS_PER_TUBE = [1, 2, 4, 6, 8, 12, 24]

export const colorHex = (name: string) => TIA_COLORS.find((c) => c.name === name)?.hex ?? '#ced4da'

/** Colore standard del tubetto n (da 1). */
export const standardTubeColor = (n: number) => TIA_COLORS[(n - 1) % TIA_COLORS.length].name
