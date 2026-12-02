from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------

def strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c))


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", strip_accents(text or "")).strip()


def slugify(text: str) -> str:
    text = strip_accents(text).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "juego"


# ---------------------------------------------------------------------------
# Precios
# ---------------------------------------------------------------------------

_CURRENCY = r"(?:€|eur\b|euros?\b)"
_PRICE_TOKEN = re.compile(r"(\d[\d\s.,]*)\s*" + _CURRENCY, re.IGNORECASE)


def to_float(raw: str | float | int | None) -> float | None:
    if isinstance(raw, (int, float)):
        val = float(raw)
        return round(val, 2) if 0 < val <= 20000 else None
    n = (raw or "").replace("\u00a0", "").replace(" ", "").strip(" .,")
    if not n:
        return None
    has_dot, has_comma = "." in n, "," in n
    if has_dot and has_comma:
        if n.rfind(",") > n.rfind("."):
            n = n.replace(".", "").replace(",", ".")
        else:
            n = n.replace(",", "")
    elif has_comma:
        n = n.replace(".", "").replace(",", ".")
    elif has_dot:
        parts = n.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3):
            n = n.replace(".", "")
    try:
        value = float(n)
    except ValueError:
        return None
    if value <= 0 or value > 20000:
        return None
    return round(value, 2)


def parse_price(text: str | None) -> float | None:
    if not text:
        return None
    match = _PRICE_TOKEN.search(text)
    return to_float(match.group(1)) if match else None


def parse_prices(text: str | None) -> list[float]:
    if not text:
        return []
    out: list[float] = []
    for match in _PRICE_TOKEN.finditer(text):
        value = to_float(match.group(1))
        if value is not None:
            out.append(value)
    return out


# ---------------------------------------------------------------------------
# Plataforma
# ---------------------------------------------------------------------------

_SWITCH2_RE = re.compile(
    r"\b(?:nintendo\s+)?switch\s*2\b|\bswitch2\b|\bnsw\s*2\b|\bnsw2\b|\bns2\b|switch-2",
    re.IGNORECASE,
)
_SWITCH_RE = re.compile(
    r"\b(?:nintendo\s+)?switch\b|\bnsw\b|juegos-switch\b|nintendo-switch\b",
    re.IGNORECASE,
)
_OTHER_PLATFORM_RE = re.compile(
    r"\b(wii\s*u|wii|3ds|2ds|nintendo\s*ds|ps5|ps4|ps3|playstation|xbox|pc\b|steam|android|ios)\b",
    re.IGNORECASE,
)


def detect_platform(*parts: str | None) -> str:
    """Devuelve 'switch2', 'switch', 'other' o 'unknown'."""
    text = clean(" ".join(p for p in parts if p)).lower()
    if _SWITCH2_RE.search(text):
        return "switch2"
    if _SWITCH_RE.search(text):
        return "switch"
    if _OTHER_PLATFORM_RE.search(text):
        return "other"
    return "unknown"


# ---------------------------------------------------------------------------
# Filtros anti-basura (fisico)
# ---------------------------------------------------------------------------

def _kw_re(words: set[str]) -> re.Pattern:
    parts = sorted((re.escape(w) for w in words), key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(parts) + r")(?:s|es)?\b", re.IGNORECASE)


NON_GAME_WORDS = {
    "guia", "guide", "libro", "book", "manga", "comic", "artbook", "arte",
    "banda sonora", "soundtrack", "vinilo", "enciclopedia", "manual", "novela",
    "cromo", "album", "calendario", "revista", "magazine", "cuaderno",
    # Packs de mejora, DLC y codigos digitales en tiendas fisicas
    "paquete de mejora", "pack de mejora", "upgrade pack", "mejora a la version",
    "actualizacion a edicion", "actualizacion", "upgrade",
    "pase de expansion", "expansion pass", "pase de temporada", "season pass",
    "dlc", "contenido adicional",
    "codigo de descarga", "codigo descargable", "clave de descarga",
    "digital code", "descarga digital", "version digital", "edicion digital",
    "codigo en caja", "code in a box", "solo codigo",
    "suscripcion", "nintendo switch online", "tarjeta prepago", "saldo eshop",
    "eshop card", "nintendo eshop",
}

