from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from plex_organizer.config import Config, PROJECT_ROOT, load_config
from plex_organizer.lock import _is_pid_running
from plex_organizer.organizer import PlexOrganizer
from plex_organizer.parser import is_sample_or_extra, parse_media_path
from plex_organizer.plex_naming import (
    build_movie_destination,
    build_tv_destination,
    sanitize_windows_name,
)
from plex_organizer.subtitles import (
    build_subtitle_plans,
    detect_subtitle_language_and_flags,
    find_associated_subtitles,
)
from plex_organizer.tmdb import MovieMetadata, TMDBClient, TVShowMetadata
from plex_organizer.transfer import is_file_ready, safe_move_file


class TestParser(unittest.TestCase):
    def test_standard_movie(self) -> None:
        parsed = parse_media_path(Path("Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HEVC.mkv"))
        self.assertEqual(parsed.media_type, "movie")
        self.assertEqual(parsed.title, "Dune Part Two")
        self.assertEqual(parsed.year, 2024)
        self.assertIsNone(parsed.edition)

    def test_numeric_movie_titles(self) -> None:
        p1 = parse_media_path(Path("1917.2019.1080p.BluRay.x264.mkv"))
        self.assertEqual(p1.media_type, "movie")
        self.assertEqual(p1.title, "1917")
        self.assertEqual(p1.year, 2019)

        p2 = parse_media_path(Path("Blade.Runner.2049.2017.1080p.WEB-DL.mkv"))
        self.assertEqual(p2.title, "Blade Runner 2049")
        self.assertEqual(p2.year, 2017)

        p3 = parse_media_path(Path("2001.A.Space.Odyssey.1968.Remastered.1080p.mkv"))
        self.assertEqual(p3.title, "2001 A Space Odyssey")
        self.assertEqual(p3.year, 1968)
        self.assertEqual(p3.edition, "Remastered")

    def test_brazilian_release_and_edition(self) -> None:
        parsed = parse_media_path(
            Path("WWW.BLUDV.TV - O.Senhor.dos.Aneis.2001.Extended.Cut.1080p.DUAL.5.1.mkv")
        )
        self.assertEqual(parsed.media_type, "movie")
        self.assertEqual(parsed.title, "O Senhor dos Aneis")
        self.assertEqual(parsed.year, 2001)
        self.assertEqual(parsed.edition, "Extended")

    def test_tv_sxxexx_and_multi_episode(self) -> None:
        p1 = parse_media_path(Path("Breaking.Bad.S01E05.1080p.BluRay.x265.mkv"))
        self.assertEqual(p1.media_type, "tv")
        self.assertEqual(p1.title, "Breaking Bad")
        self.assertEqual(p1.season, 1)
        self.assertEqual(p1.episodes, [5])

        p2 = parse_media_path(Path("The.Last.of.Us.2023.S01E01E02.1080p.WEB-DL.mkv"))
        self.assertEqual(p2.media_type, "tv")
        self.assertEqual(p2.title, "The Last of Us")
        self.assertEqual(p2.year, 2023)
        self.assertEqual(p2.season, 1)
        self.assertEqual(p2.episodes, [1, 2])

        p3 = parse_media_path(Path("Lost.S02E01-E03.720p.mkv"))
        self.assertEqual(p3.episodes, [1, 2, 3])

        p4 = parse_media_path(Path("Phase4.S01E01E02.1080p.mkv"))
        self.assertEqual(p4.title, "Phase4")
        self.assertEqual(p4.episodes, [1, 2])

    def test_tv_brazilian_txxe_and_1x02(self) -> None:
        p1 = parse_media_path(Path("Dark.T02E04.1080p.DUAL.mkv"))
        self.assertEqual(p1.media_type, "tv")
        self.assertEqual(p1.title, "Dark")
        self.assertEqual(p1.season, 2)
        self.assertEqual(p1.episodes, [4])

        p2 = parse_media_path(Path("House - 3x12 - One Day.mkv"))
        self.assertEqual(p2.media_type, "tv")
        self.assertEqual(p2.title, "House")
        self.assertEqual(p2.season, 3)
        self.assertEqual(p2.episodes, [12])

    def test_tv_episode_using_parent_season_folder(self) -> None:
        root = Path("/downloads")
        video = root / "Severance (2022)" / "Season 01" / "03 - In Perpetuity.mkv"
        parsed = parse_media_path(video, source_root=root)
        self.assertEqual(parsed.media_type, "tv")
        self.assertEqual(parsed.title, "Severance")
        self.assertEqual(parsed.year, 2022)
        self.assertEqual(parsed.season, 1)
        self.assertEqual(parsed.episodes, [3])

    def test_sample_detection(self) -> None:
        self.assertTrue(is_sample_or_extra(Path("Movie.2023/Sample/movie-sample.mkv")))
        self.assertTrue(is_sample_or_extra(Path("Movie.2023/Movie.2023.trailer.mp4")))
        self.assertFalse(is_sample_or_extra(Path("Movie.2023/Movie.2023.1080p.mkv")))

    def test_portuguese_editions(self) -> None:
        p1 = parse_media_path(
            Path("O.Senhor.dos.Anéis.As.Duas.Torres.Estendido.2002.1080p-WOLVERDONFILMES.COM.mkv")
        )
        self.assertEqual(p1.title, "O Senhor dos Anéis As Duas Torres")
        self.assertEqual(p1.year, 2002)
        self.assertEqual(p1.edition, "Extended")

        p2 = parse_media_path(
            Path("O.Senhor.dos.Anéis.O.Retorno.do.Rei.Estendido.2003.1080p.Dual-WOLVERDONFILMES.COM.mkv")
        )
        self.assertEqual(p2.title, "O Senhor dos Anéis O Retorno do Rei")
        self.assertEqual(p2.year, 2003)
        self.assertEqual(p2.edition, "Extended")

        p3 = parse_media_path(Path("Blade.Runner.1982.Corte.do.Diretor.1080p.mkv"))
        self.assertEqual(p3.title, "Blade Runner")
        self.assertEqual(p3.year, 1982)
        self.assertEqual(p3.edition, "Director's Cut")


