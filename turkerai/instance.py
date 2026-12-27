"""One running app per data folder, and the way a second start finds the first."""

import json
import logging
import secrets
import sys
import time

import httpx

from .paths import Paths
from .security import Keys

log = logging.getLogger(__name__)
WAIT_FOR_OTHER = 20   # seconds that an app which is just starting needs to answer


class InstanceLock:
    """An exclusive file lock. The system releases it when the process ends, even after a crash."""

    def __init__(self, paths: Paths):
        self._file = open(paths.root / "app.lock", "a+b")  # noqa: SIM115 - stays open while the app runs

    def take(self) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def close(self) -> None:
        self._file.close()


def announce(paths: Paths, port: int) -> None:
    paths.instance_file.write_text(json.dumps({"port": port}), encoding="utf-8")


def running_address(paths: Paths, keys: Keys) -> str | None:
    """Address of the app that is open with this data folder. It has to prove that it knows our key."""
    nonce = secrets.token_hex(16)
    try:
        port = int(json.loads(paths.instance_file.read_text(encoding="utf-8"))["port"])
        address = f"http://127.0.0.1:{port}"
        reply = httpx.get(f"{address}/api/ping", params={"nonce": nonce}, timeout=2, trust_env=False).json()
        return address if keys.is_proof(nonce, str(reply.get("proof"))) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, httpx.HTTPError):
        return None


def wait_for_running(paths: Paths, keys: Keys) -> str | None:
    limit = time.monotonic() + WAIT_FOR_OTHER
    while time.monotonic() < limit:
        address = running_address(paths, keys)
        if address:
            return address
        time.sleep(0.4)
    return None
