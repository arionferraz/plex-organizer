from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_IGNORED_DIRS = [
    "temp",
    "plex_organizer",
    ".git",
    "$RECYCLE.BIN",
    "System Volume Information",
    "@eaDir",
    ".Trash-1000",
    "lost+found",
]
DEFAULT_IGNORED_EXTENSIONS = [
    ".!qB",
    ".part",
    ".crdownload",
    ".tmp",
    ".downloading",
    ".aria2",
]
DEFAULT_VIDEO_EXTENSIONS = [
    ".mkv",
    ".mp4",
    ".avi",
    ".mov",
    ".m4v",
    ".ts",
    ".m2ts",
    ".wmv",
    ".webm",
]
DEFAULT_SUBTITLE_EXTENSIONS = [
    ".srt",
    ".ass",
    ".ssa",
    ".vtt",
    ".sub",
    ".idx",
]


@dataclass
class Config:
    source_dir: Path
    movies_dir: Path
    tv_dir: Path
    tmdb_api_key: str = ""
    tmdb_language: str = "pt-BR"
    tmdb_fallback_language: str = "en-US"
    include_tmdb_tag: bool = True
    include_episode_title: bool = True
    transfer_subtitles: bool = True
    verify_integrity: str = "sha256"  # "sha256" | "size"
    copy_chunk_size_mb: int = 4
    conflict_policy: str = "skip"  # "skip" | "overwrite"
    min_video_size_mb: float = 30.0
    min_file_age_seconds: int = 60
    ignored_dirs: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORED_DIRS))
    ignored_extensions: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORED_EXTENSIONS))
    video_extensions: list[str] = field(default_factory=lambda: list(DEFAULT_VIDEO_EXTENSIONS))
    subtitle_extensions: list[str] = field(default_factory=lambda: list(DEFAULT_SUBTITLE_EXTENSIONS))
    cleanup_empty_dirs: bool = True
    cleanup_junk_files: bool = True
    same_filesystem_fast_move: bool = True
    dir_mode: int | None = None
    file_mode: int | None = None
    log_file: Path = field(default_factory=lambda: PROJECT_ROOT / "logs" / "plex_organizer.log")
    cache_file: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "tmdb_cache.json")
    lock_file: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "plex_organizer.lock")

    @property
    def copy_chunk_bytes(self) -> int:
        return max(1, int(self.copy_chunk_size_mb)) * 1024 * 1024

    @property
    def min_video_bytes(self) -> int:
        return int(max(0.0, float(self.min_video_size_mb)) * 1024 * 1024)

    @property
    def video_ext_set(self) -> set[str]:
        return {e.lower() for e in self.video_extensions}

    @property
    def subtitle_ext_set(self) -> set[str]:
        return {e.lower() for e in self.subtitle_extensions}

    @property
    def ignored_ext_set(self) -> set[str]:
        return {e.lower() for e in self.ignored_extensions}

    @property
    def ignored_dir_set(self) -> set[str]:
        return {d.lower() for d in self.ignored_dirs}


def _resolve_relative(path_value: str, base_dir: Path) -> Path:
    p = Path(path_value).expanduser()
    if p.is_absolute():
        return p
    return (base_dir / p).resolve()


def _parse_octal_mode(value: Any, field_name: str) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, int):
        mode = value
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            mode = int(raw, 8)
        except ValueError as exc:
            raise ValueError(f"{field_name} inválido: {value!r}. Use octal como '0755' ou '0644'.") from exc
    else:
        raise ValueError(f"{field_name} inválido: {value!r}. Use string octal (ex: '0755').")

    if not (0 <= mode <= 0o7777):
        raise ValueError(f"{field_name} fora do intervalo válido (0000-7777): {oct(mode)}")
    return mode


