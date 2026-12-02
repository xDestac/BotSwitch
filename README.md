# switchdeals (v1.0)

Bot 100 % automático que rastrea **todo el catálogo en oferta de Nintendo Switch y Nintendo Switch 2** (juegos **físicos** en tiendas españolas y **digitales** en la Nintendo eShop España) y publica los chollos en un canal de Telegram (`@OfertasSwitch`).

Diseñado para ejecutarse **24/7 gratis en GitHub Actions**, **sin navegador** (100 % HTTP y APIs oficiales), escaneando más de 800 juegos en ~10 segundos.

---

## Cómo funciona

### 1. Fuentes activas sin navegador
| Fuente | Formato | Cómo funciona |
|---|---|---|
| **GAME** | Físico | Listados de ofertas y catálogo Switch / Switch 2 con precio, PVP y stock |
| **TodoConsolas** | Físico | PrestaShop Switch, Switch 2 y bajadas de producto nuevo con PVPR real |
| **Impact Game** | Físico | API JSON oficial de WooCommerce (`on_sale=true` + stock real) |
| **MediaMarkt** | Físico | JSON-LD + precios tachados (`strikePrice`) y stock desde Apollo |
| **Nintendo eShop España** | Digital | API oficial `searching.nintendo-europe.com` (Switch y Switch 2) |
| **Feeds de Afiliados** *(opcional)* | Físico | Lector genérico CSV/TSV/XML/JSON (`.gz`) para **El Corte Inglés, Fnac, Carrefour y PcComponentes** (Awin / TradeTracker) |
| **Amazon PA-API 5.0** *(opcional)* | Físico | API oficial firmada con SigV4 (sin scraping ni captchas) |

### 2. Prioridad y reglas de publicación
- **Rebaja mínima real**: a partir de **1,00 €** de descuento (sobre PVP o sobre el último precio visto), sin exigir un porcentaje mínimo alto.
- **Prioridad absoluta al Físico**:
  - Las tiendas físicas se escanean **cada 30 minutos** porque el stock se agota rápido.
  - Se publican de inmediato en tarjetas visuales (1080×1350) con portada, plataforma (`SWITCH` / `SWITCH 2`), formato (`FÍSICO`), precio, PVP tachado, comparativa con otras tiendas y botón directo de compra.
- **Digital (Nintendo eShop) dosificado — Opción B**:
  - Se escanea **4 veces al día en horario de España** (~10:15, 14:15, 18:15 y 22:15).
  - Publica las **3 mejores ofertas en tarjetas individuales** y, si hay más pendientes (`≥ 5`), añade **1 único mensaje recopilatorio** agrupado por importancia.
- **Orden por demanda y popularidad** (en físico y en digital):
  1. 🔴 **Nintendo** (Zelda, Mario, Pokémon, Metroid, Donkey Kong, Kirby, Pikmin, Animal Crossing, Splatoon, Xenoblade, etc.)
  2. ⭐ **AAA y grandes sagas** (Final Fantasy, Dragon Quest, Cyberpunk, Elden Ring, Monster Hunter, Persona, EA Sports FC, Minecraft, etc.)
  3. 🎯 **Destacados** (juegos con edición física / editoriales reconocidas)
  4. 🎮 **Resto del catálogo**
- **Filtros anti-basura y anti-shovelware**:
  - Fuera agotados (`OutOfStock`), 2ª mano, packs de mejora (*Upgrade Packs*), códigos de descarga en tiendas físicas, accesorios, fundas, juguetes a escala, consolas y shovelware de eShop.
  - **Cooldown de 7 días por `(juego, plataforma, formato)`**: nunca repite el mismo juego al mismo precio, salvo que vuelva a bajar al menos **1,00 €**.

---

## Puesta en marcha en GitHub Actions (gratis, 24/7)

1. **Crea un repositorio en GitHub** (público = minutos ilimitados en Actions, o privado = 2.000 min/mes) y sube el contenido de `BotSwitch/`.
   - El archivo `.env` local y la carpeta `.venv/` están en `.gitignore` y **no se suben**.
   - **Importante en repositorios públicos**: regenera el token en `@BotFather` (`/revoke`) antes de añadirlo a GitHub Secrets y nunca pongas claves en `config.toml`.