ACCESSORY_WORDS = {
    "amiibo", "figura", "figure", "figuyra", "funda", "protector", "cristal templado",
    "mando", "controller", "teclado", "keyboard", "raton", "mouse",
    "auricular", "auriculares", "headset", "cascos", "headphones", "altavoz", "microfono",
    "mochila", "backpack", "bolsa de transporte", "bolsa", "estuche", "maletin", "travel case",
    "taza", "mug", "vaso", "botella", "llavero", "keychain", "poster", "cuadro",
    "camiseta", "sudadera", "gorra", "calcetines", "pijama", "peluche", "plush",
    "cable", "cargador", "charger", "base de carga", "dock", "soporte", "stand",
    "skin", "pegatina", "sticker", "tarjeta regalo", "gift card", "tarrina",
    "lampara", "reloj", "correa", "grip", "volante", "wheel", "pedales",
    "memory card", "microsd", "micro sd", "sd express", "tarjeta micro",
    "mando pro", "pro controller", "joy-con", "joycon", "camara", "webcam",
    "espada", "replica", "sable", "escudo", "casco", "estatua", "diorama", "moneda",
    "hori", "pdp", "powera", "bigben", "nacon", "turtle beach", "gioteck",
    "playtrek", "wireless", "inalambrico", "adaptador", "con volante",
    # Juguetes / coches a escala (ej. "1:18 MARIO KART WORLD") / hardware PC-movil
    "radiocontrol", "radio control", "circuito", "circuitos-y-vehiculos", "vehiculo",
    "juguete", "hot wheels", "escala", "slot", "scalextric",
    "gamepc", "sobremesa", "portatil", "monitor", "smartphone", "samsung galaxy", "iphone",
    "ipad", "tablet", "silla gaming", "escritorio", "reloj inteligente",
}

_SCALE_RE = re.compile(r"\b1\s*:\s*(?:12|14|16|18|20|24|32|43|64)\b")
_NON_GAME_RE = _kw_re(NON_GAME_WORDS)
_ACCESSORY_RE = _kw_re(ACCESSORY_WORDS)

_CONSOLE_RE = re.compile(
    r"\bconsolas?\b|\bconsole\b|\bpack\s+consola\b|\bpack\s+nintendo\s+switch\b"
    r"|^\s*nintendo\s+switch\s+(?:oled|lite|2\s*\+)",
    re.IGNORECASE,
)


def is_non_game(title: str, url: str = "") -> bool:
    return bool(_NON_GAME_RE.search(clean(f"{title} {url}")))


def is_accessory(title: str, url: str = "") -> bool:
    text = clean(f"{title} {url}")
    return bool(_ACCESSORY_RE.search(text) or _SCALE_RE.search(text))


def is_console(title: str, url: str = "") -> bool:
    text = clean(title).lower()
    if _CONSOLE_RE.search(text):
        return True
    url_low = (url or "").lower()
    if "/consolas-switch" in url_low or "/accesorios-switch" in url_low or "/repuestos-switch" in url_low:
        return True
    return False


def is_valid_physical_game(title: str, url: str = "") -> bool:
    if not title or len(title.strip()) < 3:
        return False
    if is_accessory(title, url) or is_console(title, url) or is_non_game(title, url):
        return False
    return True


def detect_condition(title: str, condition_hint: str = "") -> str:
    low = " " + clean(f"{title} {condition_hint}").lower() + " "
    if any(w in low for w in ("seminuevo", "segunda mano", "2a mano", "2ª mano", "usado", "pre-owned", "second hand")):
        return "used"
    if any(w in low for w in ("reacondicionado", "refurbished", "refurb", "km0")):
        return "refurb"
    return "new"


