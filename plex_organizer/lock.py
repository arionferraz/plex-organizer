from __future__ import annotations

import ctypes
import logging
import os
import sys
from pathlib import Path

LOGGER = logging.getLogger(__name__)


def _is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False

    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

        if sys.platform.startswith("linux"):
            try:
                stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="ignore")
                rparen = stat_text.rfind(")")
                if rparen != -1:
                    after = stat_text[rparen + 2 :].lstrip()
                    if after.startswith("Z"):
                        return False
            except OSError:
                pass
        return True


class SingleInstanceLock:
    """Garante que apenas uma execução do organizador rode por vez (evita sobreposição no Task Scheduler)."""

    def __init__(self, lock_file: Path) -> None:
        self.lock_file = lock_file
        self._acquired = False

    def acquire(self) -> bool:
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)

        for _ in range(2):
            try:
                fd = os.open(str(self.lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, str(os.getpid()).encode("ascii"))
                finally:
                    os.close(fd)
                self._acquired = True
                return True
            except FileExistsError:
                if self._try_clear_stale_lock():
                    continue
                return False
        return False

    def _try_clear_stale_lock(self) -> bool:
        try:
            raw = self.lock_file.read_text(encoding="ascii").strip()
            pid = int(raw)
        except Exception:
            pid = -1

        if pid > 0 and _is_pid_running(pid):
            LOGGER.info("Outra instância já está em execução (PID %d). Encerrando esta chamada.", pid)
            return False

        LOGGER.warning("Removendo lock antigo/órfão (%s, PID %s).", self.lock_file, pid)
        try:
            self.lock_file.unlink(missing_ok=True)
            return True
        except OSError as exc:
            LOGGER.warning("Não foi possível remover lock antigo: %s", exc)
            return False

    def release(self) -> None:
        if self._acquired:
            try:
                self.lock_file.unlink(missing_ok=True)
            except OSError as exc:
                LOGGER.warning("Falha ao remover arquivo de lock (%s): %s", self.lock_file, exc)
            finally:
                self._acquired = False

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()
