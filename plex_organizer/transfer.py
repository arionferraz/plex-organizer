from __future__ import annotations

import errno
import hashlib
import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from .parser import is_sample_or_extra

LOGGER = logging.getLogger(__name__)

JUNK_EXTENSIONS = {
    ".nfo",
    ".txt",
    ".url",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".sfv",
    ".md5",
    ".sha1",
    ".exe",
    ".lnk",
    ".html",
    ".htm",
}
JUNK_FILENAMES = {"thumbs.db", "desktop.ini", ".ds_store"}


@dataclass
class TransferResult:
    status: str  # "moved" | "moved_source_locked" | "dry_run" | "skipped_exists" | "failed"
    source: Path
    destination: Path
    bytes_copied: int = 0
    error: str | None = None


def is_file_ready(
    file_path: Path,
    min_age_seconds: int,
    ignored_extensions: set[str],
    now: float | None = None,
) -> tuple[bool, str]:
    """Verifica se o arquivo terminou de ser gravado e não está marcado como download incompleto."""
    if not file_path.exists() or not file_path.is_file():
        return False, "arquivo inexistente"

    ignored_lower = {e.lower() for e in ignored_extensions}

    if file_path.suffix.lower() in ignored_lower:
        return False, "extensão de download incompleto"

    # Verifica se existe arquivo .!qB / .part irmão com o mesmo nome (case-insensitive para Linux)
    target_prefix = file_path.name.lower()
    try:
        for sibling in file_path.parent.iterdir():
            sib_lower = sibling.name.lower()
            if sib_lower.startswith(target_prefix) and sib_lower != target_prefix:
                suffix = sib_lower[len(target_prefix) :]
                if suffix in ignored_lower:
                    return False, f"download em andamento ({sibling.name[len(file_path.name) :]})"
    except OSError:
        for ext in ignored_extensions:
            if file_path.with_name(file_path.name + ext).exists():
                return False, f"download em andamento ({ext})"

    try:
        stat = file_path.stat()
    except OSError as exc:
        return False, f"erro ao ler metadados: {exc}"

    current_time = now if now is not None else time.time()
    age = current_time - stat.st_mtime
    if age < min_age_seconds:
        return False, f"modificado há {int(age)}s (mínimo: {min_age_seconds}s)"

    return True, "ok"


def _compute_sha256(path: Path, chunk_size: int) -> tuple[str, int]:
    hasher = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
            total += len(chunk)
    return hasher.hexdigest(), total


def _apply_posix_mode(path: Path, mode: int | None) -> None:
    """Aplica permissão POSIX (chmod) em modo melhor-esforço (ignora falhas em montagens CIFS/SMB)."""
    if os.name != "posix" or mode is None:
        return
    try:
        os.chmod(path, mode)
    except OSError as exc:
        LOGGER.debug("Não foi possível aplicar chmod %s em '%s': %s", oct(mode), path, exc)


def _ensure_dir_with_mode(directory: Path, dir_mode: int | None) -> None:
    if dir_mode is None or os.name != "posix":
        directory.mkdir(parents=True, exist_ok=True)
        return

    to_create: list[Path] = []
    cur = directory
    while cur and not cur.exists():
        to_create.append(cur)
        if cur.parent == cur:
            break
        cur = cur.parent

    directory.mkdir(parents=True, exist_ok=True)
    for created in reversed(to_create):
        _apply_posix_mode(created, dir_mode)


