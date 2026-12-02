"""Genera la tarjeta visual de oferta (1080x1350) para Telegram."""

from __future__ import annotations

import hashlib
import io
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

WIDTH, HEIGHT = 1080, 1350
PADDING = 56
PANEL_TOP = 168
PANEL_HEIGHT = 600
PANEL_RADIUS = 30

BG_TOP = (10, 14, 20)
BG_BOTTOM = (20, 30, 44)
TEXT = (242, 246, 252)
MUTED = (156, 173, 194)
GREEN = (61, 220, 132)
GREEN_DARK = (18, 56, 34)
AMBER = (255, 196, 77)
AMBER_DARK = (66, 46, 14)
BLUE_SOFT = (110, 185, 255)
BLUE_DARK = (20, 44, 72)

STORE_COLORS = {
    "eshop": (230, 0, 18),         # Rojo Nintendo eShop
    "game": (243, 111, 33),
    "mediamarkt": (223, 0, 36),
    "todoconsolas": (14, 140, 255),
    "impactgame": (255, 86, 94),
    "amazon_paapi": (255, 153, 0),
    "amazon": (255, 153, 0),
    "fnac": (214, 178, 0),
    "carrefour": (0, 92, 185),
    "elcorteingles": (0, 128, 72),
    "pccomponentes": (255, 106, 0),
}

PLATFORM_LABELS = {"switch": "SWITCH", "switch2": "SWITCH 2"}
FORMAT_LABELS = {"physical": "FÍSICO", "digital": "DIGITAL"}

FONT_DIRS = [
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/System/Library/Fonts/Supplemental"),
]
FONT_FILES = {
    True: ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    False: ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
}


@dataclass
class CardData:
    title: str
    price: float
    store_label: str
    store_key: str = ""
    platform: str = "switch2"          # switch | switch2
    format: str = "physical"           # physical | digital
    list_price: float | None = None
    discount: float | None = None
    reasons: list[str] = field(default_factory=list)
    image_url: str | None = None
    image_bytes: bytes | None = None
    is_historical_low: bool = False
    condition: str = "new"