2. **Añade los Secrets del repositorio** en `Settings → Secrets and variables → Actions → New repository secret`:
   - `TELEGRAM_TOKEN`: token de tu bot de `@BotFather`.
   - `TELEGRAM_CHAT_ID`: ID de tu canal (ej. `-100...` o `@OfertasSwitch`).
   - *(Opcionales para más adelante)*: `AMAZON_ACCESS_KEY`, `AMAZON_SECRET_KEY`, `AMAZON_PARTNER_TAG`, `FEED_ECI_URL`, `FEED_FNAC_URL`, `FEED_CARREFOUR_URL`, `FEED_PCCOMPONENTES_URL`.
3. **Comprueba los permisos de escritura de Actions**:
   - Ve a `Settings → Actions → General → Workflow permissions` y selecciona **Read and write permissions** (necesario para que el bot guarde su base de datos `catalog.sqlite3` en la rama independiente `bot-state` sin ensuciar `main`).
4. **Haz una prueba segura desde la pestaña `Actions`**:
   - Entra en `Actions → Bot de Ofertas Switch / Switch 2 → Run workflow`.
   - Deja `mode = all` y marca `dry_run = true` para comprobar en los logs qué ofertas detecta sin enviar nada todavía.
   - Si todo se ve bien, ejecútalo con `dry_run = false` o deja que corra automáticamente según el calendario.

---

## Cómo añadir Fnac, Carrefour, El Corte Inglés o PcComponentes
Estas tiendas bloquean el scraping HTTP directo con Cloudflare/Akamai. La vía rápida, estable y monetizable es usar sus **feeds de catálogo de afiliados** (Awin / TradeTracker):
1. Date de alta como afiliado de la tienda en Awin o TradeTracker y copia la URL de su feed de productos (CSV, XML o JSON, incluso `.gz`).
2. Guarda la URL como Secret en GitHub (ej. `FEED_FNAC_URL`).
3. Descomenta el bloque `[[feeds]]` correspondiente en [config.toml](config.toml).

El lector genérico (`switchdeals/sources/affiliate_feed.py`) detecta automáticamente el formato, filtra juegos de Switch/Switch 2 en stock y los integra con el resto del catálogo.

---

## Uso local (para pruebas)

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
```

Crea un archivo `.env` local (ignorado por git):
```env
TELEGRAM_TOKEN=123456789:AA...
TELEGRAM_CHAT_ID=-1001234567890
```

Comandos disponibles:
```bash
python -m switchdeals doctor                      # comprueba salud y velocidad de cada fuente
python -m switchdeals run --dry-run               # escanea y genera tarjetas en data/cards/ sin enviar
python -m switchdeals run --mode physical --notify # escanea físico y publica en Telegram
python -m switchdeals run --mode digital --notify  # escanea eShop y publica (tarjetas + resumen)
python -m switchdeals deals --limit 30            # lista mejores ofertas guardadas en SQLite
python -m unittest discover -s tests -t . -v      # ejecuta los 22 tests unitarios
```

---

## Estructura del proyecto

```text
BotSwitch/
├── .github/workflows/
│   ├── bot.yml                 # Ejecución programada (Físico cada 30 min, eShop 4x/día) + rama bot-state
│   └── tests.yml               # Tests automáticos en cada push
├── config.toml                 # Configuración (sin credenciales)
├── config.example.toml         # Plantilla de configuración
├── requirements.txt            # Solo lxml y Pillow
├── switchdeals/
│   ├── cli.py                  # Comandos: run, doctor, deals, preview, init
│   ├── config.py               # Carga TOML + .env + variables de entorno
│   ├── http.py                 # Cliente HTTP thread-safe con rate-limit y caché
│   ├── parsing.py              # Precios, plataformas, anti-basura, anti-shovelware, popularidad
│   ├── db.py                   # SQLite (ofertas, históricos, cooldown por juego, salud)
│   ├── engine.py               # Escaneo paralelo, ranking y cola Físico > Digital
│   ├── card.py                 # Tarjetas 1080x1350 (Pillow)
│   ├── notify.py               # Captions, resumen eShop (Opción B) y afiliados
│   ├── telegram.py             # Cliente Bot API de Telegram (stdlib)
│   ├── paapi.py                # Cliente Amazon PA-API 5.0 SigV4 (stdlib)
│   └── sources/                # game, todoconsolas, impactgame, mediamarkt, eshop, affiliate_feed, amazon_paapi
└── tests/                      # 22 tests unitarios offline
```
