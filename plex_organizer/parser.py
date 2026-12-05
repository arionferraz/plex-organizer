from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ParsedMedia:
    media_type: str  # "movie" | "tv"
    title: str
    year: int | None = None
    season: int | None = None
    episodes: list[int] = field(default_factory=list)
    edition: str | None = None
    raw_name: str = ""


# Prefixos comuns de sites de torrent (incluindo trackers brasileiros)
SITE_PREFIX_RE = re.compile(
    r"^(?:"
    r"(?:www\.)?[a-z0-9-]+\.(?:com|net|org|tv|to|io|me|cc|mx|br|biz|info|xyz)(?:\.br)?\s*[-–—_:\s]+|"
    r"\[[^\]]{2,40}\]\s*"
    r")+",
    re.IGNORECASE,
)

# Padrões de episódios de séries (ordem de especificidade)
TV_SXXEXX_RE = re.compile(
    r"^(?P<prefix>.*?)"
    r"(?:^|[\s._\-\(\[])"
    r"(?:[ST]|Season[\s._-]*|Temporada[\s._-]*)(?P<season>\d{1,2})"
    r"(?P<ep_block>"
    r"[\s._\-]*[E](?P<ep_start>\d{1,3})"
    r"(?:"
    r"(?:\s*-\s*E?(?P<ep_range>\d{1,3}))"
    r"|(?:[\s._]*E(?P<ep_multi>\d{1,3}))+"
    r")?"
    r")"
    r"(?=$|[\s._\-\)\]])",
    re.IGNORECASE,
)

TV_1X02_RE = re.compile(
    r"^(?P<prefix>.*?)"
    r"(?:^|[\s._\-\(\[])"
    r"(?P<season>\d{1,2})x(?P<ep_block>(?P<ep_start>\d{1,3})"
    r"(?:-(?P<ep_range>\d{1,3}))?)"
    r"(?=$|[\s._\-\)\]])",
    re.IGNORECASE,
)

TV_SEASON_EP_WORD_RE = re.compile(
    r"^(?P<prefix>.*?)"
    r"(?:^|[\s._\-\(\[])"
    r"(?:Season|Temporada)[\s._-]+(?P<season>\d{1,2})"
    r"[\s._\-]+(?P<ep_block>(?:Episode|Epis[oó]dio|Ep\.?)[\s._-]+(?P<ep_start>\d{1,3}))"
    r"(?=$|[\s._\-\)\]])",
    re.IGNORECASE,
)

# Episódio sem número de temporada no nome do arquivo (usado com contexto da pasta pai)
EP_ONLY_RE = re.compile(
    r"(?:^|[\s._\-\(\[])(?:E|Ep\.?|Episode|Epis[oó]dio)[\s._-]*(?P<ep_start>\d{1,3})"
    r"(?:(?:-E?|\s*-\s*E?)(?P<ep_range>\d{1,3}))?"
    r"(?=$|[\s._\-\)\]])",
    re.IGNORECASE,
)

LEADING_NUM_EP_RE = re.compile(r"^(?P<ep_start>\d{1,2})(?:\s*[-–._]\s*|\s+)(?=[A-Za-zÀ-ÿ])")

# Padrão de temporada no nome da pasta pai
FOLDER_SEASON_RE = re.compile(
    r"(?:^|[\s._\-\(\[])"
    r"(?:Season|Temporada|S|T)[\s._-]*(?P<season>\d{1,2})"
    r"(?=$|[\s._\-\)\]])",
    re.IGNORECASE,
)

