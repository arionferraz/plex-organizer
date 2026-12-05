from __future__ import annotations

import re
from pathlib import Path

WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_windows_name(name: str) -> str:
    """Sanitiza nomes de arquivos/pastas para compatibilidade total com Windows, SMB e Plex."""
    cleaned = name.strip()
    # Padrão Plex: dois-pontos vira " - " para manter legibilidade (ex: "Star Wars: Uma Nova Esperança")
    cleaned = re.sub(r"\s*:\s*", " - ", cleaned)
    cleaned = re.sub(r"\s*[/\\]\s*", " - ", cleaned)
    # Remove caracteres proibidos no Windows/NTFS/SMB
    cleaned = re.sub(r'[*?"<>|]', "", cleaned)
    # Remove caracteres de controle
    cleaned = re.sub(r"[\x00-\x1f]", "", cleaned)
    # Normaliza espaços e hífens duplicados
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"(?:\s*-\s*){2,}", " - ", cleaned)
    # Windows proíbe ponto ou espaço no final do nome de arquivo/pasta
    cleaned = cleaned.strip(" .")

    if not cleaned:
        return "Sem Titulo"

    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        cleaned = f"{cleaned}_"

    return cleaned


def format_episode_code(season: int, episodes: list[int]) -> str:
    """Formata código de episódio no padrão oficial do Plex (ex: S01E02 ou S01E01-E02)."""
    if not episodes:
        return f"S{season:02d}E01"
    if len(episodes) == 1:
        return f"S{season:02d}E{episodes[0]:02d}"
    return f"S{season:02d}E{episodes[0]:02d}-E{episodes[-1]:02d}"


def build_movie_destination(
    movies_dir: Path,
    title: str,
    extension: str,
    year: int | None = None,
    tmdb_id: int | None = None,
    edition: str | None = None,
    include_tmdb_tag: bool = True,
) -> Path:
    """Constrói o caminho de destino de um filme seguindo a especificação oficial do Plex.

    Exemplo:
        movies/Duna - Parte Dois (2024) {tmdb-693134}/Duna - Parte Dois (2024) {tmdb-693134}.mkv
    """
    safe_title = sanitize_windows_name(title)

    folder_parts = [safe_title]
    if year:
        folder_parts.append(f"({year})")
    if include_tmdb_tag and tmdb_id:
        folder_parts.append(f"{{tmdb-{tmdb_id}}}")
    folder_name = " ".join(folder_parts)

    file_parts = [folder_name]
    if edition:
        safe_edition = sanitize_windows_name(edition)
        file_parts.append(f"{{edition-{safe_edition}}}")

    ext = extension if extension.startswith(".") else f".{extension}"
    file_name = f"{' '.join(file_parts)}{ext.lower()}"
    return movies_dir / folder_name / file_name


def build_tv_destination(
    tv_dir: Path,
    show_title: str,
    season: int,
    episodes: list[int],
    extension: str,
    year: int | None = None,
    tmdb_id: int | None = None,
    episode_title: str | None = None,
    include_tmdb_tag: bool = True,
    include_episode_title: bool = True,
) -> Path:
    """Constrói o caminho de destino de um episódio seguindo a especificação oficial do Plex.

    Exemplo:
        tv/Breaking Bad (2008) {tmdb-1396}/Season 01/Breaking Bad (2008) - S01E01 - Piloto.mkv
    """
    safe_show = sanitize_windows_name(show_title)

    show_base_parts = [safe_show]
    if year:
        show_base_parts.append(f"({year})")
    show_base = " ".join(show_base_parts)

    show_folder = f"{show_base} {{tmdb-{tmdb_id}}}" if (include_tmdb_tag and tmdb_id) else show_base
    season_folder = "Specials" if season == 0 else f"Season {season:02d}"

    ep_code = format_episode_code(season, episodes)
    file_stem = f"{show_base} - {ep_code}"
    if include_episode_title and episode_title and len(episodes) == 1:
        safe_ep = sanitize_windows_name(episode_title)
        if safe_ep:
            file_stem = f"{file_stem} - {safe_ep}"

    ext = extension if extension.startswith(".") else f".{extension}"
    return tv_dir / show_folder / season_folder / f"{file_stem}{ext.lower()}"
