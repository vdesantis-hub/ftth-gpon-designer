/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL XYZ delle ortofoto, es. https://server/{z}/{x}/{y}.jpg (facoltativo) */
  readonly VITE_ORTHO_TILES?: string
  readonly VITE_ORTHO_ATTRIBUTION?: string
}
