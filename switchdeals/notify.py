from __future__ import annotations

import html
import urllib.parse
from pathlib import Path

from .card import CardData, build_card, format_eur
from .config import Config
from .db import CatalogDB
from .models import DealCandidate
from .parsing import slugify
from .telegram import Telegram, TelegramError

PLATFORM_LABELS = {"switch": "Nintendo Switch", "switch2": "Nintendo Switch 2"}


def apply_affiliate_url(config: Config, store: str, url: str) -> str:
    """Inyecta tag de afiliado de Amazon o prefijo de red de afiliados si esta configurado."""
    if not url:
        return url
    if store in ("amazon", "amazon_paapi") and config.notify.affiliate_amazon_tag:
        parts = urllib.parse.urlsplit(url)
        qs = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
        qs["tag"] = [config.notify.affiliate_amazon_tag]
        new_query = urllib.parse.urlencode(qs, doseq=True)
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, ""))
    prefix = config.notify.affiliate_prefixes.get(store)
    if prefix:
        return prefix + urllib.parse.quote(url, safe="")
    return url


def format_caption(cand: DealCandidate, buy_url: str, max_len: int = 1000) -> str:
    offer = cand.offer
    title = html.escape(offer.title)
    store = html.escape(offer.store_label)
    platform = PLATFORM_LABELS.get(offer.platform, offer.platform)
    fmt_tag = "💿 Físico" if offer.format == "physical" else "🎮 Digital (eShop)"

    price_line = f"💶 <b>{format_eur(offer.price)}</b>"
    if offer.list_price and offer.list_price > offer.price:
        pct = offer.discount_pct or round((1.0 - offer.price / offer.list_price) * 100.0, 1)
        pct_str = f"-{pct:.0f}%" if pct >= 1 else f"-{pct:.1f}%".replace(".", ",")
        price_line += f"  ·  <s>{format_eur(offer.list_price)}</s>  ·  <b>{pct_str}</b>"

    lines = [
        f"<b>{title}</b>",
        "",
        price_line,
        f"🏪 {store}  ·  {platform}  ·  {fmt_tag}",
    ]

    badges: list[str] = []
    if cand.is_historical_low:
        badges.append("Mínimo histórico")
    if cand.is_price_drop and cand.previous_price:
        badges.append(f"Bajada desde {format_eur(cand.previous_price)}")
    if badges:
        lines.append("🔥 " + "  ·  ".join(html.escape(b) for b in badges))

    if cand.alternatives:
        alts = " · ".join(f"{html.escape(s)} {format_eur(p)}" for s, p in cand.alternatives[:2])
        lines.append(f"📊 Otras tiendas: {alts}")

    plat_hash = "#Switch2" if offer.platform == "switch2" else "#Switch"
    fmt_hash = "#Fisico" if offer.format == "physical" else "#eShop"
    lines.append("")
    lines.append(f'👉 <a href="{html.escape(buy_url)}">Ver oferta en {store}</a>')
    lines.append(f"{plat_hash} {fmt_hash}")

    caption = "\n".join(lines)
    if len(caption) > max_len:
        excess = len(caption) - max_len + 1
        cut = max(12, len(title) - excess)
        lines[0] = f"<b>{title[:cut].rstrip()}…</b>"
        caption = "\n".join(lines)
    return caption[:max_len]


def build_card_for(config: Config, cand: DealCandidate, out_dir: Path) -> tuple[Path, bytes]:
    offer = cand.offer
    card_reasons = [r for r in cand.reasons if r != "Edición física"]
    data = CardData(
        title=offer.title,
        price=offer.price,
        store_label=offer.store_label,
        store_key=offer.store,
        platform=offer.platform,
        format=offer.format,
        list_price=offer.list_price,
        discount=offer.discount_pct,
        reasons=card_reasons,
        image_url=offer.image,
        is_historical_low=cand.is_historical_low,
        condition=offer.condition,
    )
    fname = f"{offer.format}-{offer.platform}-{offer.store}-{slugify(offer.title)[:36]}.jpg"
    path = build_card(
        data,
        out_dir / fname,
        cache_dir=config.data_path("cache", "images"),
        footer=config.notify.card_footer,
    )
    return path, path.read_bytes()


