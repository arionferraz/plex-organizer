from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .lock import SingleInstanceLock
from .parser import ParsedMedia, is_sample_or_extra, parse_media_path
from .plex_naming import build_movie_destination, build_tv_destination
from .subtitles import build_subtitle_plans, find_associated_subtitles
from .tmdb import TMDBClient
from .transfer import cleanup_source_directory, is_file_ready, safe_move_file

LOGGER = logging.getLogger(__name__)


@dataclass
class RunSummary:
    scanned_videos: int = 0
    moved_videos: int = 0
    moved_subtitles: int = 0
    skipped_videos: int = 0
    failed_videos: int = 0
    dry_run_videos: int = 0
    bytes_transferred: int = 0
    errors: list[str] = field(default_factory=list)


class PlexOrganizer:
    def __init__(self, config: Config, tmdb_client: TMDBClient | None = None) -> None:
        self.config = config
        self.tmdb = tmdb_client or TMDBClient(
            api_key=config.tmdb_api_key,
            language=config.tmdb_language,
            fallback_language=config.tmdb_fallback_language,
            cache_file=config.cache_file,
        )

    def _discover_videos(self) -> list[Path]:
        """Percorre source_dir coletando vídeos elegíveis, ignorando pastas protegidas e samples."""
        source_root = self.config.source_dir
        if not source_root.exists():
            raise FileNotFoundError(f"Pasta de origem não encontrada: {source_root}")

        ignored_dirs = self.config.ignored_dir_set
        video_exts = self.config.video_ext_set
        videos: list[Path] = []

        def _walk(directory: Path) -> None:
            try:
                entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
            except OSError as exc:
                LOGGER.warning("Não foi possível listar pasta '%s': %s", directory, exc)
                return

            for entry in entries:
                if entry.is_dir():
                    name_lower = entry.name.lower()
                    if name_lower in ignored_dirs or entry.name.startswith("."):
                        LOGGER.debug("Ignorando pasta protegida: %s", entry)
                        continue
                    _walk(entry)
                elif entry.is_file():
                    if entry.suffix.lower() not in video_exts:
                        continue
                    if is_sample_or_extra(entry):
                        LOGGER.debug("Ignorando arquivo de amostra/extra: %s", entry)
                        continue
                    try:
                        size = entry.stat().st_size
                    except OSError:
                        continue
                    if size < self.config.min_video_bytes:
                        LOGGER.debug(
                            "Ignorando vídeo pequeno (%d MB < %.1f MB): %s",
                            size // (1024 * 1024),
                            self.config.min_video_size_mb,
                            entry,
                        )
                        continue
                    videos.append(entry)

        _walk(source_root)
        return videos

    def _resolve_destination(self, video_path: Path, parsed: ParsedMedia) -> Path:
        if parsed.media_type == "tv":
            season = parsed.season if parsed.season is not None else 1
            episodes = parsed.episodes or [1]

            show_title = parsed.title
            show_year = parsed.year
            tmdb_id: int | None = None
            episode_title: str | None = None

            if self.tmdb.enabled:
                tv_meta = self.tmdb.search_tv(parsed.title, parsed.year)
                if tv_meta:
                    show_title = tv_meta.title
                    show_year = tv_meta.year
                    tmdb_id = tv_meta.tmdb_id
                    if self.config.include_episode_title and len(episodes) == 1:
                        episode_title = self.tmdb.get_episode_title(tmdb_id, season, episodes[0])
                else:
                    LOGGER.info("TMDB não encontrou série para '%s' (%s). Usando nome local.", parsed.title, parsed.year)

            return build_tv_destination(
                tv_dir=self.config.tv_dir,
                show_title=show_title,
                season=season,
                episodes=episodes,
                extension=video_path.suffix,
                year=show_year,
                tmdb_id=tmdb_id,
                episode_title=episode_title,
                include_tmdb_tag=self.config.include_tmdb_tag,
                include_episode_title=self.config.include_episode_title,
            )

        # Filme
        movie_title = parsed.title
        movie_year = parsed.year
        tmdb_id = None

        if self.tmdb.enabled:
            movie_meta = self.tmdb.search_movie(parsed.title, parsed.year)
            if movie_meta:
                movie_title = movie_meta.title
                movie_year = movie_meta.year
                tmdb_id = movie_meta.tmdb_id
            else:
                LOGGER.info("TMDB não encontrou filme para '%s' (%s). Usando nome local.", parsed.title, parsed.year)

        return build_movie_destination(
            movies_dir=self.config.movies_dir,
            title=movie_title,
            extension=video_path.suffix,
            year=movie_year,
            tmdb_id=tmdb_id,
            edition=parsed.edition,
            include_tmdb_tag=self.config.include_tmdb_tag,
        )

    def _check_destinations_accessible(self, dry_run: bool) -> bool:
        missing: list[Path] = []
        not_writable: list[Path] = []
        for p in (self.config.movies_dir, self.config.tv_dir):
            try:
                if not p.exists():
                    missing.append(p)
                elif not dry_run and not os.access(p, os.W_OK):
                    not_writable.append(p)
            except OSError as exc:
                LOGGER.debug("Erro ao verificar destino '%s': %s", p, exc)
                missing.append(p)

        if not missing and not not_writable:
            return True

        if dry_run:
            missing_str = ", ".join(str(p) for p in missing)
            LOGGER.warning(
                "Destino(s) inacessível(is) no momento (%s), continuando em modo DRY-RUN.",
                missing_str,
            )
            return True

        if missing:
            missing_str = ", ".join(str(p) for p in missing)
            LOGGER.warning(
                "Destino(s) inacessível(is): %s. Verifique se o NAS/montagem de rede está acessível.",
                missing_str,
            )
        if not_writable:
            nw_str = ", ".join(str(p) for p in not_writable)
            LOGGER.warning(
                "Sem permissão de escrita no(s) destino(s): %s. Verifique as permissões/montagem.",
                nw_str,
            )
        return False

    def run(self, dry_run: bool = False, use_lock: bool = True) -> RunSummary:
        summary = RunSummary()

        if use_lock:
            lock = SingleInstanceLock(self.config.lock_file)
            if not lock.acquire():
                return summary
        else:
            lock = None

        try:
            if not self.tmdb.enabled:
                LOGGER.info(
                    "TMDB API Key não configurada. Executando em modo offline (parsing local). "
                    "Configure 'tmdb_api_key' no config.json para títulos oficiais em pt-BR e tag {tmdb-id}."
                )

            if not self._check_destinations_accessible(dry_run=dry_run):
                summary.errors.append("Compartilhamento de rede do NAS indisponível.")
                return summary

            videos = self._discover_videos()
            summary.scanned_videos = len(videos)

            if not videos:
                LOGGER.info("Nenhum vídeo pronto encontrado em %s.", self.config.source_dir)
                return summary

            LOGGER.info("Encontrados %d vídeo(s) candidato(s) em %s.", len(videos), self.config.source_dir)
            touched_dirs: set[Path] = set()

            for video in videos:
                ready, reason = is_file_ready(
                    video,
                    min_age_seconds=self.config.min_file_age_seconds,
                    ignored_extensions=self.config.ignored_ext_set,
                )
                if not ready:
                    LOGGER.info("Aguardando arquivo '%s' (%s).", video.name, reason)
                    summary.skipped_videos += 1
                    continue

                parsed = parse_media_path(video, source_root=self.config.source_dir)
                destination = self._resolve_destination(video, parsed)

                LOGGER.info(
                    "[%s] %s -> %s",
                    "SÉRIE" if parsed.media_type == "tv" else "FILME",
                    video,
                    destination,
                )

                # Localiza legendas antes de mover o vídeo (para preservar a detecção de pasta de vídeo único)
                subtitle_plans = []
                if self.config.transfer_subtitles:
                    subs = find_associated_subtitles(
                        video_path=video,
                        source_root=self.config.source_dir,
                        video_extensions=self.config.video_ext_set,
                        subtitle_extensions=self.config.subtitle_ext_set,
                    )
                    subtitle_plans = build_subtitle_plans(video, destination, subs)

                result = safe_move_file(
                    source=video,
                    destination=destination,
                    chunk_size=self.config.copy_chunk_bytes,
                    verify_integrity=self.config.verify_integrity,
                    conflict_policy=self.config.conflict_policy,
                    dry_run=dry_run,
                    same_filesystem_fast_move=self.config.same_filesystem_fast_move,
                    dir_mode=self.config.dir_mode,
                    file_mode=self.config.file_mode,
                )

                if result.status == "dry_run":
                    summary.dry_run_videos += 1
                    for sp in subtitle_plans:
                        LOGGER.info("  [DRY-RUN LEGENDA] %s -> %s", sp.source.name, sp.destination.name)
                    continue

                if result.status == "skipped_exists":
                    summary.skipped_videos += 1
                    continue

                if result.status == "failed":
                    summary.failed_videos += 1
                    if result.error:
                        summary.errors.append(f"{video.name}: {result.error}")
                    continue

                # Vídeo transferido com sucesso ("moved" ou "moved_source_locked")
                summary.moved_videos += 1
                summary.bytes_transferred += result.bytes_copied
                touched_dirs.add(video.parent)

                # Transfere legendas associadas
                for sp in subtitle_plans:
                    sub_res = safe_move_file(
                        source=sp.source,
                        destination=sp.destination,
                        chunk_size=self.config.copy_chunk_bytes,
                        verify_integrity=self.config.verify_integrity,
                        conflict_policy=self.config.conflict_policy,
                        dry_run=dry_run,
                        same_filesystem_fast_move=self.config.same_filesystem_fast_move,
                        dir_mode=self.config.dir_mode,
                        file_mode=self.config.file_mode,
                    )
                    if sub_res.status in {"moved", "moved_source_locked"}:
                        summary.moved_subtitles += 1
                        summary.bytes_transferred += sub_res.bytes_copied
                        LOGGER.info("  [LEGENDA] %s -> %s", sp.source.name, sp.destination.name)

            # Limpeza de lixo residual e pastas vazias nos torrents processados
            if self.config.cleanup_empty_dirs and touched_dirs:
                for folder in touched_dirs:
                    cleanup_source_directory(
                        folder=folder,
                        source_root=self.config.source_dir,
                        ignored_dirs=self.config.ignored_dir_set,
                        video_extensions=self.config.video_ext_set,
                        min_video_bytes=self.config.min_video_bytes,
                        cleanup_junk=self.config.cleanup_junk_files,
                        dry_run=dry_run,
                    )

            LOGGER.info(
                "Resumo: %d analisado(s) | %d movido(s) | %d legenda(s) | %d ignorado(s) | %d falha(s) | %.2f MB transferidos",
                summary.scanned_videos,
                summary.moved_videos,
                summary.moved_subtitles,
                summary.skipped_videos,
                summary.failed_videos,
                summary.bytes_transferred / (1024 * 1024),
            )
            return summary
        finally:
            if lock is not None:
                lock.release()
