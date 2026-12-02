from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ConfigError(Exception):
    pass


def _load_dotenv(directory: Path) -> None:
    """Carga variables desde .env local si existe (sin sobreescribir os.environ)."""
    env_path = directory / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def expand_env(text: str) -> str:
    """Sustituye ${VAR} por su valor en os.environ (vacio si no existe)."""
    if not text or "${" not in text:
        return text
    return _ENV_VAR_RE.sub(lambda m: os.environ.get(m.group(1), ""), text)


@dataclass
class GeneralConfig:
    data_dir: str = "data"
    timeout: float = 18.0
    retries: int = 2
    delay: float = 0.8
    cache_ttl: int = 600
    respect_robots: bool = True
    max_workers: int = 5
    history_days: int = 180
    allow_used: bool = False
    allow_marketplace: bool = False


@dataclass
class DealsConfig:
    # Rebaja minima real en euros (frente a PVP o frente al ultimo precio visto).
    min_savings_eur: float = 1.00
    # Anti-shovelware para Nintendo eShop (Switch 1 tiene >2400 ofertas).
    digital_min_pvp: float = 14.99
    digital_min_price: float = 2.99
    digital_switch2_any_pvp: bool = True
    digital_filter_shovelware: bool = True
    # Guardia anti-anomalias en fisico (evita publicar errores de catalogo/accesorios a 2 EUR).
    physical_min_price: float = 4.99


@dataclass
class NotifyConfig:
    telegram_token: str = ""
    telegram_chat_id: str = ""
    send_images: bool = True
    card_footer: str = "@OfertasSwitch"
    delay: float = 1.5
    # Prioridad: fisico sale inmediato; digital se dosifica + resumen opcional en picos.
    max_physical_per_run: int = 10
    max_digital_per_run: int = 3
    digital_digest_enabled: bool = True
    digital_digest_min_pending: int = 5
    digital_digest_max_items: int = 10
    cooldown_hours: int = 168          # 7 dias al mismo precio por (juego, plataforma, formato)
    renotify_drop_eur: float = 1.00    # si vuelve a bajar >= 1,00 EUR, avisa al instante
    affiliate_amazon_tag: str = ""
    affiliate_prefixes: dict[str, str] = field(default_factory=dict)


@dataclass
class FeedConfig:
    key: str
    label: str
    url: str
    format: str = "physical"           # physical | digital
    file_type: str = "auto"            # auto | csv | tsv | xml | json
    delimiter: str = ","
    enabled: bool = True
    fields: dict[str, str] = field(default_factory=dict)


@dataclass
class Config:
    path: Path
    general: GeneralConfig
    deals: DealsConfig
    notify: NotifyConfig
    sources: list[str]
    source_options: dict[str, dict]
    feeds: list[FeedConfig]

    def data_path(self, *parts: str) -> Path:
        base = Path(self.general.data_dir)
        if not base.is_absolute():
            base = self.path.parent / base
        return base.joinpath(*parts)


DEFAULT_CONFIG = '''# Configuracion de switchdeals v1.0 (100% HTTP/API, sin navegador)
# Las credenciales (TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, etc.) se leen de
# variables de entorno (GitHub Secrets) o de un archivo .env local (ignorado por git).

[general]
data_dir = "data"
timeout = 18.0
retries = 2
delay = 0.8              # segundos minimos entre peticiones al mismo dominio
cache_ttl = 600          # cache HTTP local en segundos (0 en CI)
respect_robots = true
max_workers = 5          # fuentes escaneadas en paralelo
history_days = 180
allow_used = false       # true para incluir 2a mano / seminuevos
allow_marketplace = false # true para incluir vendedores externos de MediaMarkt

[deals]
# Rebaja minima real: al menos 1,00 EUR sobre PVP o respecto al ultimo precio visto.
min_savings_eur = 1.00
physical_min_price = 4.99
# Anti-shovelware para Nintendo eShop (evita morralla de 0,99 EUR al -95%).
digital_min_pvp = 14.99
digital_min_price = 2.99
digital_switch2_any_pvp = true
digital_filter_shovelware = true

[notify]
# Dejalos vacios aqui y usa TELEGRAM_TOKEN / TELEGRAM_CHAT_ID en .env o GitHub Secrets.
telegram_token = ""
telegram_chat_id = ""
send_images = true
card_footer = "@OfertasSwitch"
delay = 1.5
# Prioridad FISICO > DIGITAL y orden Nintendo > AAA > Destacados > Resto:
# - Fisico sale de inmediato en tarjetas (el stock se agota).
# - Digital (eShop): top 3 en tarjetas + 1 mensaje resumen en epocas de muchas rebajas.
max_physical_per_run = 10
max_digital_per_run = 3
digital_digest_enabled = true
digital_digest_min_pending = 5
digital_digest_max_items = 10
cooldown_hours = 168     # 7 dias sin repetir el mismo juego+formato al mismo precio
renotify_drop_eur = 1.00 # si vuelve a bajar al menos 1,00 EUR, avisa al instante
# affiliate_amazon_tag = "tutienda-21"

[sources]
enabled = [
  "game",
  "todoconsolas",
  "impactgame",
  "mediamarkt",
  "eshop",
  # "amazon_paapi",      # activar si configuras AMAZON_ACCESS_KEY / SECRET_KEY / PARTNER_TAG
]

[sources.options.game]
max_pages = 3

[sources.options.todoconsolas]
max_pages = 3

[sources.options.impactgame]
max_pages = 4

[sources.options.mediamarkt]
max_pages = 2

[sources.options.eshop]
switch2_rows = 200
switch1_rows = 400

# Feeds de catalogo de afiliados (Awin / TradeTracker / Tradedoubler) para
# Fnac, Carrefour, El Corte Ingles, PcComponentes, etc.
# Cuando tengas tu URL de feed, descomenta y pon la URL en GitHub Secrets:
#
# [[feeds]]
# key = "elcorteingles"
# label = "El Corte Ingles"
# url = "${FEED_ECI_URL}"
# format = "physical"
# enabled = true
#
# [[feeds]]
# key = "fnac"
# label = "Fnac"
# url = "${FEED_FNAC_URL}"
# format = "physical"
# enabled = true
#
# [[feeds]]
# key = "carrefour"
# label = "Carrefour"
# url = "${FEED_CARREFOUR_URL}"
# format = "physical"
# enabled = true
'''