class TestPlexNaming(unittest.TestCase):
    def test_sanitize_windows_name(self) -> None:
        self.assertEqual(sanitize_windows_name("Duna: Parte Dois?"), "Duna - Parte Dois")
        self.assertEqual(sanitize_windows_name("A/B: C*D... "), "A - B - CD")
        self.assertEqual(sanitize_windows_name("CON"), "CON_")

    def test_movie_destination(self) -> None:
        dst = build_movie_destination(
            movies_dir=Path("/nas/movies"),
            title="Duna: Parte Dois",
            year=2024,
            tmdb_id=693134,
            edition="IMAX",
            extension=".MKV",
        )
        self.assertEqual(
            dst,
            Path("/nas/movies")
            / "Duna - Parte Dois (2024) {tmdb-693134}"
            / "Duna - Parte Dois (2024) {tmdb-693134} {edition-IMAX}.mkv",
        )

    def test_tv_destination(self) -> None:
        dst = build_tv_destination(
            tv_dir=Path("/nas/tv"),
            show_title="Breaking Bad: A Química do Mal",
            year=2008,
            tmdb_id=1396,
            season=1,
            episodes=[1],
            episode_title="Piloto",
            extension=".mkv",
        )
        self.assertEqual(
            dst,
            Path("/nas/tv")
            / "Breaking Bad - A Química do Mal (2008) {tmdb-1396}"
            / "Season 01"
            / "Breaking Bad - A Química do Mal (2008) - S01E01 - Piloto.mkv",
        )

    def test_tv_specials_and_multi_episode(self) -> None:
        dst = build_tv_destination(
            tv_dir=Path("/nas/tv"),
            show_title="Doctor Who",
            year=2005,
            tmdb_id=57243,
            season=0,
            episodes=[1, 2],
            episode_title="Ignored For Multi",
            extension=".mp4",
        )
        self.assertEqual(
            dst,
            Path("/nas/tv")
            / "Doctor Who (2005) {tmdb-57243}"
            / "Specials"
            / "Doctor Who (2005) - S00E01-E02.mp4",
        )


class TestSubtitles(unittest.TestCase):
    def test_language_and_flags(self) -> None:
        self.assertEqual(
            detect_subtitle_language_and_flags(Path("Movie.2024.pt-BR.forced.srt"), "Movie.2024"),
            ("pt-BR", ["forced"]),
        )
        self.assertEqual(
            detect_subtitle_language_and_flags(Path("2_Brazilian.srt"), "Movie.2024"),
            ("pt-BR", []),
        )
        self.assertEqual(
            detect_subtitle_language_and_flags(Path("3_English.SDH.srt"), "Movie.2024"),
            ("en", ["sdh"]),
        )

    def test_subs_folder_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            movie_dir = root / "Dune.2024.1080p"
            subs_dir = movie_dir / "Subs"
            subs_dir.mkdir(parents=True)

            video = movie_dir / "Dune.2024.1080p.mkv"
            video.write_bytes(b"video")
            s1 = subs_dir / "2_Portuguese.srt"
            s2 = subs_dir / "3_Brazilian.srt"
            s3 = subs_dir / "4_English.sdh.srt"
            for s in (s1, s2, s3):
                s.write_text("1\n00:00:01,000 --> 00:00:02,000\nOi\n", encoding="utf-8")

            found = find_associated_subtitles(video, root, {".mkv"}, {".srt"})
            self.assertEqual(len(found), 3)

            dest_video = Path("/nas/movies/Duna (2024)/Duna (2024).mkv")
            plans = build_subtitle_plans(video, dest_video, found)
            dest_names = [p.destination.name for p in plans]
            self.assertIn("Duna (2024).pt.srt", dest_names)
            self.assertIn("Duna (2024).pt-BR.srt", dest_names)
            self.assertIn("Duna (2024).en.sdh.srt", dest_names)


