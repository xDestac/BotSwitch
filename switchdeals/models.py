from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class CatalogOffer:
    """Una oferta descubierta en el catalogo de una tienda fisica o digital."""

    store: str
    store_label: str
    title: str
    url: str
    price: float
    platform: str                        # switch | switch2
    format: str = "physical"             # physical | digital
    list_price: float | None = None
    discount_pct: float | None = None
    currency: str = "EUR"
    in_stock: bool = True
    condition: str = "new"               # new | used | refurb
    image: str | None = None
    publisher: str | None = None
    has_gamecard: bool = False           # eShop: tuvo edicion fisica en cartucho
    marketplace: bool = False            # vendedor externo (MediaMarkt, etc.)
    product_id: str | None = None
    canonical_key: str = ""
    fetched_at: str = field(default_factory=utcnow)

    def __post_init__(self) -> None:
        if self.list_price is not None and self.list_price <= self.price:
            self.list_price = None
        if self.discount_pct is None and self.list_price and self.list_price > self.price:
            self.discount_pct = round((1.0 - self.price / self.list_price) * 100.0, 1)


@dataclass
class DealCandidate:
    """Oferta valida enriquecida con historico y lista para rankear/publicar."""

    offer: CatalogOffer
    offer_id: int
    previous_price: float | None = None
    lowest_price: float | None = None
    history_samples: int = 0
    history_span_days: int = 0
    is_historical_low: bool = False
    is_price_drop: bool = False
    alternatives: list[tuple[str, float]] = field(default_factory=list)
    tier: int = 0                        # 3=Nintendo, 2=AAA, 1=Destacado, 0=Catalogo
    tier_label: str = "Catálogo"
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)


@dataclass
class SourceHealth:
    source: str
    label: str
    format: str
    ok: bool
    items: int = 0
    elapsed: float = 0.0
    detail: str = ""


@dataclass
class RunSummary:
    mode: str
    sources_ok: int = 0
    sources_failed: int = 0
    offers_scanned: int = 0
    offers_saved: int = 0
    deals_found: int = 0
    notified: int = 0
    elapsed: float = 0.0
    source_stats: dict[str, dict] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    notification_log: list[str] = field(default_factory=list)