# ---------------------------------------------------------------------------
# Filtros anti-shovelware (Nintendo eShop digital)
# ---------------------------------------------------------------------------

SHOVELWARE_PUBLISHERS = {
    "baltoro games", "baltoro minis", "reddeer.games", "reddeer games",
    "secret.games", "17studio", "qubicgames", "pix arts", "gametry",
    "cgi lab", "cooking & publishing", "epixr games", "randomspin-games",
    "randomspin", "ocean media", "megame", "noxfall studios", "kistler studios",
    "midnight works", "entity3", "playstige interactive", "evgeniy kolpakov",
    "weakfish studio", "zakym", "dillyframe", "elushis", "aldora games",
    "chili dog interactive", "troooze", "source byte", "sora", "dezvolt",
    "interactive stone", "happy player", "two tiny dice", "crazy rocks",
    "yash future tech", "boomhits", "ultimate games", "simula m",
    "prison games", "big way", "game national", "sabec", "skunkape",
}

QUALITY_PUBLISHERS = {
    "nintendo", "capcom", "capcom europe", "square enix", "sega", "sega eur",
    "atlus", "bandai namco", "bandai namco entertainment", "ubisoft", "konami",
    "electronic arts", "ea", "2k", "2k games", "take-two", "rockstar games",
    "warner bros", "warner bros. games", "bethesda", "bethesda softworks",
    "activision", "blizzard", "microsoft", "xbox game studios", "koei tecmo",
    "koei tecmo europe", "marvelous", "marvelous europe", "nis america",
    "spike chunsoft", "level-5", "fromsoftware", "team17", "devolver digital",
    "annapurna interactive", "focus entertainment", "thq nordic", "deep silver",
    "plaion", "505 games", "cd projekt", "cd projekt red", "supergiant games",
    "team cherry", "concernedape", "chucklefish", "innersloth", "poncle",
    "playtonic", "wayforward", "inti creates", "arc system works", "snk",
    "xseed", "microids", "dotemu", "tribute games", "raw fury", "fellow traveller",
    "abylight", "red barrels", "motion twin", "yacht club games", "skybound",
    "gearbox", "private division", "humble games", "kepler interactive",
    "rebellion", "sony interactive entertainment", "lucasfilm", "disney",
    "spike chunsoft", "atlus", "pqube", "meridiem games", "tesura games",
    "astragon", "frontier developments", "paradox interactive", "klei entertainment",
    "coffee stain", "ghost ship", "thunderful", "curve games", "headup",
    "daedalic", "no more robots", "finji", "iam8bit", "fangamer", "limited run",
    "larian", "hello games", "mojang", "epic games", "riot forge", "indie.io",
    "bedtime digital", "fdg entertainment", "playdead", "nightdive", "aspyr",
    "blizzard entertainment", "codemasters", "io interactive", "remedy",
}

