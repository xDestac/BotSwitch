import tempfile
import unittest
from pathlib import Path

from switchdeals.card import CardData, build_card
from switchdeals.config import Config, DealsConfig, GeneralConfig, NotifyConfig
from switchdeals.models import CatalogOffer, DealCandidate
from switchdeals.notify import apply_affiliate_url, format_caption, format_digital_digest


class NotifyAndCardTests(unittest.TestCase):
    def test_caption_includes_format_alternatives_and_hashtags(self):
        offer = CatalogOffer(
            store="todoconsolas",
            store_label="TodoConsolas",
            title="Mario Kart World",
            url="https://www.todoconsolas.com/mkw",
            price=67.95,
            list_price=89.99,
            platform="switch2",
            format="physical",
            canonical_key="physical:switch2:mario-kart-world",
        )
        cand = DealCandidate(
            offer=offer,
            offer_id=1,
            is_historical_low=True,
            alternatives=[("GAME", 69.99), ("MediaMarkt", 74.99)],
        )
        caption = format_caption(cand, offer.url)
        self.assertIn("67,95 €", caption)
        self.assertIn("89,99 €", caption)
        self.assertIn("Físico", caption)
        self.assertIn("Mínimo histórico", caption)
        self.assertIn("GAME 69,99 €", caption)
        self.assertIn("#Switch2 #Fisico", caption)

    def test_affiliate_url_rewriting(self):
        cfg = Config(
            path=Path("config.toml"),
            general=GeneralConfig(),
            deals=DealsConfig(),
            notify=NotifyConfig(affiliate_amazon_tag="ofertasswitch-21"),
            sources=[],
            source_options={},
            feeds=[],
        )
        out = apply_affiliate_url(cfg, "amazon_paapi", "https://www.amazon.es/dp/B0F2N6V24N")
        self.assertIn("tag=ofertasswitch-21", out)

    def test_build_card_physical_and_digital(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = build_card(
                CardData(
                    title="Mario Kart World",
                    price=67.95,
                    list_price=89.99,
                    discount=24.5,
                    store_label="TodoConsolas",
                    store_key="todoconsolas",
                    platform="switch2",
                    format="physical",
                    is_historical_low=True,
                ),
                Path(td) / "phys.jpg",
            )
            p2 = build_card(
                CardData(
                    title="WILD HEARTS S",
                    price=16.49,
                    list_price=49.99,
                    discount=67.0,
                    store_label="Nintendo eShop",
                    store_key="eshop",
                    platform="switch2",
                    format="digital",
                ),
                Path(td) / "dig.jpg",
            )
            self.assertTrue(p1.exists() and p1.stat().st_size > 5000)
            self.assertTrue(p2.exists() and p2.stat().st_size > 5000)

    def test_digital_digest_groups_by_popularity_order(self):
        cfg = Config(
            path=Path("config.toml"),
            general=GeneralConfig(),
            deals=DealsConfig(),
            notify=NotifyConfig(),
            sources=[],
            source_options={},
            feeds=[],
        )
        d1 = DealCandidate(
            offer=CatalogOffer(
                store="eshop", store_label="Nintendo eShop", title="Super Mario Odyssey",
                url="https://nintendo.com/mario", price=39.99, list_price=59.99,
                platform="switch", format="digital", canonical_key="digital:switch:mario",
            ),
            offer_id=1, tier=3, tier_label="Nintendo",
        )
        d2 = DealCandidate(
            offer=CatalogOffer(
                store="eshop", store_label="Nintendo eShop", title="WILD HEARTS S",
                url="https://nintendo.com/whs", price=16.49, list_price=49.99,
                platform="switch2", format="digital", canonical_key="digital:switch2:whs",
            ),
            offer_id=2, tier=2, tier_label="AAA",
        )
        text = format_digital_digest(cfg, [d1, d2])
        self.assertIn("Nintendo", text)
        self.assertIn("AAA y Grandes Lanzamientos", text)
        self.assertLess(text.index("Super Mario Odyssey"), text.index("WILD HEARTS S"))


if __name__ == "__main__":
    unittest.main()
