import tempfile
import unittest
from pathlib import Path

from switchdeals.config import Config, DealsConfig, GeneralConfig, NotifyConfig
from switchdeals.db import CatalogDB
from switchdeals.engine import _passes_quality, select_for_telegram
from switchdeals.models import CatalogOffer, DealCandidate


def _make_config(tmp: Path) -> Config:
    return Config(
        path=tmp / "config.toml",
        general=GeneralConfig(data_dir=str(tmp / "data")),
        deals=DealsConfig(min_savings_eur=1.00),
        notify=NotifyConfig(
            max_physical_per_run=5,
            max_digital_per_run=2,
            digital_digest_enabled=True,
            digital_digest_min_pending=3,
            digital_digest_max_items=5,
            cooldown_hours=168,
            renotify_drop_eur=1.00,
        ),
        sources=[],
        source_options={},
        feeds=[],
    )


class DbAndEngineTests(unittest.TestCase):
    def test_cooldown_per_canonical_key_and_drop_renotifies(self):
        with tempfile.TemporaryDirectory() as td:
            db = CatalogDB(Path(td) / "catalog.sqlite3")
            key = "physical:switch2:mario-kart-world"
            self.assertTrue(db.should_notify(key, 74.90))
            db.mark_notified(key, "todoconsolas", 74.90, "https://a")
            # Mismo precio en otra tienda -> NO repetir
            self.assertFalse(db.should_notify(key, 74.90))
            # Bajada insignificante (10 centimos) -> NO repetir
            self.assertFalse(db.should_notify(key, 74.80))
            # Bajada real (>= 0.50 EUR) -> SI avisar
            self.assertTrue(db.should_notify(key, 72.90))
            db.close()

    def test_physical_priority_and_digital_dosing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _make_config(tmp)
            db = CatalogDB(tmp / "catalog.sqlite3")

            cands = []
            for i in range(6):
                o = CatalogOffer(
                    store="eshop", store_label="Nintendo eShop", title=f"Digital Game {i}",
                    url=f"https://eshop/{i}", price=9.99, list_price=29.99,
                    platform="switch", format="digital", canonical_key=f"digital:switch:d{i}",
                )
                cands.append(DealCandidate(offer=o, offer_id=i + 1, tier=2 if i < 2 else 1, score=2000 - i))
            for i in range(2):
                o = CatalogOffer(
                    store="game", store_label="GAME", title=f"Physical Game {i}",
                    url=f"https://game/{i}", price=49.99, list_price=51.99,
                    platform="switch2", format="physical", canonical_key=f"physical:switch2:p{i}",
                )
                cands.append(DealCandidate(offer=o, offer_id=100 + i, tier=3, score=13000 - i))

            selected, digest = select_for_telegram(cfg, db, cands, dry_run=False)
            # 2 fisicos (prioridad absoluta) + max 2 digitales en tarjetas
            self.assertEqual(len(selected), 4)
            self.assertEqual([c.offer.format for c in selected], ["physical", "physical", "digital", "digital"])
            # Los 4 digitales restantes (>= min_pending=3) pasan al resumen agrupado
            self.assertEqual(len(digest), 4)
            db.close()

    def test_quality_filters_out_of_stock_and_anomalies(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _make_config(Path(td))
            out = CatalogOffer(
                store="game", store_label="GAME", title="Zelda", url="https://game/1",
                price=49.99, list_price=59.99, platform="switch", format="physical", in_stock=False,
            )
            self.assertFalse(_passes_quality(out, cfg))
            anomaly = CatalogOffer(
                store="amazon", store_label="Amazon", title="Zelda Switch 2", url="https://amz/1",
                price=9.99, list_price=79.99, platform="switch2", format="physical", in_stock=True,
            )
            self.assertFalse(_passes_quality(anomaly, cfg))
            small_discount = CatalogOffer(
                store="todoconsolas", store_label="TodoConsolas", title="Mario Kart World", url="https://tc/1",
                price=87.95, list_price=89.99, platform="switch2", format="physical", in_stock=True,
            )
            self.assertTrue(_passes_quality(small_discount, cfg))


if __name__ == "__main__":
    unittest.main()
