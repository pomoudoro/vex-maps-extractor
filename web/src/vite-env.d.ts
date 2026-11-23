/// <reference types="vite/client" />

interface ImportMetaEnv {
  /**
   * Fonte de tiles raster (documentada em web/docs/DESIGN.md).
   * Padrão: OpenStreetMap — trocável sem mudar código.
   */
  readonly VITE_MAP_TILE_URL?: string;
  /** Atribuição correspondente à fonte de tiles. */
  readonly VITE_MAP_TILE_ATTR?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