def format_eur(value: float | None) -> str:
    if value is None:
        return "-"
    text = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return text + " \u20ac"


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for directory in FONT_DIRS:
        for name in FONT_FILES[bold]:
            path = directory / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = (current + " " + word).strip()
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fit_title(draw, text: str, max_width: int, max_lines: int = 3):
    for size in (48, 44, 40, 36, 32, 28):
        font = _font(size, bold=True)
        lines = _wrap(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines
    font = _font(28, bold=True)
    lines = _wrap(draw, text, font, max_width)[:max_lines]
    if lines:
        last = lines[-1]
        while draw.textlength(last + "\u2026", font=font) > max_width and len(last) > 4:
            last = last[:-1]
        lines[-1] = last.rstrip() + "\u2026"
    return font, lines


def _gradient(width: int, height: int, top: tuple, bottom: tuple) -> Image.Image:
    image = Image.new("RGB", (1, height))
    pixels = image.load()
    for y in range(height):
        ratio = y / max(1, height - 1)
        pixels[0, y] = tuple(round(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
    return image.resize((width, height))


def _fetch_image(url: str | None, cache_dir: Path | None, timeout: int = 15) -> bytes | None:
    if not url:
        return None
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".img")
        if path.exists():
            return path.read_bytes()
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(8_000_001)
            if len(data) > 8_000_000:
                return None
    except Exception:  # noqa: BLE001
        return None
    if cache_dir is not None:
        try:
            path.write_bytes(data)
        except OSError:
            pass
    return data


def _trim_white_border(image: Image.Image, tolerance: int = 12) -> Image.Image:
    rgb = image.convert("RGB")
    width, height = rgb.size
    if width < 80 or height < 80:
        return image
    corners = [
        rgb.getpixel((2, 2)), rgb.getpixel((width - 3, 2)),
        rgb.getpixel((2, height - 3)), rgb.getpixel((width - 3, height - 3)),
    ]
    if any(min(pixel) < 235 for pixel in corners):
        return image
    gray = rgb.convert("L")
    mask = gray.point(lambda value: 255 if value < 255 - tolerance else 0)
    box = mask.getbbox()
    if not box:
        return image
    left, top, right, bottom = box
    if left > width * 0.06 and top > height * 0.06 and (width - right) > width * 0.06 and (height - bottom) > height * 0.06:
        pad_x, pad_y = int(width * 0.02), int(height * 0.02)
        return image.crop((max(0, left - pad_x), max(0, top - pad_y),
                           min(width, right + pad_x), min(height, bottom + pad_y)))
    return image


def _product_image(data: CardData, cache_dir: Path | None) -> Image.Image | None:
    raw = data.image_bytes or _fetch_image(data.image_url, cache_dir)
    if not raw:
        return None
    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except Exception:  # noqa: BLE001
        return None
    image = image.convert("RGBA")
    bg = Image.new("RGBA", image.size, (255, 255, 255, 255))
    flat = Image.alpha_composite(bg, image).convert("RGB")
    return _trim_white_border(flat)


def build_card(
    data: CardData,
    path: str | Path,
    cache_dir: str | Path | None = None,
    footer: str = "@OfertasSwitch",
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    cache = Path(cache_dir) if cache_dir else None

    canvas = _gradient(WIDTH, HEIGHT, BG_TOP, BG_BOTTOM).convert("RGB")
    accent = STORE_COLORS.get(data.store_key, (61, 220, 132))

    # Resplandor de color de la tienda arriba a la derecha
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((WIDTH - 520, -260, WIDTH + 260, 420), fill=accent + (75,))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(120))).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    # Barra superior
    draw.rectangle((0, 0, WIDTH, 9), fill=accent)

    # Pill 1: Tienda
    pill_font = _font(30, bold=True)
    store_text = data.store_label.upper()
    sw = draw.textlength(store_text, font=pill_font)
    x = PADDING
    draw.rounded_rectangle((x, 56, x + sw + 46, 114), radius=29, fill=accent)
    store_fg = (255, 255, 255) if sum(accent) < 420 else (12, 14, 18)
    draw.text((x + 23, 66), store_text, font=pill_font, fill=store_fg)
    x += sw + 46 + 14

    # Pill 2: Plataforma (SWITCH / SWITCH 2)
    plat_text = PLATFORM_LABELS.get(data.platform, data.platform.upper())
    pw = draw.textlength(plat_text, font=pill_font)
    plat_bg = (198, 22, 42) if data.platform == "switch2" else (32, 44, 60)
    plat_fg = (255, 255, 255) if data.platform == "switch2" else TEXT
    draw.rounded_rectangle((x, 56, x + pw + 40, 114), radius=29, fill=plat_bg)
    draw.text((x + 20, 66), plat_text, font=pill_font, fill=plat_fg)
    x += pw + 40 + 14

    # Pill 3: Formato (FISICO / DIGITAL)
    fmt_text = FORMAT_LABELS.get(data.format, data.format.upper())
    fw = draw.textlength(fmt_text, font=pill_font)
    fmt_bg = AMBER_DARK if data.format == "physical" else BLUE_DARK
    fmt_fg = AMBER if data.format == "physical" else BLUE_SOFT
    draw.rounded_rectangle((x, 56, x + fw + 40, 114), radius=29, fill=fmt_bg)
    draw.text((x + 20, 66), fmt_text, font=pill_font, fill=fmt_fg)

    # Badge derecho: MINIMO o OFERTA
    badge_font = _font(26, bold=True)
    badge_label = "MÍNIMO" if data.is_historical_low else "OFERTA"
    bw = draw.textlength(badge_label, font=badge_font)
    bx2 = WIDTH - PADDING
    bx1 = bx2 - bw - 38
    if bx1 > x + fw + 48:
        draw.rounded_rectangle((bx1, 58, bx2, 112), radius=27, fill=GREEN_DARK)
        draw.text((bx1 + 19, 69), badge_label, font=badge_font, fill=GREEN)

    # Panel de portada
    shadow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (PADDING + 6, PANEL_TOP + 14, WIDTH - PADDING + 6, PANEL_TOP + PANEL_HEIGHT + 14),
        radius=PANEL_RADIUS,
        fill=(0, 0, 0, 155),
    )
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(24))).convert("RGB")
    draw = ImageDraw.Draw(canvas)
    panel = (PADDING, PANEL_TOP, WIDTH - PADDING, PANEL_TOP + PANEL_HEIGHT)
    draw.rounded_rectangle(panel, radius=PANEL_RADIUS, fill=(255, 255, 255))

    product = _product_image(data, cache)
    inner = (panel[0] + 38, panel[1] + 34, panel[2] - 38, panel[3] - 34)
    if product is not None:
        fitted = ImageOps.contain(product, (inner[2] - inner[0], inner[3] - inner[1]), Image.LANCZOS)
        canvas.paste(
            fitted,
            ((panel[0] + panel[2] - fitted.width) // 2, (panel[1] + panel[3] - fitted.height) // 2),
        )
    else:
        ph_font = _font(48, bold=True)
        lines = _wrap(draw, data.title, ph_font, inner[2] - inner[0])[:4]
        y = panel[1] + 150
        for line in lines:
            draw.text(((panel[0] + panel[2]) // 2, y), line, font=ph_font, fill=(70, 82, 96), anchor="ma")
            y += 62

    # Precio principal
    price_text = format_eur(data.price)
    price_size = 146
    price_font = _font(price_size, bold=True)
    while draw.textlength(price_text, font=price_font) > 740 and price_size > 88:
        price_size -= 8
        price_font = _font(price_size, bold=True)
    price_y = PANEL_TOP + PANEL_HEIGHT + 28
    draw.text((PADDING, price_y), price_text, font=price_font, fill=TEXT)

    price_bottom = price_y + price_size + 18
    meta_font = _font(36, bold=False)
    sub_label = f"en {data.store_label} · {'Edición física' if data.format == 'physical' else 'Descarga eShop'}"
    draw.text((PADDING, price_bottom + 8), sub_label, font=meta_font, fill=MUTED)

    # PVP tachado y % descuento
    if data.list_price and data.list_price > data.price:
        old_text = format_eur(data.list_price)
        old_font = _font(44, bold=False)
        old_w = draw.textlength(old_text, font=old_font)
        ox = WIDTH - PADDING - old_w
        oy = price_y + 68
        draw.text((ox, oy), old_text, font=old_font, fill=MUTED)
        box = draw.textbbox((ox, oy), old_text, font=old_font)
        mid = (box[1] + box[3]) // 2
        draw.line((box[0], mid, box[2], mid), fill=MUTED, width=4)
        pct = data.discount if data.discount is not None else round((1 - data.price / data.list_price) * 100, 1)
        if pct > 0:
            disc_font = _font(40, bold=True)
            disc_text = f"-{pct:.0f}%" if pct >= 1 else f"-{pct:.1f}%".replace(".", ",")
            dw = draw.textlength(disc_text, font=disc_font)
            dx2 = WIDTH - PADDING
            draw.rounded_rectangle(
                (dx2 - dw - 34, price_bottom - 12, dx2, price_bottom + 44),
                radius=22,
                fill=GREEN_DARK,
            )
            draw.text((dx2 - dw - 17, price_bottom - 4), disc_text, font=disc_font, fill=GREEN)

    # Titulo del juego
    title_font, title_lines = _fit_title(draw, data.title, WIDTH - PADDING * 2, max_lines=3)
    ty = 1068
    for line in title_lines:
        draw.text((PADDING, ty), line, font=title_font, fill=TEXT)
        ty += int(title_font.size * 1.18)

    # Motivos destacados
    if data.reasons:
        reason_font = _font(28, bold=True)
        reason = "  ·  ".join(data.reasons[:2])
        if draw.textlength(reason, font=reason_font) > WIDTH - PADDING * 2:
            reason = data.reasons[0]
        draw.text((PADDING, min(ty + 8, 1252)), reason, font=reason_font, fill=GREEN)

    # Pie
    footer_font = _font(26, bold=False)
    draw.text((PADDING, HEIGHT - 56), footer, font=footer_font, fill=(104, 120, 138))
    draw.text(
        (WIDTH - PADDING, HEIGHT - 56),
        datetime.now().strftime("%d/%m/%Y"),
        font=footer_font,
        fill=(104, 120, 138),
        anchor="ra",
    )

    canvas.save(target, "JPEG", quality=90, optimize=True)
    return target
