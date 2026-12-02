import gzip
import unittest

from switchdeals.config import FeedConfig
from switchdeals.sources.affiliate_feed import AffiliateFeedSource
from switchdeals.sources.eshop import EshopSource
from switchdeals.sources.game import GameSource
from switchdeals.sources.impactgame import ImpactGameSource
from switchdeals.sources.mediamarkt import MediaMarktSource
from switchdeals.sources.todoconsolas import TodoConsolasSource


class SourcesParserTests(unittest.TestCase):
    def test_eshop_computes_missing_regular_price(self):
        src = EshopSource()
        doc = {
            "fs_id": "12345",
            "title": "SOMA – Nintendo Switch™ 2 Edition",
            "url": "/es-es/Juegos/SOMA-12345.html",
            "system_names_txt": ["Nintendo Switch 2"],
            "system_type": ["nintendoswitch2"],
            "publisher": "Abylight",
            "price_discounted_f": 5.79,
            "price_regular_f": 0.0,
            "price_discount_percentage_f": 80.0,
            "image_url_h2x1_s": "//cdn.nintendo.com/soma.jpg",
        }
        offer = src._doc_to_offer(doc)
        self.assertIsNotNone(offer)
        self.assertEqual(offer.platform, "switch2")
        self.assertEqual(offer.format, "digital")
        self.assertAlmostEqual(offer.list_price, 28.95, places=1)
        self.assertEqual(offer.discount_pct, 80.0)
        self.assertTrue(offer.image.startswith("https://"))

    def test_eshop_skips_switch2_upgrade_pack_sku(self):
        src = EshopSource()
        upgrade_doc = {
            "fs_id": "3116045",
            "title": "Xenoblade Chronicles: Definitive Edition",
            "url": "/es-es/Juegos/Nintendo-Switch-2-Edition/Xenoblade-Chronicles-Definitive-Edition-Nintendo-Switch-2-Edition-3116045.html",
            "system_names_txt": ["Nintendo Switch 2"],
            "system_type": ["nintendoswitch2"],
            "publisher": "Nintendo",
            "price_discounted_f": 6.99,
            "price_regular_f": 9.99,
            "price_discount_percentage_f": 30.0,
        }
        self.assertIsNone(src._doc_to_offer(upgrade_doc))

    def test_impactgame_wc_json(self):
        src = ImpactGameSource()
        items = [
            {
                "id": 999,
                "name": "Cyberpunk 2077 &#8211; Ultimate Edition SWITCH 2",
                "type": "simple",
                "permalink": "https://www.impactgame.es/producto/cyberpunk-switch-2/",
                "is_in_stock": True,
                "is_purchasable": True,
                "prices": {"price": "4690", "sale_price": "4690", "regular_price": "6490", "currency_minor_unit": 2},
                "images": [{"src": "https://www.impactgame.es/img/cp2077.jpg"}],
            },
            {
                "id": 1000,
                "name": "Cyberpunk 2077 PS5",
                "type": "simple",
                "permalink": "https://www.impactgame.es/producto/cyberpunk-ps5/",
                "is_in_stock": True,
                "is_purchasable": True,
                "prices": {"price": "3290", "sale_price": "3290", "regular_price": "5490", "currency_minor_unit": 2},
            },
        ]
        offers = src.parse_products(items, "switch2")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].price, 46.90)
        self.assertEqual(offers[0].list_price, 64.90)
        self.assertEqual(offers[0].platform, "switch2")
        self.assertTrue(offers[0].in_stock)

    def test_game_article_listing(self):
        html = """
        <article>
          <a href="/animal-crossing-new-horizons-nintendo-switch/169067">
            <img alt="Animal Crossing: New Horizons Nintendo Switch"
                 src="/_next/image?url=https%3A%2F%2Fmedia.game.es%2FCOVERV2%2F3D_L%2F169%2F169067.png&amp;w=256&amp;q=75"/>
          </a>
          <span>Nintendo Switch</span>
          <span>Precio recomendado 59,95€</span>
          <span>49,99€</span>
          <span>Mín. últimos 30 días: 44,99€</span>
          <button>Añadir</button>
        </article>
        <article>
          <a href="/game-bolsa-transporte-switch2/248594">
            <img alt="GAME Bolsa de transporte para Switch2" src="https://media.game.es/x.png"/>
          </a>
          <span>Precio recomendado 17,99€</span><span>14,99€</span>
        </article>
        """
        offers = GameSource().parse_listing(html)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].price, 49.99)
        self.assertEqual(offers[0].list_price, 59.95)
        self.assertEqual(offers[0].image, "https://media.game.es/COVERV2/3D_L/169/169067.png")
        self.assertTrue(offers[0].in_stock)

    def test_todoconsolas_listing(self):
        html = """
        <article class="product-miniature">
          <a class="product-thumbnail" href="/juegos-switch-2/123-mario-kart-world.html">
            <img data-src="https://www.todoconsolas.com/img/mkw.jpg"/>
          </a>
          <h3 class="product-title">Mario Kart World Switch 2 (SP)</h3>
          <div class="product-price">77,95 € <span class="old-price">PVPR 89,99 €</span></div>
        </article>
        """
        offers = TodoConsolasSource().parse_listing(html, default_platform="switch2")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].price, 77.95)
        self.assertEqual(offers[0].list_price, 89.99)
        self.assertEqual(offers[0].platform, "switch2")

    def test_mediamarkt_jsonld_with_apollo_strike(self):
        html = """
        <script type="application/ld+json">
        {"@type":"ItemList","itemListElement":[{"@type":"ListItem","item":{
          "@type":"Product","name":"Nintendo Switch 2 Donkey Kong Bananza",
          "url":"https://www.mediamarkt.es/es/product/_nintendo-switch-2-donkey-kong-bananza-1598260.html",
          "image":"https://assets.mmsrg.com/dk.jpg",
          "offers":{"@type":"Offer","price":64.99,"priceCurrency":"EUR"}
        }}]}
        </script>
        <script>
        "CofrOnlineStatusFeature:Media:es:1598260":{"isAvailableAndBuyable":true},
        "CofrDeliveryFeature:Media:es:1598260":{"isProductOfTypeMarketplace":false},
        "CofrPriceFeature:x":{"__typename":"CofrPriceFeature","id":"Media:es:1598260","isProductOfTypeMarketplace":false,"price":{"amount":64.99},"strikePrice":{"amount":79.99}}, "NextObj":{}
        </script>
        """
        offers = MediaMarktSource().parse_listing(html)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].price, 64.99)
        self.assertEqual(offers[0].list_price, 79.99)
        self.assertTrue(offers[0].in_stock)
        self.assertFalse(offers[0].marketplace)

    def test_affiliate_feed_csv_gzip(self):
        csv_data = (
            "product_name,aw_deep_link,search_price,rrp_price,in_stock,merchant_category,merchant_image_url\n"
            "Mario Kart World Nintendo Switch 2,https://awin.example/mkw,72.90,89.99,1,Videojuegos Switch 2,https://img/mkw.jpg\n"
            "Funda Protectora Nintendo Switch 2,https://awin.example/funda,9.99,14.99,1,Accesorios Switch 2,https://img/f.jpg\n"
            "Zelda Breath of the Wild Switch,https://awin.example/zelda,44.90,59.99,0,Videojuegos Switch,https://img/z.jpg\n"
        ).encode("utf-8")
        feed = FeedConfig(key="fnac", label="Fnac", url="https://feed.example/fnac.csv.gz")
        src = AffiliateFeedSource(feed)
        rows = src._rows_from_bytes(gzip.compress(csv_data))
        offers = src.parse_rows(rows)
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0].store, "fnac")
        self.assertEqual(offers[0].price, 72.90)
        self.assertTrue(offers[0].in_stock)
        self.assertFalse(offers[1].in_stock)


if __name__ == "__main__":
    unittest.main()