def safe_move_file(
    source: Path,
    destination: Path,
    chunk_size: int = 4 * 1024 * 1024,
    verify_integrity: str = "sha256",
    conflict_policy: str = "skip",
    dry_run: bool = False,
    same_filesystem_fast_move: bool = True,
    dir_mode: int | None = None,
    file_mode: int | None = None,
) -> TransferResult:
    """Move um arquivo para o destino (local ou rede SMB) com fast-move no mesmo filesystem ou staging + SHA-256."""
    if destination.exists():
        if conflict_policy == "skip":
            LOGGER.warning("Destino já existe (ignorando por política 'skip'): %s", destination)
            return TransferResult(status="skipped_exists", source=source, destination=destination)
        LOGGER.info("Destino já existe e será sobrescrito (política 'overwrite'): %s", destination)

    if dry_run:
        size = source.stat().st_size if source.exists() else 0
        return TransferResult(status="dry_run", source=source, destination=destination, bytes_copied=size)

    temp_dest = destination.with_name(f"{destination.name}.part_transfer")

    try:
        _ensure_dir_with_mode(destination.parent, dir_mode)
        src_stat = source.stat()
        src_size_before = src_stat.st_size

        # No mesmo filesystem (ex: Linux local / mesma partição), os.replace é instantâneo e atômico
        if same_filesystem_fast_move:
            try:
                dst_parent_stat = destination.parent.stat()
                if src_stat.st_dev == dst_parent_stat.st_dev:
                    os.replace(str(source), str(destination))
                    _apply_posix_mode(destination, file_mode)
                    LOGGER.debug("Movimentação atômica no mesmo filesystem: %s -> %s", source, destination)
                    return TransferResult(
                        status="moved",
                        source=source,
                        destination=destination,
                        bytes_copied=src_size_before,
                    )
            except OSError as exc:
                if exc.errno == errno.EXDEV:
                    LOGGER.debug("EXDEV ao tentar movimentação atômica (usando cópia verificada): %s", exc)
                else:
                    raise

        src_hasher = hashlib.sha256() if verify_integrity == "sha256" else None
        copied_bytes = 0

        with source.open("rb") as src_fh, temp_dest.open("wb") as dst_fh:
            while True:
                chunk = src_fh.read(chunk_size)
                if not chunk:
                    break
                dst_fh.write(chunk)
                copied_bytes += len(chunk)
                if src_hasher is not None:
                    src_hasher.update(chunk)
            dst_fh.flush()
            os.fsync(dst_fh.fileno())

        # Confirma se a origem não mudou de tamanho durante a cópia
        src_size_after = source.stat().st_size
        if src_size_before != src_size_after or copied_bytes != src_size_after:
            raise IOError(
                f"Tamanho divergente durante a cópia (antes={src_size_before}, copiado={copied_bytes}, depois={src_size_after})"
            )

        dst_size = temp_dest.stat().st_size
        if dst_size != copied_bytes:
            raise IOError(f"Tamanho no destino divergente (esperado={copied_bytes}, destino={dst_size})")

        if verify_integrity == "sha256" and src_hasher is not None:
            expected_hash = src_hasher.hexdigest()
            actual_hash, verified_bytes = _compute_sha256(temp_dest, chunk_size)
            if verified_bytes != copied_bytes or actual_hash != expected_hash:
                raise IOError(
                    f"Falha na verificação SHA-256! origem={expected_hash[:12]} destino={actual_hash[:12]}"
                )

        # Troca atômica no destino
        os.replace(str(temp_dest), str(destination))
        _apply_posix_mode(destination, file_mode)

        # Preserva mtime (melhor esforço em compartilhamentos SMB)
        try:
            shutil.copystat(str(source), str(destination))
        except OSError:
            pass

        # Remove arquivo de origem apenas após transferência + integridade validadas
        try:
            source.unlink()
            return TransferResult(
                status="moved",
                source=source,
                destination=destination,
                bytes_copied=copied_bytes,
            )
        except PermissionError as exc:
            LOGGER.warning(
                "Arquivo transferido e validado no destino, mas a origem está bloqueada (provavelmente em seed no qBittorrent): %s (%s)",
                source,
                exc,
            )
            return TransferResult(
                status="moved_source_locked",
                source=source,
                destination=destination,
                bytes_copied=copied_bytes,
                error=str(exc),
            )

    except Exception as exc:
        LOGGER.error("Falha ao transferir '%s' -> '%s': %s", source, destination, exc)
        try:
            if temp_dest.exists():
                temp_dest.unlink()
        except OSError:
            pass
        return TransferResult(
            status="failed",
            source=source,
            destination=destination,
            error=str(exc),
        )


def _is_junk_file(path: Path, video_extensions: set[str], min_video_bytes: int) -> bool:
    name_lower = path.name.lower()
    ext_lower = path.suffix.lower()

    if name_lower in JUNK_FILENAMES or ext_lower in JUNK_EXTENSIONS:
        return True

    if ext_lower in video_extensions:
        try:
            size = path.stat().st_size
        except OSError:
            return False
        if is_sample_or_extra(path) or size < min_video_bytes:
            return True

    return False


def cleanup_source_directory(
    folder: Path,
    source_root: Path,
    ignored_dirs: set[str],
    video_extensions: set[str],
    min_video_bytes: int,
    cleanup_junk: bool = True,
    dry_run: bool = False,
) -> None:
    """Remove arquivos de lixo e pastas vazias dentro de subpastas de torrent após mover os vídeos."""
    try:
        resolved_root = source_root.resolve()
        current = folder.resolve()
    except OSError:
        return

    if current == resolved_root or resolved_root not in current.parents:
        return

    # Sobe até a pasta raiz do torrent (filha direta de source_root)
    top_torrent_dir = current
    while top_torrent_dir.parent != resolved_root:
        top_torrent_dir = top_torrent_dir.parent

    if top_torrent_dir.name.lower() in ignored_dirs or top_torrent_dir.name.startswith("."):
        return

    if not top_torrent_dir.exists():
        return

    # Verifica se ainda existe algum arquivo útil (vídeo real, legenda ou download em andamento) na pasta do torrent
    all_files = [p for p in top_torrent_dir.rglob("*") if p.is_file()]
    if cleanup_junk:
        has_important_files = any(
            not _is_junk_file(f, video_extensions, min_video_bytes) for f in all_files
        )
        if not has_important_files and all_files:
            for junk in all_files:
                if dry_run:
                    LOGGER.info("[DRY-RUN] Removeria lixo residual: %s", junk)
                else:
                    try:
                        junk.unlink()
                        LOGGER.debug("Lixo residual removido: %s", junk)
                    except OSError as exc:
                        LOGGER.debug("Não foi possível remover lixo %s: %s", junk, exc)

    # Remove subpastas vazias de baixo para cima
    for dirpath, _, _ in os.walk(str(top_torrent_dir), topdown=False):
        p = Path(dirpath)
        try:
            if not any(p.iterdir()):
                if dry_run:
                    LOGGER.info("[DRY-RUN] Removeria pasta vazia: %s", p)
                else:
                    p.rmdir()
                    LOGGER.info("Pasta vazia removida: %s", p)
        except OSError:
            pass