# Edições suportadas pelo Plex ({edition-...})
EDITION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bDirector['’]?s[\s._-]*Cut\b", re.IGNORECASE), "Director's Cut"),
    (re.compile(r"\bExtended[\s._-]*(?:Cut|Edition)?\b", re.IGNORECASE), "Extended"),
    (re.compile(r"\bTheatrical[\s._-]*(?:Cut|Edition)?\b", re.IGNORECASE), "Theatrical"),
    (re.compile(r"\bFinal[\s._-]*Cut\b", re.IGNORECASE), "Final Cut"),
    (re.compile(r"\bUltimate[\s._-]*(?:Cut|Edition)\b", re.IGNORECASE), "Ultimate Edition"),
    (re.compile(r"\bSpecial[\s._-]*Edition\b", re.IGNORECASE), "Special Edition"),
    (re.compile(r"\bCollector['’]?s[\s._-]*Edition\b", re.IGNORECASE), "Collector's Edition"),
    (re.compile(r"\bUnrated\b", re.IGNORECASE), "Unrated"),
    (re.compile(r"\bIMAX\b", re.IGNORECASE), "IMAX"),
    (re.compile(r"\bRemastered\b", re.IGNORECASE), "Remastered"),
    (re.compile(r"\b(?:(?:Vers[aã]o|Edi[cç][aã]o)[\s._-]*)?Estendid[oa]\b", re.IGNORECASE), "Extended"),
    (re.compile(r"\b(?:Corte|Vers[aã]o)[\s._-]*do[\s._-]*Diretor\b", re.IGNORECASE), "Director's Cut"),
    (re.compile(r"\bRemasterizad[oa]\b", re.IGNORECASE), "Remastered"),
]

# Marcadores técnicos que indicam onde termina o título real
STOP_TOKENS_RE = re.compile(
    r"(?:^|[\s._\-\(\[])("
    r"2160p|1080p|1080i|720p|576p|480p|4K|UHD|HDTV|PDTV|SDTV|"
    r"Blu[-.\s]?Ray|BDRip|BRRip|WEB[-.\s]?DL|WEBRip|WEB|HDRip|DVDRip|DVDScr|CAM|TS|TC|REMUX|"
    r"x264|x265|h\.?264|h\.?265|HEVC|AVC|XviD|DivX|AV1|VP9|MPEG2|"
    r"10bit|8bit|HDR10\+?|HDR|DV|DoVi|Dolby[\s._-]*Vision|HLG|SDR|"
    r"DDP?5\.?1|DDP?2\.?0|DDP?7\.?1|DD\+|EAC3|AC3|AAC\d?(?:\.\d)?|DTS(?:-?HD)?|TrueHD|Atmos|FLAC|MP3|Opus|LPCM|"
    r"5\.1|7\.1|2\.0|6CH|2CH|"
    r"DUAL(?:[\s._-]*AUDIO)?|DUBLADO|LEGENDADO|NACIONAL|MULTI|PT-?BR|PTBR|PORTUGUESE|PORTUGUES|"
    r"PROPER|REPACK|INTERNAL|LIMITED|COMPLETE|COMPLETA|SEASON|TEMPORADA|"
    r"NF|AMZN|DSNP|HMAX|ATVP|HULU|MAX|PCOK|PMTP|STAN|CR|FUNI|"
    r"YTS|YIFY|RARBG|EZTV|TGx|QxR|SPARKS|FGT|CMRG|NTb|NTG|FLUX|BLUDV|COMANDO|LAPUMIA|WOLFMAX"
    r")(?=$|[\s._\-\)\]])",
    re.IGNORECASE,
)

YEAR_RE = re.compile(r"(?:^|[\s._\-\(\[])((?:19|20)\d{2})(?=$|[\s._\-\)\]])")

SAMPLE_RE = re.compile(r"(?:^|[\s._\-\(\[])(sample|trailer|etrg|rarbg\.com|preview)(?=$|[\s._\-\)\]])", re.IGNORECASE)

GENERIC_STEMS = {
    "movie",
    "filme",
    "video",
    "main",
    "feature",
    "disc1",
    "disc2",
    "cd1",
    "cd2",
    "part1",
    "part2",
}


def is_sample_or_extra(path: Path) -> bool:
    """Identifica arquivos de amostra/trailer que não devem ser transferidos."""
    stem = path.stem
    parent = path.parent.name.lower()
    if parent in {"sample", "samples", "extras", "featurettes", "trailers", "proof"}:
        return True
    return bool(SAMPLE_RE.search(stem))


