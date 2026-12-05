from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SUBTITLE_DIR_NAMES = {"subs", "subtitles", "subtitle", "legendas", "legenda"}

# Ordem de prioridade: variantes específicas (pt-BR) antes das genéricas (pt)
LANGUAGE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?:^|[\s._\-\(\[])(pt[\s._-]?br|ptbr|pob|pb|brazilian|brasil|portuguese[\s._-]*\(?brazil\)?)(?=$|[\s._\-\)\]])",
            re.IGNORECASE,
        ),
        "pt-BR",
    ),
    (
        re.compile(
            r"(?:^|[\s._\-\(\[])(pt[\s._-]?pt|pt|por|portuguese|portugues|portugu[eê]s)(?=$|[\s._\-\)\]])",
            re.IGNORECASE,
        ),
        "pt",
    ),
    (
        re.compile(r"(?:^|[\s._\-\(\[])(en|eng|english|ingl[eê]s)(?=$|[\s._\-\)\]])", re.IGNORECASE),
        "en",
    ),
    (
        re.compile(r"(?:^|[\s._\-\(\[])(es|spa|esp|spanish|espanhol|espa[nñ]ol|latino)(?=$|[\s._\-\)\]])", re.IGNORECASE),
        "es",
    ),
    (
        re.compile(r"(?:^|[\s._\-\(\[])(fr|fre|fra|french|franc[eê]s)(?=$|[\s._\-\)\]])", re.IGNORECASE),
        "fr",
    ),
    (
        re.compile(r"(?:^|[\s._\-\(\[])(de|ger|deu|german|alem[aã]o)(?=$|[\s._\-\)\]])", re.IGNORECASE),
        "de",
    ),
    (
        re.compile(r"(?:^|[\s._\-\(\[])(it|ita|italian|italiano)(?=$|[\s._\-\)\]])", re.IGNORECASE),
        "it",
    ),
    (
        re.compile(r"(?:^|[\s._\-\(\[])(ja|jpn|japanese|japon[eê]s)(?=$|[\s._\-\)\]])", re.IGNORECASE),
        "ja",
    ),
]

FORCED_RE = re.compile(r"(?:^|[\s._\-\(\[])(forced|for[cç]ada)(?=$|[\s._\-\)\]])", re.IGNORECASE)
SDH_RE = re.compile(r"(?:^|[\s._\-\(\[])(sdh|hi|cc|hearing[\s._-]*impaired)(?=$|[\s._\-\)\]])", re.IGNORECASE)
EP_CODE_RE = re.compile(r"(S\d{1,2}E\d{1,3}|\d{1,2}x\d{1,3})", re.IGNORECASE)


@dataclass
class SubtitlePlan:
    source: Path
    destination: Path
    language: str | None
    flags: list[str]


def detect_subtitle_language_and_flags(sub_path: Path, video_stem: str) -> tuple[str | None, list[str]]:
    """Extrai idioma (ex: pt-BR, en) e flags Plex (.forced, .sdh) do nome da legenda."""
    stem = sub_path.stem
    # Remove o prefixo do nome do vídeo para evitar falsos positivos (ex: palavra "it" ou "en" no título)
    remainder = stem
    if stem.lower().startswith(video_stem.lower()):
        remainder = stem[len(video_stem) :]
    if not remainder.strip(" ._-"):
        remainder = stem

    language: str | None = None
    for pattern, code in LANGUAGE_PATTERNS:
        if pattern.search(remainder):
            language = code
            break

    flags: list[str] = []
    if FORCED_RE.search(remainder):
        flags.append("forced")
    if SDH_RE.search(remainder):
        flags.append("sdh")

    return language, flags


