"""Check a packaged app: python packaging/smoke.py path/to/TurkerAI(.exe)"""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from turkerai.security import COOKIE, Keys  # noqa: E402

START_SECONDS = 90


def wait_for_address(data: Path, process: subprocess.Popen) -> str:
    limit = time.monotonic() + START_SECONDS
    while time.monotonic() < limit:
        if process.poll() is not None:
            raise SystemExit(f"The app ended with code {process.returncode}")
        try:
            address = f"http://127.0.0.1:{json.loads((data / 'instance.json').read_text())['port']}"
            httpx.get(f"{address}/api/ping", timeout=2).raise_for_status()
            return address
        except (OSError, ValueError, httpx.HTTPError):
            time.sleep(0.3)
    raise SystemExit("The app did not start")


def check(client: httpx.Client) -> None:
    assert "Türker AI" in client.get("/").raise_for_status().text
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/api/hardware").raise_for_status().json()["ram"] > 0
    assert any(model["pick"] == "best" for model in client.get("/api/catalog").raise_for_status().json())
    # Reading a file starts a second process, which is what breaks most easily in a packaged app
    uploaded = client.post("/api/files", files={"file": ("a.txt", "Çalışıyor".encode())}).raise_for_status().json()
    assert uploaded["status"] == "ready"


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        data = Path(folder) / "veri ğ"
        process = subprocess.Popen([str(Path(sys.argv[1]).resolve()), "--no-window", "--port", "0", "--data-dir", str(data)])
        try:
            address = wait_for_address(data, process)
            cookie = Keys((data / "session.key").read_text().strip()).cookie
            headers = {"Cookie": f"{COOKIE}={cookie}"}
            with httpx.Client(base_url=address, headers=headers, timeout=60, trust_env=False) as client:
                check(client)
                client.post("/api/quit").raise_for_status()
            assert process.wait(30) == 0
        finally:
            process.kill()
    print("The packaged app works.")


if __name__ == "__main__":
    main()
