/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Origin of the Algovio API. Empty means "same origin" (dev server proxy). */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