_SHOVELWARE_TITLE_RE = re.compile(
    r"\b(hentai|waifu|strip|ecchi|naughty|erotic|sexy\s+girls?|real\s+girls?|hot\s+girls?)\b"
    r"|\b\d+\s*-?\s*in\s*-?\s*1\b"
    r"|\b(?:aaa|ultimate|mega|super)\s+games?\s+(?:ultimate\s+)?collection\b"
    r"|\b(?:jigsaw|coloring\s+book|solitaire|mahjong|sudoku)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Popularidad y demanda (Nintendo > AAA > Destacados > Resto)
# ---------------------------------------------------------------------------

_NINTENDO_FRANCHISE_RE = re.compile(
    r"\b("
    r"zelda|mario|luigi|pokemon|leyendas\s+pokemon|metroid|donkey\s+kong|kirby|"
    r"splatoon|animal\s+crossing|pikmin|fire\s+emblem|xenoblade|smash\s+bros|"
    r"bayonetta|astral\s+chain|ring\s+fit|switch\s+sports|tomodachi|wario|yoshi|"
    r"captain\s+toad|advance\s+wars|golden\s+sun|star\s+fox|f-zero|kid\s+icarus|"
    r"hyrule\s+warriors|princess\s+peach|paper\s+mario|mario\s+kart|mario\s+party|"
    r"mario\s+tennis|mario\s+strikers|nintendo\s+world\s+championships|another\s+code|"
    r"endless\s+ocean|emio|famicom\s+detective|super\s+mario|new\s+pokemon"
    r")\b",
    re.IGNORECASE,
)

_AAA_FRANCHISE_RE = re.compile(
    r"\b("
    r"final\s+fantasy|dragon\s+quest|cyberpunk|elden\s+ring|monster\s+hunter|"
    r"resident\s+evil|persona|shin\s+megami|kingdom\s+hearts|street\s+fighter|"
    r"sonic|yakuza|like\s+a\s+dragon|ea\s+sports\s+fc|fifa|nba\s+2k|minecraft|"
    r"grand\s+theft\s+auto|gta|red\s+dead|hogwarts\s+legacy|assassin.?s\s+creed|"
    r"dark\s+souls|metal\s+gear|octopath|nier|tales\s+of|star\s+wars|lego\b|"
    r"split\s+fiction|it\s+takes\s+two|borderlands|bioshock|doom|skyrim|witcher|"
    r"diablo|overwatch|mortal\s+kombat|tekken|crash\s+bandicoot|spyro|rayman|"
    r"prince\s+of\s+persia|digimon|naruto|dragon\s+ball|one\s+piece|my\s+hero\s+academia|"
    r"little\s+nightmares|hollow\s+knight|hades|stardew\s+valley|cuphead|celeste|"
    r"dead\s+cells|balatro|undertale|terraria|ori\s+and|subnautica|vampire\s+survivors|"
    r"no\s+man.?s\s+sky|civilization|football\s+manager|just\s+dance|fc\s+2[567]|"
    r"bravely\s+default|chrono|mana\b|atelier|disgaea|castlevania|silent\s+hill|"
    r"mega\s+man|ace\s+attorney|devil\s+may\s+cry|okami|wild\s+hearts|dynasty\s+warriors|"
    r"ninja\s+gaiden|metaphor|fantasian|suikoden|trails\s+(?:in|of|through)|ys\s+[ixv]"
    r")\b",
    re.IGNORECASE,
)

AAA_PUBLISHERS = {
    "capcom", "square enix", "sega", "atlus", "bandai namco", "ubisoft",
    "konami", "electronic arts", "ea", "2k", "take-two", "rockstar",
    "warner bros", "bethesda", "activision", "blizzard", "microsoft",
    "xbox game studios", "koei tecmo", "fromsoftware", "cd projekt",
    "sony interactive", "disney", "lucasfilm", "marvelous", "nis america",
    "spike chunsoft", "level-5", "thq nordic", "deep silver", "plaion",
    "505 games", "focus entertainment", "gearbox", "larian", "mojang",
}


def popularity_tier(
    title: str,
    publisher: str | None = None,
    has_gamecard: bool = False,
) -> tuple[int, str]:
    """Clasifica la demanda/popularidad: 3=Nintendo, 2=AAA, 1=Destacado, 0=Catalogo."""
    norm_title = clean(title)
    pub_low = clean(publisher).lower()
    if pub_low == "nintendo" or _NINTENDO_FRANCHISE_RE.search(norm_title):
        return 3, "Nintendo"
    if _AAA_FRANCHISE_RE.search(norm_title) or any(p in pub_low for p in AAA_PUBLISHERS):
        return 2, "AAA"
    if has_gamecard or is_quality_publisher(publisher):
        return 1, "Destacado"
    return 0, "Catálogo"


def is_quality_publisher(publisher: str | None) -> bool:
    if not publisher:
        return False
    low = clean(publisher).lower()
    return any(q in low for q in QUALITY_PUBLISHERS)


def is_eshop_shovelware(
    title: str,
    publisher: str | None,
    price: float,
    list_price: float | None,
    *,
    platform: str = "switch",
    has_gamecard: bool = False,
    min_pvp: float = 14.99,
    min_price: float = 2.99,
    switch2_any_pvp: bool = True,
) -> bool:
    """Devuelve True si el juego de eShop parece shovelware/morralla."""
    pub_low = clean(publisher).lower()
    if pub_low and any(bad in pub_low for bad in SHOVELWARE_PUBLISHERS):
        return True
    if _SHOVELWARE_TITLE_RE.search(clean(title)):
        return True
    # Switch 2 tiene catalogo pequeno y cuidado: solo descartamos spam obvio.
    if platform == "switch2" and switch2_any_pvp:
        return False
    # Si tuvo edicion fisica (gamecard) o es de editorial conocida -> es un juego real.
    if has_gamecard or is_quality_publisher(publisher):
        return False
    # Para indies desconocidos en Switch 1, exigimos PVP y precio minimos razonables.
    pvp = list_price or price
    if pvp < min_pvp or price < min_price:
        return True
    # Descuentos >90% de editoriales desconocidas suelen ser PVP inflado artificialmente.
    if list_price and list_price > 0 and (1.0 - price / list_price) >= 0.90:
        return True
    return False


# ---------------------------------------------------------------------------
# Normalizacion de titulos y clave canonica (agrupacion entre tiendas)
# ---------------------------------------------------------------------------

_DISPLAY_NOISE_RE = re.compile(
    r"(?:^\s*(?:juego|videojuego)\s+(?:nintendo\s+)?switch(?:\s*2)?\s*[-–:]\s*)"
    r"|(?:^\s*nintendo\s+switch(?:\s*2)?\s+)"
    r"|(?:\s*[-–|]\s*(?:nintendo\s+)?switch(?:\s*2)?(?:\s+edition)?\s*$)"
    r"|(?:\s+(?:nintendo\s+)?switch(?:\s*2)?\s*$)"
    r"|(?:\s*\((?:sp|eu|uk|usa|jp|es|switch|switch\s*2|game\s*key\s*card)\)\s*)",
    re.IGNORECASE,
)

_KEY_NOISE_RE = re.compile(
    r"\b(?:nintendo\s+switch\s*2|nintendo\s+switch|switch\s*2|switch2|switch|nsw2|nsw|ns2|"
    r"edicion\s+estandar|standard\s+edition|day\s+one|fisico|physical|juego|videojuego|"
    r"sp|eu|uk|es|kc|version|edicion|edition|game\s+key\s+card|incluye\s+regalo)\b",
    re.IGNORECASE,
)


def clean_display_title(title: str) -> str:
    """Limpia prefijos/sufijos feos de tienda para mostrar el titulo bonito."""
    text = " ".join((title or "").split())
    text = text.replace("™", "").replace("®", "")
    # Aplicar hasta 2 veces por si hay prefijo + sufijo
    for _ in range(2):
        cleaned = _DISPLAY_NOISE_RE.sub(" ", text).strip(" -–:|")
        if cleaned and len(cleaned) >= 3:
            text = cleaned
    return " ".join(text.split())


def canonical_game_key(title: str, platform: str, fmt: str) -> str:
    """Clave estable para agrupar el mismo juego entre distintas tiendas."""
    base = strip_accents(title or "").lower()
    base = _KEY_NOISE_RE.sub(" ", base)
    base = re.sub(r"[^a-z0-9]+", " ", base).strip()
    tokens = [t for t in base.split() if t not in {"the", "of", "el", "la", "los", "las", "de", "del", "para"}]
    slug = "-".join(tokens[:8]) or slugify(title)
    return f"{fmt}:{platform}:{slug}"