def find_associated_subtitles(
    video_path: Path,
    source_root: Path,
    video_extensions: set[str],
    subtitle_extensions: set[str],
) -> list[Path]:
    """Encontra legendas associadas a um vídeo (na mesma pasta ou em Subs/Subtitles/Legendas)."""
    parent = video_path.parent
    video_stem_lower = video_path.stem.lower()
    ep_match = EP_CODE_RE.search(video_path.stem)
    video_ep_code = ep_match.group(1).lower() if ep_match else None

    # Conta quantos vídeos válidos existem na mesma pasta
    is_in_source_root = parent.resolve() == source_root.resolve()
    sibling_videos = [
        p
        for p in parent.iterdir()
        if p.is_file() and p.suffix.lower() in video_extensions and "sample" not in p.stem.lower()
    ]
    is_single_video_folder = (not is_in_source_root) and len(sibling_videos) == 1

    found: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        resolved = p.resolve()
        if resolved not in seen:
            seen.add(resolved)
            found.append(p)

    # 1) Legendas na mesma pasta do vídeo
    for item in sorted(parent.iterdir()):
        if not item.is_file() or item.suffix.lower() not in subtitle_extensions:
            continue
        item_stem_lower = item.stem.lower()
        if item_stem_lower == video_stem_lower or item_stem_lower.startswith(f"{video_stem_lower}."):
            _add(item)
        elif item_stem_lower.startswith(f"{video_stem_lower}_") or item_stem_lower.startswith(f"{video_stem_lower}-"):
            _add(item)
        elif is_single_video_folder:
            _add(item)
        elif video_ep_code and video_ep_code in item_stem_lower:
            _add(item)

    # 2) Subpastas de legendas (Subs/, Subtitles/, Legendas/) — somente se o vídeo estiver em subpasta própria
    if not is_in_source_root:
        for child in sorted(parent.iterdir()):
            if not child.is_dir() or child.name.lower() not in SUBTITLE_DIR_NAMES:
                continue

            # 2a) Subpasta com o nome do vídeo dentro de Subs/ (padrão RARBG/TGx)
            for sub_entry in sorted(child.iterdir()):
                if sub_entry.is_dir():
                    dir_lower = sub_entry.name.lower()
                    matches_dir = (
                        dir_lower == video_stem_lower
                        or (video_ep_code is not None and video_ep_code in dir_lower)
                        or is_single_video_folder
                    )
                    if matches_dir:
                        for sub_file in sorted(sub_entry.rglob("*")):
                            if sub_file.is_file() and sub_file.suffix.lower() in subtitle_extensions:
                                _add(sub_file)
                elif sub_entry.is_file() and sub_entry.suffix.lower() in subtitle_extensions:
                    sub_stem_lower = sub_entry.stem.lower()
                    if (
                        is_single_video_folder
                        or sub_stem_lower.startswith(video_stem_lower)
                        or (video_ep_code is not None and video_ep_code in sub_stem_lower)
                    ):
                        _add(sub_entry)

    return found


def build_subtitle_plans(
    video_source: Path,
    video_destination: Path,
    subtitles: list[Path],
) -> list[SubtitlePlan]:
    """Gera os caminhos finais de legendas no padrão Plex sem colisões de nome."""
    plans: list[SubtitlePlan] = []
    used_names: dict[str, int] = {}

    dest_dir = video_destination.parent
    dest_stem = video_destination.stem

    for sub in subtitles:
        lang, flags = detect_subtitle_language_and_flags(sub, video_source.stem)
        ext = sub.suffix.lower()

        suffix_parts: list[str] = []
        if lang:
            suffix_parts.append(lang)
        suffix_parts.extend(flags)

        base_name = f"{dest_stem}.{'.'.join(suffix_parts)}" if suffix_parts else dest_stem
        candidate_key = f"{base_name}{ext}".lower()

        count = used_names.get(candidate_key, 0) + 1
        used_names[candidate_key] = count

        if count == 1:
            final_name = f"{base_name}{ext}"
        else:
            # Se houver mais de uma legenda com mesmo idioma/flags (ex: 2_Portuguese.srt e 3_Portuguese.srt)
            if suffix_parts:
                final_name = f"{dest_stem}.{count}.{'.'.join(suffix_parts)}{ext}"
            else:
                final_name = f"{dest_stem}.{count}{ext}"

        plans.append(
            SubtitlePlan(
                source=sub,
                destination=dest_dir / final_name,
                language=lang,
                flags=flags,
            )
        )

    return plans
