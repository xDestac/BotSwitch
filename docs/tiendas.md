# Notas técnicas por fuente (v1.0 — 100 % HTTP/API)

## Fuentes activas integradas

### Nintendo eShop España (`eshop`) — Digital
- Endpoint oficial Solr: `https://searching.nintendo-europe.com/es/select`.
- Sin API key ni navegador (~0,2 s por consulta).
- Consulta Switch 2 (`system_type:nintendoswitch2`), juegos Switch con edición física (`system_type:nintendoswitch_gamecard`) y catálogo general con descuento (`price_has_discount_b:true`).
- Trampas corregidas:
  - En algunos juegos de Switch 2, `price_regular_f` llega como `0.0` aunque `price_discount_percentage_f` es correcto → se reconstruye el PVP automáticamente.
  - Las páginas `/Nintendo-Switch-2-Edition/` exponen el precio del *Paquete de mejora* (4,99–19,99 €) en lugar del juego completo → se filtran para no publicar falsos chollos.
  - Shovelware con PVP inflado (*Baltoro*, *REDDEER.GAMES*, *Secret.Games*, *17Studio*, títulos *4-in-1*, etc.) → bloqueado en `parsing.py`.

### Impact Game (`impactgame`) — Físico
- API JSON oficial de WooCommerce: `https://www.impactgame.es/wp-json/wc/store/v1/products`.
- Categorías exactas: `3205` (Ofertas Switch 2), `1198` (Juegos Switch 2 `on_sale=true`), `3204` (Ofertas Switch), `1233` (Juegos Switch `on_sale=true`).
- Devuelve precio, `regular_price`, `is_in_stock` e imagen en JSON limpio.

### TodoConsolas (`todoconsolas`) — Físico
- PrestaShop HTML: `/392-juegos-switch-2`, `/43-juegos-switch`, `/bajadas?q=Tipo+de+Cat%C3%A1logo-Producto+nuevo`, `/ofertas`.
- Expone precio actual, PVPR/Antes y condición (nuevo / 2ª mano).
- Incluye pausa entre páginas y devolución parcial si aparece HTTP 429 en páginas secundarias.

### GAME España (`game`) — Físico
- Listados de categoría: `/consolas-y-videojuegos/nintendo/ofertas-nintendo-switch`, `/juegos-nintendo-switch-2` y `/juegos-nintendo-switch` (paginado con `?page=N`).
- Cada `<article>` trae directamente precio actual, `Precio recomendado`, botón de stock (`Añadir` / `Reservar`) y portada 3D de alta resolución desempaquetable desde `/_next/image?url=...`.

### MediaMarkt España (`mediamarkt`) — Físico
- Listados de búsqueda Switch 2 y Switch (`JSON-LD` `ItemList` + estado embebido Apollo).
- Extrae `strikePrice` y `isProductOfTypeMarketplace` desde `CofrPriceFeature`, y `isAvailableAndBuyable` desde `CofrOnlineStatusFeature`.
- Por defecto descarta vendedores externos de marketplace (`allow_marketplace = false`).

---

## Fuentes bloqueadas por Cloudflare / Akamai (vía recomendada)
- **El Corte Inglés, Fnac, Carrefour, PcComponentes y Xtralife**: devuelven HTTP 403 en peticiones directas sin navegador.
- **Amazon**: devuelve 503/captcha en scraping web.
- **Integración limpia soportada en v1.0**:
  - **Feeds de afiliados** (Awin / TradeTracker): bloque `[[feeds]]` en `config.toml` → `switchdeals/sources/affiliate_feed.py` (CSV, TSV, XML, JSON y `.gz`).
  - **Amazon PA-API 5.0**: activar `"amazon_paapi"` y añadir `AMAZON_ACCESS_KEY`, `AMAZON_SECRET_KEY` y `AMAZON_PARTNER_TAG` como Secrets.
