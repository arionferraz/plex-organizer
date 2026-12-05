from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)
TMDB_BASE_URL = "https://api.themoviedb.org/3"


@dataclass
class MovieMetadata:
    tmdb_id: int
    title: str
    year: int | None
    original_title: str = ""


@dataclass
class TVShowMetadata:
    tmdb_id: int
    title: str
    year: int | None
    original_title: str = ""


class TMDBClient:
    """Cliente TMDB v3 com suporte a API Key ou Bearer Token e cache local em JSON."""

    def __init__(
        self,
        api_key: str,
        language: str = "pt-BR",
        fallback_language: str = "en-US",
        cache_file: Path | None = None,
        timeout: int = 15,
    ) -> None:
        self.api_key = api_key.strip()
        self.language = language
        self.fallback_language = fallback_language
        self.cache_file = cache_file
        self.timeout = timeout
        self._cache: dict[str, Any] = self._load_cache()

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def _load_cache(self) -> dict[str, Any]:
        if not self.cache_file or not self.cache_file.exists():
            return {}
        try:
            with self.cache_file.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
                return data if isinstance(data, dict) else {}
        except Exception as exc:
            LOGGER.warning("Não foi possível ler o cache TMDB (%s): %s", self.cache_file, exc)
            return {}

    def _save_cache(self) -> None:
        if not self.cache_file:
            return
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_file.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8") as fh:
                json.dump(self._cache, fh, ensure_ascii=False, indent=2)
            tmp.replace(self.cache_file)
        except Exception as exc:
            LOGGER.warning("Não foi possível salvar cache TMDB (%s): %s", self.cache_file, exc)

    def _request(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any] | None:
        if not self.enabled:
            return None

        query_params = {k: v for k, v in params.items() if v is not None and v != ""}
        headers = {"Accept": "application/json", "User-Agent": "PlexOrganizer/1.0"}

        # Detecta automaticamente JWT Bearer Token (v4) vs API Key tradicional (v3)
        if self.api_key.startswith("eyJ") and len(self.api_key) > 60:
            headers["Authorization"] = f"Bearer {self.api_key}"
        else:
            query_params["api_key"] = self.api_key

        url = f"{TMDB_BASE_URL}{endpoint}?{urllib.parse.urlencode(query_params)}"
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            LOGGER.warning("Erro HTTP TMDB (%s) em %s: %s", exc.code, endpoint, exc.reason)
        except urllib.error.URLError as exc:
            LOGGER.warning("Falha de rede ao consultar TMDB (%s): %s", endpoint, exc.reason)
        except Exception as exc:
            LOGGER.warning("Erro inesperado ao consultar TMDB (%s): %s", endpoint, exc)
        return None

    @staticmethod
    def _parse_year(date_str: str | None) -> int | None:
        if date_str and len(date_str) >= 4 and date_str[:4].isdigit():
            return int(date_str[:4])
        return None

    @staticmethod
    def _pick_best_result(results: list[dict[str, Any]], query: str, target_year: int | None, date_field: str) -> dict[str, Any]:
        if len(results) == 1:
            return results[0]

        q_norm = query.lower().strip()

        def score(item: dict[str, Any]) -> tuple[int, int, float]:
            item_year = TMDBClient._parse_year(item.get(date_field))
            year_score = 0
            if target_year is not None and item_year is not None:
                diff = abs(item_year - target_year)
                if diff == 0:
                    year_score = 3
                elif diff == 1:
                    year_score = 2
                elif diff <= 2:
                    year_score = 1

            titles = {
                str(item.get("title") or "").lower().strip(),
                str(item.get("original_title") or "").lower().strip(),
                str(item.get("name") or "").lower().strip(),
                str(item.get("original_name") or "").lower().strip(),
            }
            exact_title = 1 if q_norm in titles else 0
            popularity = float(item.get("popularity") or 0.0)
            return (year_score, exact_title, popularity)

        return max(results, key=score)

    def search_movie(self, title: str, year: int | None = None) -> MovieMetadata | None:
        if not self.enabled or not title.strip():
            return None

        cache_key = f"movie::{self.language}::{title.lower().strip()}::{year or ''}"
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            return MovieMetadata(**cached) if cached else None

        data = self._request(
            "/search/movie",
            {
                "query": title,
                "language": self.language,
                "include_adult": "false",
                "year": year,
            },
        )
        results = (data or {}).get("results") or []

        # Se não achou com ano exato, tenta sem filtro de ano (comum quando ano do torrent varia ±1)
        if not results and year is not None:
            data = self._request(
                "/search/movie",
                {
                    "query": title,
                    "language": self.language,
                    "include_adult": "false",
                },
            )
            results = (data or {}).get("results") or []

        if not results:
            self._cache[cache_key] = None
            self._save_cache()
            return None

        best = self._pick_best_result(results, title, year, "release_date")
        resolved_title = (best.get("title") or best.get("original_title") or title).strip()
        meta = MovieMetadata(
            tmdb_id=int(best["id"]),
            title=resolved_title,
            year=self._parse_year(best.get("release_date")) or year,
            original_title=str(best.get("original_title") or ""),
        )
        self._cache[cache_key] = {
            "tmdb_id": meta.tmdb_id,
            "title": meta.title,
            "year": meta.year,
            "original_title": meta.original_title,
        }
        self._save_cache()
        return meta

    def search_tv(self, title: str, year: int | None = None) -> TVShowMetadata | None:
        if not self.enabled or not title.strip():
            return None

        cache_key = f"tv::{self.language}::{title.lower().strip()}::{year or ''}"
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            return TVShowMetadata(**cached) if cached else None

        data = self._request(
            "/search/tv",
            {
                "query": title,
                "language": self.language,
                "include_adult": "false",
                "first_air_date_year": year,
            },
        )
        results = (data or {}).get("results") or []

        if not results and year is not None:
            data = self._request(
                "/search/tv",
                {
                    "query": title,
                    "language": self.language,
                    "include_adult": "false",
                },
            )
            results = (data or {}).get("results") or []

        if not results:
            self._cache[cache_key] = None
            self._save_cache()
            return None

        best = self._pick_best_result(results, title, year, "first_air_date")
        resolved_title = (best.get("name") or best.get("original_name") or title).strip()
        meta = TVShowMetadata(
            tmdb_id=int(best["id"]),
            title=resolved_title,
            year=self._parse_year(best.get("first_air_date")) or year,
            original_title=str(best.get("original_name") or ""),
        )
        self._cache[cache_key] = {
            "tmdb_id": meta.tmdb_id,
            "title": meta.title,
            "year": meta.year,
            "original_title": meta.original_title,
        }
        self._save_cache()
        return meta

    def get_episode_title(self, tv_id: int, season: int, episode: int) -> str | None:
        if not self.enabled:
            return None

        cache_key = f"ep::{self.language}::{tv_id}::S{season:02d}E{episode:02d}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        data = self._request(
            f"/tv/{tv_id}/season/{season}/episode/{episode}",
            {"language": self.language},
        )
        ep_name = str((data or {}).get("name") or "").strip()

        # Se o título em pt-BR for vazio ou genérico ("Episódio 3"), tenta fallback em en-US
        is_generic = not ep_name or ep_name.lower() in {
            f"episódio {episode}",
            f"episodio {episode}",
            f"episode {episode}",
        }
        if is_generic and self.fallback_language and self.fallback_language != self.language:
            fb_data = self._request(
                f"/tv/{tv_id}/season/{season}/episode/{episode}",
                {"language": self.fallback_language},
            )
            fb_name = str((fb_data or {}).get("name") or "").strip()
            if fb_name and fb_name.lower() != f"episode {episode}":
                ep_name = fb_name

        result = ep_name or None
        self._cache[cache_key] = result
        self._save_cache()
        return result