def load_config(config_path: str | Path | None = None) -> Config:
    raw_cfg_path = config_path or os.environ.get("PLEX_ORG_CONFIG")
    path = Path(raw_cfg_path).expanduser() if raw_cfg_path else (PROJECT_ROOT / "config.json")
    if not path.exists():
        raise FileNotFoundError(
            f"Arquivo de configuração não encontrado: {path}. "
            f"Copie config.example.json (ou config.ubuntu.example.json no Linux) para config.json e ajuste."
        )

    with path.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = json.load(fh)

    base_dir = path.resolve().parent

    # Permite sobrescrever a chave do TMDB via variável de ambiente
    api_key = (
        os.environ.get("TMDB_API_KEY")
        or os.environ.get("TMDB_ACCESS_TOKEN")
        or str(raw.get("tmdb_api_key", "")).strip()
    )

    verify_integrity = str(raw.get("verify_integrity", "sha256")).lower().strip()
    if verify_integrity not in {"sha256", "size"}:
        raise ValueError(f"verify_integrity inválido: {verify_integrity!r}. Use 'sha256' ou 'size'.")

    conflict_policy = str(raw.get("conflict_policy", "skip")).lower().strip()
    if conflict_policy not in {"skip", "overwrite"}:
        raise ValueError(f"conflict_policy inválido: {conflict_policy!r}. Use 'skip' ou 'overwrite'.")

    source_dir = Path(os.environ.get("PLEX_ORG_SOURCE_DIR") or raw["source_dir"]).expanduser()
    movies_dir = Path(os.environ.get("PLEX_ORG_MOVIES_DIR") or raw["movies_dir"]).expanduser()
    tv_dir = Path(os.environ.get("PLEX_ORG_TV_DIR") or raw["tv_dir"]).expanduser()

    dir_mode = _parse_octal_mode(raw.get("dir_permissions"), "dir_permissions")
    file_mode = _parse_octal_mode(raw.get("file_permissions"), "file_permissions")

    return Config(
        source_dir=source_dir,
        movies_dir=movies_dir,
        tv_dir=tv_dir,
        tmdb_api_key=api_key,
        tmdb_language=str(raw.get("tmdb_language", "pt-BR")),
        tmdb_fallback_language=str(raw.get("tmdb_fallback_language", "en-US")),
        include_tmdb_tag=bool(raw.get("include_tmdb_tag", True)),
        include_episode_title=bool(raw.get("include_episode_title", True)),
        transfer_subtitles=bool(raw.get("transfer_subtitles", True)),
        verify_integrity=verify_integrity,
        copy_chunk_size_mb=int(raw.get("copy_chunk_size_mb", 4)),
        conflict_policy=conflict_policy,
        min_video_size_mb=float(raw.get("min_video_size_mb", 30.0)),
        min_file_age_seconds=int(raw.get("min_file_age_seconds", 60)),
        ignored_dirs=list(raw.get("ignored_dirs", DEFAULT_IGNORED_DIRS)),
        ignored_extensions=list(raw.get("ignored_extensions", DEFAULT_IGNORED_EXTENSIONS)),
        video_extensions=list(raw.get("video_extensions", DEFAULT_VIDEO_EXTENSIONS)),
        subtitle_extensions=list(raw.get("subtitle_extensions", DEFAULT_SUBTITLE_EXTENSIONS)),
        cleanup_empty_dirs=bool(raw.get("cleanup_empty_dirs", True)),
        cleanup_junk_files=bool(raw.get("cleanup_junk_files", True)),
        same_filesystem_fast_move=bool(raw.get("same_filesystem_fast_move", True)),
        dir_mode=dir_mode,
        file_mode=file_mode,
        log_file=_resolve_relative(str(raw.get("log_file", "logs/plex_organizer.log")), base_dir),
        cache_file=_resolve_relative(str(raw.get("cache_file", "data/tmdb_cache.json")), base_dir),
        lock_file=_resolve_relative(str(raw.get("lock_file", "data/plex_organizer.lock")), base_dir),
    )
