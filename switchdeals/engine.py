from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .config import Config
from .db import CatalogDB
from .http import FetchError, HttpClient, RobotsDisallowed, StoreBlocked
from .models import CatalogOffer, DealCandidate, RunSummary, SourceHealth
from .parsing import is_eshop_shovelware, is_quality_publisher, popularity_tier
from .sources import build_sources
from .sources.base import Source


def make_client(config: Config, no_cache: bool = False) -> HttpClient:
    g = config.general
    return HttpClient(
        timeout=g.timeout,
        retries=g.retries,
        delay=g.delay,
        cache_dir=config.data_path("cache"),
        cache_ttl=0 if no_cache else g.cache_ttl,
        respect_robots=g.respect_robots,
    )


def _passes_quality(offer: CatalogOffer, config: Config) -> bool:
    """Filtros de calidad para evitar basura, agotados o shovelware."""
    if not offer.in_stock:
        return False
    if offer.condition != "new" and not config.general.allow_used:
        return False
    if offer.marketplace and not config.general.allow_marketplace:
        return False
    if offer.format == "physical":
        if offer.price < config.deals.physical_min_price:
            return False
        # Guardia anti-anomalias: un juego fisico de Switch 2 < 12 EUR con >80% dto
        # suele ser un error de ficha o paquete de mejora camuflado.
        if offer.platform == "switch2" and offer.price < 12.0 and (offer.discount_pct or 0) >= 80.0:
            return False
    elif offer.format == "digital" and config.deals.digital_filter_shovelware:
        if is_eshop_shovelware(
            offer.title,
            offer.publisher,
            offer.price,
            offer.list_price,
            platform=offer.platform,
            has_gamecard=offer.has_gamecard,
            min_pvp=config.deals.digital_min_pvp,
            min_price=config.deals.digital_min_price,
            switch2_any_pvp=config.deals.digital_switch2_any_pvp,
        ):
            return False
    return True


def _score_candidate(cand: DealCandidate) -> float:
    """Puntua un chollo: FISICO >> DIGITAL y dentro de cada formato
    Nintendo > AAA > Destacados > Resto, destacando Switch 2 y minimos."""
    offer = cand.offer
    score = 0.0
    # 1. Prioridad absoluta al formato FISICO (stock limitado)
    score += 10000.0 if offer.format == "physical" else 1000.0
    # 2. Demanda / popularidad: Nintendo (3) > AAA (2) > Destacado (1) > Catalogo (0)
    score += cand.tier * 1000.0
    # 3. Switch 2 por delante dentro de la misma categoria
    if offer.platform == "switch2":
        score += 250.0
    # 4. Minimo historico / bajada nueva
    if cand.is_historical_low:
        score += 120.0
    if cand.is_price_drop:
        score += 80.0
    # 5. Magnitud de la rebaja (% y euros)
    if offer.discount_pct:
        score += min(offer.discount_pct, 85.0) * 1.5
    if offer.list_price and offer.list_price > offer.price:
        score += min(offer.list_price - offer.price, 40.0)
    if offer.format == "digital" and offer.has_gamecard:
        score += 40.0
    return round(score, 2)


def _fetch_one(source: Source, client: HttpClient) -> tuple[Source, list[CatalogOffer], float, str]:
    t0 = time.monotonic()
    try:
        items = source.fetch_catalog(client)
        return source, items, time.monotonic() - t0, ""
    except (RobotsDisallowed, StoreBlocked, FetchError, ValueError, KeyError) as exc:
        return source, [], time.monotonic() - t0, str(exc)
    except Exception as exc:  # noqa: BLE001
        return source, [], time.monotonic() - t0, f"Error inesperado: {exc}"


def check_sources(config: Config, mode: str = "all", only: list[str] | None = None) -> list[SourceHealth]:
    """Comprueba en paralelo la salud y velocidad de cada fuente."""
    sources = build_sources(config, mode=mode, only=only)
    client = make_client(config, no_cache=True)
    results: list[SourceHealth] = []
    workers = min(config.general.max_workers, max(1, len(sources)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_fetch_one, src, client) for src in sources]
        for fut in as_completed(futures):
            src, items, dt, err = fut.result()
            ok = (not err) and len(items) > 0
            detail = err or (f"{len(items)} juegos leidos" if items else "0 juegos (revisar selectores)")
            results.append(SourceHealth(src.key, src.label, src.format, ok, len(items), round(dt, 2), detail))
    order = {s.key: i for i, s in enumerate(sources)}
    results.sort(key=lambda r: order.get(r.source, 999))
    return results


