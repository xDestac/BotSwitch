import unittest

from switchdeals.parsing import (
    canonical_game_key,
    clean_display_title,
    detect_condition,
    detect_platform,
    is_eshop_shovelware,
    is_valid_physical_game,
    parse_price,
    parse_prices,
    popularity_tier,
)


class ParsingTests(unittest.TestCase):
    def test_prices(self):
        self.assertEqual(parse_price("Precio 49,95 €"), 49.95)
        self.assertEqual(parse_price("1.299,99 €"), 1299.99)
        self.assertEqual(parse_prices("49,99€ Antes 59,95€"), [49.99, 59.95])

    def test_platform_detection(self):
        self.assertEqual(detect_platform("Mario Kart World Switch 2 (SP)"), "switch2")
        self.assertEqual(detect_platform("Zelda Echoes of Wisdom Nintendo Switch"), "switch")
        self.assertEqual(detect_platform("Cyberpunk 2077 PS5"), "other")
        self.assertEqual(detect_platform("Unknown Game"), "unknown")

    def test_rejects_previous_false_positives(self):
        # Falsos chollos reales que entraban en el bot antiguo:
        self.assertFalse(
            is_valid_physical_game(
                "The Legend of Zelda: Tears of the Kingdom | Paquete de mejora a la versión Nintendo Switch 2 - Código de descarga"
            )
        )
        self.assertFalse(
            is_valid_physical_game(
                "Mario Kart World Standard | Nintendo Switch 2 - Código de descarga"
            )
        )
        self.assertFalse(
            is_valid_physical_game(
                "1:18 MARIO KART WORLD MARIO (4)",
                "https://www.fnac.es/1-18-MARIO-KART-WORLD-MARIO-4-Circuitos-y-vehiculos/a13574157",
            )
        )
        self.assertFalse(is_valid_physical_game("GAME GM-34933 Bolsa de transporte Roja para Switch2"))
        self.assertFalse(is_valid_physical_game("Consola Nintendo Switch OLED Blanca"))
        self.assertFalse(is_valid_physical_game("Nintendo Switch Nickelodeon Kart Racers Bundle (con volante)"))

    def test_accepts_real_games_including_multi_game_packs(self):
        self.assertTrue(is_valid_physical_game("Super Mario Galaxy + Super Mario Galaxy 2 Nintendo Switch"))
        self.assertTrue(is_valid_physical_game("Leyendas Pokemon Z-A + Megadimension Switch 2 (SP)"))
        self.assertTrue(is_valid_physical_game("LEGO Batman El Legado del Caballero Oscuro Deluxe Switch 2"))
        self.assertTrue(is_valid_physical_game("Animal Crossing: New Horizons Nintendo Switch"))

    def test_condition_detection(self):
        self.assertEqual(detect_condition("Metroid Prime 4 - Seminuevo"), "used")
        self.assertEqual(detect_condition("Zelda Reacondicionado"), "refurb")
        self.assertEqual(detect_condition("Mario Kart World"), "new")

    def test_eshop_anti_shovelware(self):
        # Shovelware con PVP inflado -> rechazado
        self.assertTrue(is_eshop_shovelware("Hentai Collection 4-in-1", "Secret.Games", 1.99, 39.99))
        self.assertTrue(is_eshop_shovelware("AAA Games Ultimate Collection", "Baltoro Games", 1.99, 79.99))
        self.assertTrue(is_eshop_shovelware("Cozy Life Collection", "REDDEER.GAMES", 2.99, 49.99))
        self.assertTrue(is_eshop_shovelware("Random Tiny Game", "Unknown Indie", 0.99, 4.99))
        # Juegos reales -> aceptados
        self.assertFalse(is_eshop_shovelware("Hollow Knight", "Team Cherry", 7.49, 14.99))
        self.assertFalse(is_eshop_shovelware("Super Mario Odyssey", "Nintendo", 39.99, 59.99, has_gamecard=True))
        self.assertFalse(is_eshop_shovelware("WILD HEARTS S", "KOEI TECMO EUROPE", 16.49, 49.99, platform="switch2"))
        self.assertFalse(is_eshop_shovelware("SOMA – Nintendo Switch 2 Edition", "Abylight", 5.79, 28.95, platform="switch2"))

    def test_canonical_key_matches_across_stores(self):
        k1 = canonical_game_key("Mario Kart World Switch 2 (SP)", "switch2", "physical")
        k2 = canonical_game_key("Nintendo Switch 2 Mario Kart World", "switch2", "physical")
        k3 = canonical_game_key("Juego Nintendo Switch 2 - Mario Kart World", "switch2", "physical")
        self.assertEqual(k1, k2)
        self.assertEqual(k2, k3)
        self.assertEqual(clean_display_title("Mario Kart World Switch 2 (SP)"), "Mario Kart World")
        self.assertEqual(clean_display_title("Nintendo Switch 2 Donkey Kong Bananza"), "Donkey Kong Bananza")

    def test_popularity_tiers(self):
        self.assertEqual(popularity_tier("Mario Kart World")[0], 3)
        self.assertEqual(popularity_tier("The Legend of Zelda: Echoes of Wisdom", "Nintendo")[0], 3)
        self.assertEqual(popularity_tier("Final Fantasy VII Rebirth", "Square Enix")[0], 2)
        self.assertEqual(popularity_tier("Cyberpunk 2077 Ultimate Edition")[0], 2)
        self.assertEqual(popularity_tier("Some Physical Indie", "Indie Co", has_gamecard=True)[0], 1)
        self.assertEqual(popularity_tier("Obscure Indie", "Small Studio")[0], 0)


if __name__ == "__main__":
    unittest.main()
