from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .card import format_eur
from .config import DEFAULT_CONFIG, ConfigError, load_config
from .db import CatalogDB
from .engine import check_sources, discover_and_rank, select_for_telegram
from .notify import publish_deals


def _setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _db(config) -> CatalogDB:
    return CatalogDB(config.data_path("catalog.sqlite3"))


def cmd_init(args) -> int:
    path = Path(args.config)
    if path.exists() and not args.force:
        print(f"Ya existe {path}. Usa --force para sobrescribirlo.")
        return 1
    path.write_text(DEFAULT_CONFIG, encoding="utf-8")
    config = load_config(path)
    db = _db(config)
    db.close()
    print(f"Creado {path} y base de datos en {config.data_path('catalog.sqlite3')}")
    return 0


def cmd_doctor(args) -> int:
    config = load_config(args.config)
    print(f"Comprobando fuentes ({args.mode})...")
    results = check_sources(config, mode=args.mode, only=args.source)
    ok_count = 0
    for r in results:
        tag = "OK  " if r.ok else "FAIL"
        if r.ok:
            ok_count += 1
        print(f"  [{tag}] {r.label:<16} ({r.format:<8}) {r.elapsed:4.1f}s -> {r.detail}")
    print(f"\nResultado: {ok_count}/{len(results)} fuentes operativas.")
    return 0 if ok_count > 0 else 1


def cmd_run(args) -> int:
    config = load_config(args.config)
    db = _db(config)
    try:
        print(f"Escaneando catalogo ({args.mode})...")
        summary, candidates = discover_and_rank(
            config,
            db,
            mode=args.mode,
            only=args.source,
            no_cache=args.no_cache,
            verbose=True,
        )
        phys_deals = sum(1 for c in candidates if c.offer.format == "physical")
        dig_deals = sum(1 for c in candidates if c.offer.format == "digital")
        print(
            f"\nResumen: {summary.offers_scanned} juegos escaneados en {summary.elapsed:.1f}s | "
            f"{summary.deals_found} ofertas validas ({phys_deals} fisicas, {dig_deals} digitales)"
        )

        if args.notify or args.dry_run:
            selected, digest = select_for_telegram(config, db, candidates, dry_run=args.dry_run)
            sent, log = publish_deals(config, db, selected, digest_deals=digest, dry_run=args.dry_run)
            for line in log:
                print("  " + line)
            if not args.dry_run:
                print(f"Publicados {sent} mensajes en Telegram.")
        else:
            # Mostrar top 15 ofertas descubiertas en consola
            _print_candidates(candidates[:15])
        return 0 if summary.sources_ok > 0 else 1
    finally:
        db.close()


def _print_candidates(candidates) -> None:
    if not candidates:
        print("Sin ofertas encontradas.")
        return
    print(f"\n{'FMT':<8} {'PLAT':<8} {'PRECIO':>9} {'PVP':>9} {'DTO':>5}  {'TIENDA':<15} JUEGO")
    print("-" * 108)
    for c in candidates:
        o = c.offer
        fmt = "FÍSICO" if o.format == "physical" else "eShop"
        plat = "Switch 2" if o.platform == "switch2" else "Switch"
        dto = f"-{o.discount_pct:.0f}%" if o.discount_pct else "-"
        pvp = format_eur(o.list_price) if o.list_price else "-"
        print(f"{fmt:<8} {plat:<8} {format_eur(o.price):>9} {pvp:>9} {dto:>5}  {o.store_label:<15} {o.title[:48]}")


def cmd_deals(args) -> int:
    config = load_config(args.config)
    db = _db(config)
    try:
        rows = db.active_deals(fmt=args.format, platform=args.platform, limit=args.limit)
        if not rows:
            print("No hay ofertas guardadas. Ejecuta primero: python -m switchdeals run")
            return 0
        print(f"{'FMT':<8} {'PLAT':<8} {'PRECIO':>9} {'PVP':>9} {'DTO':>5}  {'TIENDA':<15} JUEGO")
        print("-" * 108)
        for r in rows:
            fmt = "FÍSICO" if r["format"] == "physical" else "eShop"
            plat = "Switch 2" if r["platform"] == "switch2" else "Switch"
            dto = f"-{r['discount_pct']:.0f}%" if r["discount_pct"] else "-"
            pvp = format_eur(r["list_price"]) if r["list_price"] else "-"
            print(f"{fmt:<8} {plat:<8} {format_eur(r['price']):>9} {pvp:>9} {dto:>5}  {r['store_label']:<15} {r['title'][:48]}")
        print(f"\nMostrando {len(rows)} ofertas activas.")
        return 0
    finally:
        db.close()


def cmd_preview(args) -> int:
    config = load_config(args.config)
    db = _db(config)
    try:
        _, candidates = discover_and_rank(config, db, mode=args.mode, only=args.source, verbose=True)
        # Coger mezcla equilibrada de fisico y digital para vista previa
        phys = [c for c in candidates if c.offer.format == "physical"][: max(1, args.limit // 2 + args.limit % 2)]
        dig = [c for c in candidates if c.offer.format == "digital"][: max(1, args.limit // 2)]
        sample = (phys + dig)[: args.limit]
        _, log = publish_deals(config, db, sample, dry_run=True)
        print("\nTarjetas generadas en data/cards/:")
        for line in log:
            print("  " + line)
        return 0
    finally:
        db.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="switchdeals",
        description="Bot automatico de ofertas de Nintendo Switch y Switch 2 (fisico y eShop)",
    )
    parser.add_argument("--config", default="config.toml", help="Ruta a config.toml")
    parser.add_argument("--version", action="version", version=f"switchdeals {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Crea config.toml y la base de datos")
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_doc = sub.add_parser("doctor", help="Comprueba salud y velocidad de cada fuente")
    p_doc.add_argument("--mode", choices=["all", "physical", "digital"], default="all")
    p_doc.add_argument("--source", action="append", help="Probar solo una fuente concreta")
    p_doc.set_defaults(func=cmd_doctor)

    p_run = sub.add_parser("run", help="Escanea catalogo y opcionalmente publica en Telegram")
    p_run.add_argument("--mode", choices=["all", "physical", "digital"], default="all")
    p_run.add_argument("--source", action="append", help="Escanear solo una fuente concreta")
    p_run.add_argument("--notify", action="store_true", help="Enviar ofertas nuevas a Telegram")
    p_run.add_argument("--dry-run", action="store_true", help="Generar tarjetas sin enviar a Telegram")
    p_run.add_argument("--no-cache", action="store_true", help="Ignorar cache HTTP local")
    p_run.set_defaults(func=cmd_run)

    p_deals = sub.add_parser("deals", help="Muestra las mejores ofertas guardadas en SQLite")
    p_deals.add_argument("--format", choices=["all", "physical", "digital"], default="all")
    p_deals.add_argument("--platform", choices=["all", "switch", "switch2"], default="all")
    p_deals.add_argument("--limit", type=int, default=30)
    p_deals.set_defaults(func=cmd_deals)

    p_prev = sub.add_parser("preview", help="Genera tarjetas de ejemplo sin enviar a Telegram")
    p_prev.add_argument("--mode", choices=["all", "physical", "digital"], default="all")
    p_prev.add_argument("--source", action="append")
    p_prev.add_argument("--limit", type=int, default=6)
    p_prev.set_defaults(func=cmd_preview)

    return parser


def main(argv: list[str] | None = None) -> int:
    _setup_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigError as exc:
        print(f"Error de configuracion: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrumpido.", file=sys.stderr)
        return 130