def discover_and_rank(
    config: Config,
    db: CatalogDB,
    *,
    mode: str = "all",
    only: list[str] | None = None,
    no_cache: bool = False,
    verbose: bool = True,
) -> tuple[RunSummary, list[DealCandidate]]:
    """Escanea en paralelo todas las fuentes, guarda en SQLite y devuelve los chollos rankeados."""
    t0 = time.monotonic()
    summary = RunSummary(mode=mode)
    sources = build_sources(config, mode=mode, only=only)
    if not sources:
        summary.errors.append("No hay fuentes activas para el modo seleccionado.")
        return summary, []

    client = make_client(config, no_cache=no_cache)
    run_id = db.start_run(mode)

    fetched: list[tuple[Source, list[CatalogOffer], float, str]] = []
    workers = min(config.general.max_workers, max(1, len(sources)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_fetch_one, src, client) for src in sources]
        for fut in as_completed(futures):
            fetched.append(fut.result())

    # Orden estable segun config.sources
    order = {s.key: i for i, s in enumerate(sources)}
    fetched.sort(key=lambda item: order.get(item[0].key, 999))

    # Guardar en SQLite y recopilar candidatos frescos de ESTA ejecucion.
    raw_candidates: list[tuple[CatalogOffer, int, float | None]] = []
    for src, items, dt, err in fetched:
        if err:
            summary.sources_failed += 1
            summary.errors.append(f"{src.label}: {err}")
            db.record_source_result(src.key, ok=False, items=0, error=err)
            summary.source_stats[src.key] = {"label": src.label, "ok": False, "items": 0, "elapsed": round(dt, 2), "error": err}
            if verbose:
                print(f"  [ERROR] {src.label:<16} ({dt:4.1f}s) -> {err[:120]}")
            continue

        summary.sources_ok += 1
        summary.offers_scanned += len(items)
        saved_map = db.upsert_offers(src.key, items)
        summary.offers_saved += len(saved_map)
        db.record_source_result(src.key, ok=True, items=len(items))
        summary.source_stats[src.key] = {"label": src.label, "ok": True, "items": len(items), "elapsed": round(dt, 2)}

        if verbose:
            discounted = sum(1 for o in items if o.discount_pct and o.discount_pct > 0)
            warn = "  [AVISO: 0 anuncios]" if not items else ""
            print(f"  [OK]    {src.label:<16} ({dt:4.1f}s) -> {len(items):>4} juegos ({discounted} con descuento){warn}")

        for offer in items:
            info = saved_map.get(offer.url)
            if info:
                raw_candidates.append((offer, info[0], info[1]))

    # Filtrar y agrupar por canonical_key (quedandonos con la oferta mas barata por juego+plat+formato)
    min_sav = config.deals.min_savings_eur
    best_by_key: dict[str, DealCandidate] = {}
    for offer, offer_id, prev_price in raw_candidates:
        if not _passes_quality(offer, config):
            continue

        savings_pvp = (offer.list_price - offer.price) if (offer.list_price and offer.list_price > offer.price) else 0.0
        drop_prev = (prev_price - offer.price) if (prev_price is not None and prev_price > offer.price) else 0.0
        has_discount = savings_pvp >= min_sav - 1e-6
        is_drop = drop_prev >= min_sav - 1e-6
        if not (has_discount or is_drop):
            continue

        stats = db.key_history_stats(offer.canonical_key, days=config.general.history_days)
        is_low = (
            stats["lowest"] is not None
            and stats["samples"] >= 4
            and stats["span_days"] >= 7
            and offer.price <= stats["lowest"] + 0.01
        )

        tier, tier_label = popularity_tier(offer.title, offer.publisher, offer.has_gamecard)
        reasons: list[str] = []
        if is_low:
            reasons.append("Mínimo histórico")
        if is_drop and prev_price:
            reasons.append(f"Bajada desde {prev_price:.2f} €".replace(".", ","))
        if offer.format == "physical":
            reasons.append("Edición física")

        cand = DealCandidate(
            offer=offer,
            offer_id=offer_id,
            previous_price=prev_price,
            lowest_price=stats["lowest"],
            history_samples=stats["samples"],
            history_span_days=stats["span_days"],
            is_historical_low=is_low,
            is_price_drop=is_drop,
            tier=tier,
            tier_label=tier_label,
            reasons=reasons,
        )
        cand.score = _score_candidate(cand)

        existing = best_by_key.get(offer.canonical_key)
        if existing is None or offer.price < existing.offer.price or (
            offer.price == existing.offer.price and cand.score > existing.score
        ):
            best_by_key[offer.canonical_key] = cand

    # Enriquecer con precios alternativos de otras tiendas para la comparativa en Telegram
    candidates = list(best_by_key.values())
    for cand in candidates:
        if cand.offer.format == "physical":
            cand.alternatives = db.alternatives_for(cand.offer.canonical_key, cand.offer.store)

    candidates.sort(key=lambda c: (-c.score, c.offer.price))
    summary.deals_found = len(candidates)
    summary.elapsed = round(time.monotonic() - t0, 2)
    db.finish_run(
        run_id,
        summary.sources_ok,
        summary.sources_failed,
        summary.offers_scanned,
        summary.deals_found,
        0,
        "; ".join(summary.errors),
    )
    return summary, candidates


def select_for_telegram(
    config: Config,
    db: CatalogDB,
    candidates: list[DealCandidate],
    *,
    dry_run: bool = False,
) -> tuple[list[DealCandidate], list[DealCandidate]]:
    """Devuelve (tarjetas_individuales, resumen_digital).

    - Fisico (prioridad absoluta): sale en tarjetas individuales ordenado por
      Nintendo > AAA > Destacados > Resto.
    - Digital (Opcion B): top N en tarjetas individuales + 1 mensaje resumen
      agrupado cuando hay muchas ofertas pendientes en eShop.
    """
    physical: list[DealCandidate] = []
    digital: list[DealCandidate] = []

    for cand in candidates:
        offer = cand.offer
        if not dry_run and not db.should_notify(
            offer.canonical_key,
            offer.price,
            cooldown_hours=config.notify.cooldown_hours,
            renotify_drop_eur=config.notify.renotify_drop_eur,
        ):
            continue
        if offer.format == "physical":
            physical.append(cand)
        else:
            digital.append(cand)

    selected_physical = physical[: config.notify.max_physical_per_run]
    selected_digital_cards = digital[: config.notify.max_digital_per_run]
    remaining_digital = digital[config.notify.max_digital_per_run :]

    digest_digital: list[DealCandidate] = []
    if (
        config.notify.digital_digest_enabled
        and len(remaining_digital) >= config.notify.digital_digest_min_pending
    ):
        digest_digital = remaining_digital[: config.notify.digital_digest_max_items]

    return selected_physical + selected_digital_cards, digest_digital