def _strip_site_prefix(text: str) -> str:
    cleaned = SITE_PREFIX_RE.sub("", text).strip()
    return cleaned or text


def _extract_edition(text: str) -> str | None:
    for pattern, label in EDITION_PATTERNS:
        if pattern.search(text):
            return label
    return None


def _clean_title(raw: str) -> str:
    text = _strip_site_prefix(raw)
    # Remove conteúdo entre colchetes/chaves tipo [1080p], {tmdb-123}
    text = re.sub(r"\[[^\]]*\]", " ", text)
    text = re.sub(r"\{[^}]*\}", " ", text)
    # Remove parênteses vazios ou contendo apenas tags técnicas
    text = re.sub(r"\(\s*\)", " ", text)

    # Corta no primeiro token técnico (1080p, BluRay, DUAL, etc.)
    stop_match = STOP_TOKENS_RE.search(text)
    if stop_match and stop_match.start() > 0:
        text = text[: stop_match.start()]

    # Remove edições do título para não duplicar com {edition-...}
    for pattern, _ in EDITION_PATTERNS:
        text = pattern.sub(" ", text)

    # Troca separadores comuns por espaços (preservando abreviações simples)
    text = re.sub(r"[._]+", " ", text)
    # Remove hífens soltos nas extremidades
    text = re.sub(r"^[\s\-–—:]+|[\s\-–—:]+$", "", text)
    # Remove parênteses órfãos
    text = re.sub(r"[\(\)]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text


def _extract_year_and_title(raw: str) -> tuple[str, int | None]:
    """Extrai o título e o ano de lançamento lidando com títulos numéricos (ex: 1917, Blade Runner 2049)."""
    text = _strip_site_prefix(raw)
    text = re.sub(r"\[[^\]]*\]", " ", text)
    text = re.sub(r"\{[^}]*\}", " ", text)

    # Limita a busca de ano até antes dos tokens técnicos
    stop_match = STOP_TOKENS_RE.search(text)
    search_zone = text[: stop_match.start()] if (stop_match and stop_match.start() > 0) else text

    matches = list(YEAR_RE.finditer(search_zone))
    valid_matches = [m for m in matches if 1900 <= int(m.group(1)) <= 2035]

    year: int | None = None
    title_part = search_zone

    if valid_matches:
        # Escolhe o ÚLTIMO ano válido que NÃO seja o único conteúdo do início da string
        # Ex: "1917.2019" -> ano 2019, título "1917"
        # Ex: "Blade.Runner.2049.2017" -> ano 2017, título "Blade Runner 2049"
        # Ex: "2001.A.Space.Odyssey.1968" -> ano 1968, título "2001 A Space Odyssey"
        # Ex: "1917" (sem outro ano) -> título "1917", ano None
        chosen = None
        for m in reversed(valid_matches):
            prefix_before = search_zone[: m.start()].strip(" ._-\t([")
            if prefix_before:
                chosen = m
                break
        if chosen is not None:
            year = int(chosen.group(1))
            title_part = search_zone[: chosen.start()]

    title = _clean_title(title_part)
    return title, year


def _expand_episodes(ep_start: int, full_match: str, ep_range: str | None) -> list[int]:
    if ep_range:
        end = int(ep_range)
        if end >= ep_start and (end - ep_start) <= 10:
            return list(range(ep_start, end + 1))

    # Multi-episódio tipo S01E01E02E03
    multi = [int(n) for n in re.findall(r"E(\d{1,3})", full_match, re.IGNORECASE)]
    if len(multi) > 1:
        # Preserva ordem sem duplicar
        seen: list[int] = []
        for n in multi:
            if n not in seen:
                seen.append(n)
        return seen

    return [ep_start]


def _extract_show_title_from_parents(file_path: Path, source_root: Path | None) -> tuple[str, int | None, int | None]:
    """Tenta extrair (nome_da_serie, ano, temporada) das pastas pai até source_root."""
    season_from_folder: int | None = None
    candidate_dirs: list[Path] = []

    current = file_path.parent
    while current and current != current.parent:
        if source_root is not None:
            try:
                if current.resolve() == source_root.resolve():
                    break
            except OSError:
                break
        candidate_dirs.append(current)
        if len(candidate_dirs) >= 3:
            break
        current = current.parent

    for folder in candidate_dirs:
        name = folder.name
        m_season = FOLDER_SEASON_RE.search(name)
        if m_season and season_from_folder is None:
            season_from_folder = int(m_season.group("season"))
            prefix = name[: m_season.start()].strip(" ._-([")
            if prefix:
                title, year = _extract_year_and_title(prefix)
                if title:
                    return title, year, season_from_folder
            # Se a pasta era apenas "Season 01", continua subindo para pegar o nome da série
            continue

        title, year = _extract_year_and_title(name)
        if title:
            return title, year, season_from_folder

    return "", None, season_from_folder


def parse_media_path(file_path: Path, source_root: Path | None = None) -> ParsedMedia:
    """Analisa o caminho de um arquivo de vídeo e identifica se é filme ou série."""
    stem = _strip_site_prefix(file_path.stem)
    edition = _extract_edition(stem) or _extract_edition(file_path.parent.name)

    # 1) Tenta padrões explícitos de série no nome do arquivo
    for pattern in (TV_SXXEXX_RE, TV_1X02_RE, TV_SEASON_EP_WORD_RE):
        match = pattern.search(stem)
        if match:
            season = int(match.group("season"))
            ep_start = int(match.group("ep_start"))
            ep_range = match.groupdict().get("ep_range")
            ep_block = match.groupdict().get("ep_block") or match.group(0)
            episodes = _expand_episodes(ep_start, ep_block, ep_range)

            prefix = match.group("prefix").strip()
            title, year = _extract_year_and_title(prefix) if prefix else ("", None)

            if not title:
                parent_title, parent_year, _ = _extract_show_title_from_parents(file_path, source_root)
                title = parent_title
                year = year or parent_year
            elif year is None:
                _, parent_year, _ = _extract_show_title_from_parents(file_path, source_root)
                year = parent_year

            return ParsedMedia(
                media_type="tv",
                title=title or _clean_title(stem),
                year=year,
                season=season,
                episodes=episodes,
                edition=None,
                raw_name=file_path.name,
            )

    # 2) Verifica se a pasta pai indica uma temporada (ex: Show/Season 01/E02.mkv ou 02 - Title.mkv)
    parent_title, parent_year, parent_season = _extract_show_title_from_parents(file_path, source_root)
    if parent_season is not None:
        ep_match = EP_ONLY_RE.search(stem) or LEADING_NUM_EP_RE.search(stem)
        if ep_match:
            ep_start = int(ep_match.group("ep_start"))
            ep_range = ep_match.groupdict().get("ep_range")
            episodes = _expand_episodes(ep_start, ep_match.group(0), ep_range)
            return ParsedMedia(
                media_type="tv",
                title=parent_title or _clean_title(stem),
                year=parent_year,
                season=parent_season,
                episodes=episodes,
                edition=None,
                raw_name=file_path.name,
            )

    # 3) Caso contrário, trata como filme
    title, year = _extract_year_and_title(stem)

    # Se o nome do arquivo for genérico ou muito pobre, tenta aproveitar a pasta pai do torrent
    if (not title or title.lower() in GENERIC_STEMS or (year is None and parent_title)) and source_root is not None:
        if file_path.parent.resolve() != source_root.resolve():
            folder_title, folder_year = _extract_year_and_title(file_path.parent.name)
            if not title or title.lower() in GENERIC_STEMS:
                if folder_title:
                    title = folder_title
                    year = year or folder_year
            elif year is None and folder_year is not None and folder_title:
                # Só adota o ano da pasta se o título bater razoavelmente
                if folder_title.lower().startswith(title.lower()[:4]) or title.lower().startswith(folder_title.lower()[:4]):
                    year = folder_year

    return ParsedMedia(
        media_type="movie",
        title=title or file_path.stem,
        year=year,
        season=None,
        episodes=[],
        edition=edition,
        raw_name=file_path.name,
    )