class TestEndToEndOrganizer(unittest.TestCase):
    def test_end_to_end_move_with_integrity_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "QBittorrent"
            movies = base / "NAS" / "movies"
            tv = base / "NAS" / "tv"
            src.mkdir(parents=True)
            movies.mkdir(parents=True)
            tv.mkdir(parents=True)

            # Pasta temp ignorada
            temp_dir = src / "temp"
            temp_dir.mkdir()
            (temp_dir / "EmAndamento.2024.mkv").write_bytes(b"x" * 2048)

            # Filme em subpasta com legenda em Subs/ + lixo (.nfo)
            movie_dir = src / "Inception.2010.1080p.BluRay"
            (movie_dir / "Subs").mkdir(parents=True)
            movie_file = movie_dir / "Inception.2010.1080p.BluRay.mkv"
            movie_payload = b"MOVIE_DATA_" * 500
            movie_file.write_bytes(movie_payload)
            sub_file = movie_dir / "Subs" / "Brazilian.forced.srt"
            sub_file.write_text("legenda pt-br", encoding="utf-8")
            (movie_dir / "release.nfo").write_text("info", encoding="utf-8")

            # Episódio de série com legenda irmã
            tv_dir = src / "Breaking.Bad.S01"
            tv_dir.mkdir()
            ep_file = tv_dir / "Breaking.Bad.S01E01.1080p.mkv"
            ep_payload = b"EPISODE_DATA_" * 500
            ep_file.write_bytes(ep_payload)
            ep_sub = tv_dir / "Breaking.Bad.S01E01.1080p.pt-BR.srt"
            ep_sub.write_text("legenda episodio", encoding="utf-8")

            # Arquivo ainda baixando (.!qB) — deve ser ignorado
            downloading = src / "AindaBaixando.2025.mkv"
            downloading.write_bytes(b"D" * 5000)
            (src / "AindaBaixando.2025.mkv.!qB").write_bytes(b"partial")

            # Ajusta mtime para 5 minutos atrás
            old_time = time.time() - 300
            for f in (movie_file, sub_file, ep_file, ep_sub, downloading):
                os.utime(f, (old_time, old_time))

            cfg = Config(
                source_dir=src,
                movies_dir=movies,
                tv_dir=tv,
                tmdb_api_key="fake-key",
                min_video_size_mb=0.001,
                min_file_age_seconds=60,
                verify_integrity="sha256",
                cache_file=base / "cache.json",
                lock_file=base / "organizer.lock",
                log_file=base / "organizer.log",
            )

            mock_tmdb = MagicMock(spec=TMDBClient)
            mock_tmdb.enabled = True
            mock_tmdb.search_movie.return_value = MovieMetadata(
                tmdb_id=27205, title="A Origem", year=2010, original_title="Inception"
            )
            mock_tmdb.search_tv.return_value = TVShowMetadata(
                tmdb_id=1396, title="Breaking Bad", year=2008, original_title="Breaking Bad"
            )
            mock_tmdb.get_episode_title.return_value = "Piloto"

            organizer = PlexOrganizer(cfg, tmdb_client=mock_tmdb)
            summary = organizer.run(dry_run=False, use_lock=True)

            self.assertEqual(summary.moved_videos, 2)
            self.assertEqual(summary.moved_subtitles, 2)
            self.assertEqual(summary.skipped_videos, 1)
            self.assertEqual(summary.failed_videos, 0)

            expected_movie = movies / "A Origem (2010) {tmdb-27205}" / "A Origem (2010) {tmdb-27205}.mkv"
            expected_movie_sub = movies / "A Origem (2010) {tmdb-27205}" / "A Origem (2010) {tmdb-27205}.pt-BR.forced.srt"
            expected_ep = tv / "Breaking Bad (2008) {tmdb-1396}" / "Season 01" / "Breaking Bad (2008) - S01E01 - Piloto.mkv"
            expected_ep_sub = tv / "Breaking Bad (2008) {tmdb-1396}" / "Season 01" / "Breaking Bad (2008) - S01E01 - Piloto.pt-BR.srt"

            self.assertTrue(expected_movie.exists())
            self.assertEqual(expected_movie.read_bytes(), movie_payload)
            self.assertTrue(expected_movie_sub.exists())

            self.assertTrue(expected_ep.exists())
            self.assertEqual(expected_ep.read_bytes(), ep_payload)
            self.assertTrue(expected_ep_sub.exists())

            # Pastas de torrent limpas após mover, mas temp/ e download em andamento preservados
            self.assertFalse(movie_dir.exists())
            self.assertFalse(tv_dir.exists())
            self.assertTrue((temp_dir / "EmAndamento.2024.mkv").exists())
            self.assertTrue(downloading.exists())

    def test_conflict_skip_preserves_existing_and_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_file = base / "src.mkv"
            dst_file = base / "dst.mkv"
            src_file.write_bytes(b"new-version")
            dst_file.write_bytes(b"existing-version")

            res = safe_move_file(src_file, dst_file, conflict_policy="skip")
            self.assertEqual(res.status, "skipped_exists")
            self.assertTrue(src_file.exists())
            self.assertEqual(dst_file.read_bytes(), b"existing-version")

    def test_file_ready_checks_age(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "fresh.mkv"
            f.write_bytes(b"123")
            ready, _ = is_file_ready(f, min_age_seconds=60, ignored_extensions={".!qB"})
            self.assertFalse(ready)


class TestLinuxSupport(unittest.TestCase):
    def test_ubuntu_example_config_and_env_overrides(self) -> None:
        ubuntu_cfg_path = PROJECT_ROOT / "config.ubuntu.example.json"
        self.assertTrue(ubuntu_cfg_path.exists())

        cfg = load_config(ubuntu_cfg_path)
        self.assertEqual(cfg.dir_mode, 0o755)
        self.assertEqual(cfg.file_mode, 0o644)
        self.assertTrue(cfg.same_filesystem_fast_move)
        self.assertIn("@eadir", cfg.ignored_dir_set)

        with patch.dict(os.environ, {"PLEX_ORG_SOURCE_DIR": "/custom/qbittorrent"}):
            overridden = load_config(ubuntu_cfg_path)
            self.assertEqual(overridden.source_dir, Path("/custom/qbittorrent"))

    def test_invalid_octal_permissions_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_cfg = Path(tmp) / "bad.json"
            bad_cfg.write_text(
                json.dumps(
                    {
                        "source_dir": "/src",
                        "movies_dir": "/movies",
                        "tv_dir": "/tv",
                        "dir_permissions": "0999",
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_config(bad_cfg)

    def test_safe_move_fast_move_vs_sha256_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            payload = b"PLEX_MEDIA_TEST_" * 200

            # 1) same_filesystem_fast_move=False força cópia em blocos + validação SHA-256 + remoção
            src1 = base / "src1.mkv"
            dst1 = base / "out1" / "dst1.mkv"
            src1.write_bytes(payload)
            res1 = safe_move_file(src1, dst1, verify_integrity="sha256", same_filesystem_fast_move=False)
            self.assertEqual(res1.status, "moved")
            self.assertFalse(src1.exists())
            self.assertEqual(dst1.read_bytes(), payload)

            # 2) same_filesystem_fast_move=True usa os.replace atômico no mesmo filesystem
            src2 = base / "src2.mkv"
            dst2 = base / "out2" / "dst2.mkv"
            src2.write_bytes(payload)
            res2 = safe_move_file(src2, dst2, verify_integrity="sha256", same_filesystem_fast_move=True)
            self.assertEqual(res2.status, "moved")
            self.assertFalse(src2.exists())
            self.assertEqual(dst2.read_bytes(), payload)

    def test_posix_pid_running_check(self) -> None:
        with patch("plex_organizer.lock.sys.platform", "linux"):
            with patch("plex_organizer.lock.os.kill", side_effect=ProcessLookupError()):
                self.assertFalse(_is_pid_running(999999))
            with patch("plex_organizer.lock.os.kill", side_effect=PermissionError()):
                self.assertTrue(_is_pid_running(1))

    def test_ubuntu_scripts_and_run_py_have_lf_line_endings(self) -> None:
        targets = [PROJECT_ROOT / "run.py", *sorted((PROJECT_ROOT / "scripts" / "ubuntu").glob("*.sh"))]
        self.assertGreaterEqual(len(targets), 4)
        for file_path in targets:
            raw = file_path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"Arquivo {file_path} contém CRLF (\\r\\n); deve usar LF (\\n).")

    def test_file_ready_detects_mixed_case_qb_extension(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "Filme.2026.mkv"
            video.write_bytes(b"data")
            (base / "Filme.2026.mkv.!qB").write_bytes(b"partial")

            old_time = time.time() - 300
            os.utime(video, (old_time, old_time))

            ready, reason = is_file_ready(video, min_age_seconds=60, ignored_extensions={".!qb"})
            self.assertFalse(ready)
            self.assertIn(".!qB", reason)


if __name__ == "__main__":
    unittest.main()