def _as_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def load_config(path: str | Path = "config.toml") -> Config:
    config_path = Path(path).resolve()
    _load_dotenv(config_path.parent)
    if not config_path.exists():
        raise ConfigError(f"No existe {config_path}. Crea uno con: python -m switchdeals init")
    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config.toml no es TOML valido: {exc}") from exc

    g_raw = raw.get("general", {})
    general = GeneralConfig(
        data_dir=str(g_raw.get("data_dir", "data")),
        timeout=_as_float(g_raw.get("timeout"), 18.0),
        retries=_as_int(g_raw.get("retries"), 2),
        delay=_as_float(g_raw.get("delay"), 0.8),
        cache_ttl=_as_int(g_raw.get("cache_ttl"), 600),
        respect_robots=bool(g_raw.get("respect_robots", True)),
        max_workers=max(1, _as_int(g_raw.get("max_workers"), 5)),
        history_days=_as_int(g_raw.get("history_days"), 180),
        allow_used=bool(g_raw.get("allow_used", False)),
        allow_marketplace=bool(g_raw.get("allow_marketplace", False)),
    )

    d_raw = raw.get("deals", {})
    deals = DealsConfig(
        min_savings_eur=_as_float(d_raw.get("min_savings_eur"), 1.00),
        digital_min_pvp=_as_float(d_raw.get("digital_min_pvp"), 14.99),
        digital_min_price=_as_float(d_raw.get("digital_min_price"), 2.99),
        digital_switch2_any_pvp=bool(d_raw.get("digital_switch2_any_pvp", True)),
        digital_filter_shovelware=bool(d_raw.get("digital_filter_shovelware", True)),
        physical_min_price=_as_float(d_raw.get("physical_min_price"), 4.99),
    )

    n_raw = raw.get("notify", {})
    token = os.environ.get("TELEGRAM_TOKEN") or expand_env(str(n_raw.get("telegram_token", "")))
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or expand_env(str(n_raw.get("telegram_chat_id", "")))
    amazon_tag = os.environ.get("AMAZON_PARTNER_TAG") or expand_env(str(n_raw.get("affiliate_amazon_tag", "")))
    prefixes = {
        str(k): expand_env(str(v))
        for k, v in (n_raw.get("affiliate_prefixes") or {}).items()
        if v
    }
    notify = NotifyConfig(
        telegram_token=token.strip(),
        telegram_chat_id=chat_id.strip(),
        send_images=bool(n_raw.get("send_images", True)),
        card_footer=str(n_raw.get("card_footer", "@OfertasSwitch")),
        delay=_as_float(n_raw.get("delay"), 1.5),
        max_physical_per_run=max(0, _as_int(n_raw.get("max_physical_per_run"), 10)),
        max_digital_per_run=max(0, _as_int(n_raw.get("max_digital_per_run"), 3)),
        digital_digest_enabled=bool(n_raw.get("digital_digest_enabled", True)),
        digital_digest_min_pending=max(1, _as_int(n_raw.get("digital_digest_min_pending"), 5)),
        digital_digest_max_items=max(1, _as_int(n_raw.get("digital_digest_max_items"), 10)),
        cooldown_hours=max(1, _as_int(n_raw.get("cooldown_hours"), 168)),
        renotify_drop_eur=max(0.01, _as_float(n_raw.get("renotify_drop_eur"), 1.00)),
        affiliate_amazon_tag=amazon_tag.strip(),
        affiliate_prefixes=prefixes,
    )

    s_raw = raw.get("sources", {})
    enabled = s_raw.get("enabled")
    if enabled is None:
        enabled = ["game", "todoconsolas", "impactgame", "mediamarkt", "eshop"]
    source_options = {
        str(k): dict(v)
        for k, v in (s_raw.get("options") or {}).items()
        if isinstance(v, dict)
    }

    feeds: list[FeedConfig] = []
    for entry in raw.get("feeds", []) or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key") or "").strip().lower()
        label = str(entry.get("label") or key).strip()
        url = expand_env(str(entry.get("url") or "")).strip()
        if not key or not url or not entry.get("enabled", True):
            continue
        feeds.append(
            FeedConfig(
                key=key,
                label=label,
                url=url,
                format=str(entry.get("format", "physical")).strip().lower(),
                file_type=str(entry.get("file_type", "auto")).strip().lower(),
                delimiter=str(entry.get("delimiter", ",")),
                enabled=True,
                fields={str(k): str(v) for k, v in (entry.get("fields") or {}).items()},
            )
        )

    return Config(
        path=config_path,
        general=general,
        deals=deals,
        notify=notify,
        sources=[str(s) for s in enabled],
        source_options=source_options,
        feeds=feeds,
    )
