#!/usr/bin/env python3
from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from plex_organizer.config import load_config
from plex_organizer.organizer import PlexOrganizer


def _setup_logging(log_file: Path, verbose: bool) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Transfere e padroniza filmes e séries do qBittorrent para o Plex no NAS."
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Caminho para o arquivo config.json (padrão: ./config.json ou PLEX_ORG_CONFIG).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula toda a organização e renomeação sem copiar ou apagar arquivos.",
    )
    parser.add_argument(
        "--no-tmdb",
        action="store_true",
        help="Desativa consultas à API do TMDB nesta execução (usa apenas parsing local).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Ativa logs detalhados (DEBUG).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(args.config)

    if args.no_tmdb:
        config.tmdb_api_key = ""

    _setup_logging(config.log_file, verbose=args.verbose)
    logging.info("Iniciando Plex Organizer%s...", " (MODO DRY-RUN)" if args.dry_run else "")

    organizer = PlexOrganizer(config)
    summary = organizer.run(dry_run=args.dry_run)

    return 1 if summary.failed_videos > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
