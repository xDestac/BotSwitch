from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import CatalogOffer, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_key TEXT NOT NULL,
    store TEXT NOT NULL,
    store_label TEXT NOT NULL,
    format TEXT NOT NULL DEFAULT 'physical',
    platform TEXT NOT NULL DEFAULT 'switch',
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    price REAL NOT NULL,
    list_price REAL,
    discount_pct REAL,
    currency TEXT NOT NULL DEFAULT 'EUR',
    in_stock INTEGER NOT NULL DEFAULT 1,
    condition TEXT NOT NULL DEFAULT 'new',
    image TEXT,
    publisher TEXT,
    has_gamecard INTEGER NOT NULL DEFAULT 0,
    marketplace INTEGER NOT NULL DEFAULT 0,
    product_id TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE (store, url)
);

CREATE INDEX IF NOT EXISTS idx_offers_key ON offers(canonical_key, active);
CREATE INDEX IF NOT EXISTS idx_offers_store ON offers(store, active);
CREATE INDEX IF NOT EXISTS idx_offers_fmt_plat ON offers(format, platform, active);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id INTEGER NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    price REAL NOT NULL,
    list_price REAL,
    observed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_history_offer ON price_history(offer_id, observed_at);

CREATE TABLE IF NOT EXISTS notifications (
    canonical_key TEXT PRIMARY KEY,
    last_store TEXT NOT NULL,
    last_price REAL NOT NULL,
    last_url TEXT NOT NULL,
    notified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    sources_ok INTEGER NOT NULL DEFAULT 0,
    sources_failed INTEGER NOT NULL DEFAULT 0,
    offers_scanned INTEGER NOT NULL DEFAULT 0,
    deals_found INTEGER NOT NULL DEFAULT 0,
    notified INTEGER NOT NULL DEFAULT 0,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS source_status (
    source TEXT PRIMARY KEY,
    last_ok TEXT,
    checked_at TEXT,
    items_last_run INTEGER NOT NULL DEFAULT 0,
    zero_streak INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
"""


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


class CatalogDB:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        self.conn.close()

    # -- ofertas e historico ----------------------------------------------
    def upsert_offers(self, store: str, offers: list[CatalogOffer]) -> dict[str, tuple[int, float | None]]:
        """Guarda/actualiza ofertas de una fuente.

        Devuelve {url: (offer_id, previous_price)} para detectar bajadas reales
        respecto al ultimo precio conocido en base de datos.
        """
        now = utcnow()
        result: dict[str, tuple[int, float | None]] = {}
        seen_urls: list[str] = []

        for offer in offers:
            row = self.conn.execute(
                "SELECT id, price FROM offers WHERE store = ? AND url = ?",
                (store, offer.url),
            ).fetchone()
            previous_price: float | None = None
            if row is None:
                cur = self.conn.execute(
                    """
                    INSERT INTO offers (
                        canonical_key, store, store_label, format, platform, title, url,
                        price, list_price, discount_pct, currency, in_stock, condition,
                        image, publisher, has_gamecard, marketplace, product_id,
                        first_seen, last_seen, active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (
                        offer.canonical_key, store, offer.store_label, offer.format,
                        offer.platform, offer.title, offer.url, offer.price,
                        offer.list_price, offer.discount_pct, offer.currency,
                        int(offer.in_stock), offer.condition, offer.image,
                        offer.publisher, int(offer.has_gamecard), int(offer.marketplace),
                        offer.product_id, now, now,
                    ),
                )
                offer_id = int(cur.lastrowid)
                self._record_history(offer_id, offer.price, offer.list_price, now, force=True)
            else:
                offer_id = int(row["id"])
                previous_price = float(row["price"])
                self.conn.execute(
                    """
                    UPDATE offers SET
                        canonical_key = ?, store_label = ?, format = ?, platform = ?,
                        title = ?, price = ?, list_price = ?, discount_pct = ?,
                        in_stock = ?, condition = ?, image = COALESCE(?, image),
                        publisher = COALESCE(?, publisher), has_gamecard = ?,
                        marketplace = ?, product_id = COALESCE(?, product_id),
                        last_seen = ?, active = 1
                    WHERE id = ?
                    """,
                    (
                        offer.canonical_key, offer.store_label, offer.format,
                        offer.platform, offer.title, offer.price, offer.list_price,
                        offer.discount_pct, int(offer.in_stock), offer.condition,
                        offer.image, offer.publisher, int(offer.has_gamecard),
                        int(offer.marketplace), offer.product_id, now, offer_id,
                    ),
                )
                self._record_history(offer_id, offer.price, offer.list_price, now, force=False)
            seen_urls.append(offer.url)
            result[offer.url] = (offer_id, previous_price)

        # Solo desactivar ausentes si la fuente devolvio datos en esta pasada.
        if seen_urls:
            placeholders = ",".join("?" for _ in seen_urls)
            self.conn.execute(
                f"UPDATE offers SET active = 0 WHERE store = ? AND active = 1 AND url NOT IN ({placeholders})",
                [store, *seen_urls],
            )
        self.conn.commit()
        return result

    def _record_history(
        self, offer_id: int, price: float, list_price: float | None, observed_at: str, force: bool
    ) -> None:
        if not force:
            last = self.conn.execute(
                "SELECT price, observed_at FROM price_history WHERE offer_id = ? ORDER BY id DESC LIMIT 1",
                (offer_id,),
            ).fetchone()
            if last is not None:
                same = abs(float(last["price"]) - float(price)) < 0.01
                stamp = _parse_ts(last["observed_at"])
                recent = stamp is not None and (datetime.now(timezone.utc) - stamp) < timedelta(hours=12)
                if same and recent:
                    return
        self.conn.execute(
            "INSERT INTO price_history (offer_id, price, list_price, observed_at) VALUES (?, ?, ?, ?)",
            (offer_id, price, list_price, observed_at),
        )

    def key_history_stats(self, canonical_key: str, days: int = 180) -> dict:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        rows = self.conn.execute(
            """
            SELECT h.price, h.observed_at
            FROM price_history h
            JOIN offers o ON o.id = h.offer_id
            WHERE o.canonical_key = ? AND h.observed_at >= ?
            ORDER BY h.observed_at
            """,
            (canonical_key, since),
        ).fetchall()
        if not rows:
            return {"lowest": None, "samples": 0, "span_days": 0}
        prices = [float(r["price"]) for r in rows]
        first = _parse_ts(rows[0]["observed_at"])
        last = _parse_ts(rows[-1]["observed_at"])
        span = max(0, (last - first).days) if (first and last) else 0
        return {"lowest": round(min(prices), 2), "samples": len(prices), "span_days": span}

    def alternatives_for(self, canonical_key: str, exclude_store: str) -> list[tuple[str, float]]:
        """Otras tiendas activas en stock que venden el mismo juego + plataforma + formato."""
        rows = self.conn.execute(
            """
            SELECT store_label, MIN(price) AS best_price
            FROM offers
            WHERE canonical_key = ? AND active = 1 AND in_stock = 1
              AND condition = 'new' AND store != ?
            GROUP BY store_label
            ORDER BY best_price ASC
            LIMIT 3
            """,
            (canonical_key, exclude_store),
        ).fetchall()
        return [(str(r["store_label"]), float(r["best_price"])) for r in rows]

    def active_deals(
        self,
        *,
        fmt: str = "all",
        platform: str = "all",
        limit: int = 40,
    ) -> list[dict]:
        query = """
            SELECT * FROM offers
            WHERE active = 1 AND in_stock = 1 AND condition = 'new'
              AND discount_pct IS NOT NULL AND discount_pct > 0
        """
        params: list = []
        if fmt in ("physical", "digital"):
            query += " AND format = ?"
            params.append(fmt)
        if platform in ("switch", "switch2"):
            query += " AND platform = ?"
            params.append(platform)
        query += """
            ORDER BY
                CASE format WHEN 'physical' THEN 0 ELSE 1 END,
                CASE platform WHEN 'switch2' THEN 0 ELSE 1 END,
                discount_pct DESC,
                price ASC
            LIMIT ?
        """
        params.append(limit)
        return [dict(r) for r in self.conn.execute(query, params).fetchall()]

    # -- cooldown por (juego, plataforma, formato) ------------------------
    def should_notify(
        self,
        canonical_key: str,
        price: float,
        *,
        cooldown_hours: int = 168,
        renotify_drop_eur: float = 0.50,
    ) -> bool:
        row = self.conn.execute(
            "SELECT last_price, notified_at FROM notifications WHERE canonical_key = ?",
            (canonical_key,),
        ).fetchone()
        if row is None:
            return True
        # Si ha bajado de verdad respecto al ultimo precio avisado -> avisar de nuevo al instante.
        if float(price) <= float(row["last_price"]) - renotify_drop_eur:
            return True
        stamp = _parse_ts(row["notified_at"])
        if stamp is None:
            return True
        return (datetime.now(timezone.utc) - stamp) >= timedelta(hours=cooldown_hours)

    def mark_notified(self, canonical_key: str, store: str, price: float, url: str) -> None:
        self.conn.execute(
            """
            INSERT INTO notifications (canonical_key, last_store, last_price, last_url, notified_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(canonical_key) DO UPDATE SET
                last_store = excluded.last_store,
                last_price = excluded.last_price,
                last_url = excluded.last_url,
                notified_at = excluded.notified_at
            """,
            (canonical_key, store, price, url, utcnow()),
        )
        self.conn.commit()

    # -- salud de fuentes y runs ------------------------------------------
    def record_source_result(self, source: str, ok: bool, items: int = 0, error: str = "") -> None:
        now = utcnow()
        if ok:
            self.conn.execute(
                """
                INSERT INTO source_status (source, last_ok, checked_at, items_last_run, zero_streak, error_count, last_error)
                VALUES (?, ?, ?, ?, ?, 0, NULL)
                ON CONFLICT(source) DO UPDATE SET
                    last_ok = excluded.last_ok,
                    checked_at = excluded.checked_at,
                    items_last_run = excluded.items_last_run,
                    zero_streak = CASE WHEN excluded.items_last_run = 0 THEN source_status.zero_streak + 1 ELSE 0 END,
                    error_count = 0,
                    last_error = NULL
                """,
                (source, now, now, items, 1 if items == 0 else 0),
            )
        else:
            self.conn.execute(
                """
                INSERT INTO source_status (source, last_ok, checked_at, items_last_run, zero_streak, error_count, last_error)
                VALUES (?, NULL, ?, 0, 0, 1, ?)
                ON CONFLICT(source) DO UPDATE SET
                    checked_at = excluded.checked_at,
                    items_last_run = 0,
                    error_count = source_status.error_count + 1,
                    last_error = excluded.last_error
                """,
                (source, now, error[:500]),
            )
        self.conn.commit()

    def source_statuses(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM source_status ORDER BY source").fetchall()
        return [dict(r) for r in rows]

    def start_run(self, mode: str) -> int:
        cur = self.conn.execute("INSERT INTO runs (mode, started_at) VALUES (?, ?)", (mode, utcnow()))
        self.conn.commit()
        return int(cur.lastrowid)

    def finish_run(
        self,
        run_id: int,
        sources_ok: int,
        sources_failed: int,
        offers_scanned: int,
        deals_found: int,
        notified: int,
        detail: str = "",
    ) -> None:
        self.conn.execute(
            """
            UPDATE runs SET finished_at = ?, sources_ok = ?, sources_failed = ?,
                offers_scanned = ?, deals_found = ?, notified = ?, detail = ?
            WHERE id = ?
            """,
            (utcnow(), sources_ok, sources_failed, offers_scanned, deals_found, notified, detail[:4000], run_id),
        )
        self.conn.commit()