def format_digital_digest(config: Config, deals: list[DealCandidate], max_len: int = 3900) -> str:
    """Resumen agrupado de rebajas eShop ordenado: Nintendo -> AAA -> Destacados -> Resto."""
    groups = [
        (3, "🔴 <b>Nintendo</b>"),
        (2, "⭐ <b>AAA y Grandes Lanzamientos</b>"),
        (1, "🎯 <b>Destacados</b>"),
        (0, "🎮 <b>Más ofertas en eShop</b>"),
    ]
    lines = ["🔥 <b>Resumen de rebajas en Nintendo eShop</b>", ""]
    for tier_num, header in groups:
        bucket = [c for c in deals if c.tier == tier_num]
        if not bucket:
            continue
        lines.append(header)
        for cand in bucket:
            o = cand.offer
            buy_url = apply_affiliate_url(config, o.store, o.url)
            plat = "Switch 2" if o.platform == "switch2" else "Switch"
            title = html.escape(o.title[:52])
            price_str = format_eur(o.price)
            extra = ""
            if o.list_price and o.list_price > o.price:
                pct = o.discount_pct or round((1.0 - o.price / o.list_price) * 100.0, 1)
                pct_str = f"-{pct:.0f}%" if pct >= 1 else f"-{pct:.1f}%".replace(".", ",")
                extra = f" <s>{format_eur(o.list_price)}</s> (<b>{pct_str}</b>)"
            lines.append(
                f'• <a href="{html.escape(buy_url)}">{title}</a> [{plat}] — <b>{price_str}</b>{extra}'
            )
        lines.append("")
    lines.append("#Switch #Switch2 #eShop")
    text = "\n".join(lines).strip()
    return text[:max_len]


def publish_deals(
    config: Config,
    db: CatalogDB,
    deals: list[DealCandidate],
    *,
    digest_deals: list[DealCandidate] | None = None,
    dry_run: bool = False,
) -> tuple[int, list[str]]:
    """Envia tarjetas individuales + resumen digital opcional. Devuelve (enviados, log)."""
    digest_deals = digest_deals or []
    if not deals and not digest_deals:
        return 0, ["Sin ofertas nuevas que publicar."]

    out_dir = config.data_path("cards")
    log: list[str] = []
    token = config.notify.telegram_token
    chat_id = config.notify.telegram_chat_id

    if dry_run or not token or not chat_id:
        for cand in deals:
            offer = cand.offer
            path, _ = build_card_for(config, cand, out_dir)
            pct = f" (-{offer.discount_pct:.0f}%)" if offer.discount_pct else ""
            log.append(
                f"[tarjeta] [{offer.format.upper():<8} {offer.platform:<7} {cand.tier_label:<9}] "
                f"{offer.title[:40]:<40} {format_eur(offer.price):>9}{pct} en {offer.store_label} -> {path.name}"
            )
        if digest_deals:
            log.append(f"[resumen eShop] {len(digest_deals)} juegos agrupados en 1 mensaje:")
            for cand in digest_deals:
                o = cand.offer
                pct = f" (-{o.discount_pct:.0f}%)" if o.discount_pct else ""
                log.append(
                    f"   • [{o.platform:<7} {cand.tier_label:<9}] {o.title[:42]:<42} {format_eur(o.price):>9}{pct}"
                )
        if not dry_run and (not token or not chat_id):
            log.append("Telegram sin configurar: define TELEGRAM_TOKEN y TELEGRAM_CHAT_ID.")
        return 0, log

    bot = Telegram(token, chat_id, delay=config.notify.delay)
    sent = 0
    for cand in deals:
        offer = cand.offer
        buy_url = apply_affiliate_url(config, offer.store, offer.url)
        caption = format_caption(cand, buy_url)
        btn_icon = "🛒" if offer.format == "physical" else "🎮"
        buttons = [(f"{btn_icon} Comprar en {offer.store_label}", buy_url)]

        try:
            if config.notify.send_images:
                path, image = build_card_for(config, cand, out_dir)
                bot.send_photo(image, caption, buttons=buttons, filename=path.name)
                log.append(f"Telegram OK: {offer.title[:46]} -> {format_eur(offer.price)} ({offer.store_label})")
            else:
                bot.send_message(caption, buttons=buttons, preview=True)
                log.append(f"Telegram OK (texto): {offer.title[:46]} -> {format_eur(offer.price)}")
            db.mark_notified(offer.canonical_key, offer.store, offer.price, offer.url)
            sent += 1
        except Exception as exc:  # noqa: BLE001
            log.append(f"Telegram fallo con foto ({exc}); reintentando como texto")
            try:
                bot.send_message(caption, buttons=buttons, preview=True)
                db.mark_notified(offer.canonical_key, offer.store, offer.price, offer.url)
                sent += 1
                log.append(f"Telegram OK (fallback texto): {offer.title[:46]}")
            except TelegramError as exc2:
                log.append(f"Telegram fallo definitivo en {offer.title[:40]}: {exc2}")

    if digest_deals:
        digest_text = format_digital_digest(config, digest_deals)
        try:
            bot.send_message(digest_text, preview=False)
            for cand in digest_deals:
                o = cand.offer
                db.mark_notified(o.canonical_key, o.store, o.price, o.url)
            sent += 1
            log.append(f"Telegram OK: Resumen eShop con {len(digest_deals)} juegos")
        except TelegramError as exc:
            log.append(f"Telegram fallo en Resumen eShop: {exc}")

    return sent, log
