"""Start the app: one instance, a local server, and a window."""

import argparse
import logging
import multiprocessing
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from . import __version__
from .instance import InstanceLock, announce, wait_for_running
from .paths import Paths, default_data_dir
from .security import Keys, load_token

DEFAULT_PORT = 8775
log = logging.getLogger("turkerai")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="turkerai", description="Run open AI models on your own computer.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--data-dir", type=Path, help="folder for chats, models and settings")
    parser.add_argument("--no-window", action="store_true", help="only start the server and print its address")
    parser.add_argument("--version", action="version", version=__version__)
    return parser.parse_args()


def _logging(paths: Paths) -> None:
    handlers: list[logging.Handler] = [
        RotatingFileHandler(paths.logs / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("httpx", "primp", "ddgs"):  # these write addresses with the user's search words
        logging.getLogger(name).setLevel(logging.ERROR)


def _bind(port: int) -> socket.socket:
    """Take the wanted port or, when another program has it, any free one."""
    for candidate in (port, 0):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", candidate))
            return listener
        except OSError:
            listener.close()
    raise SystemExit("No free port")


def _app_browser() -> str | None:
    """Edge or Chrome can show a page as its own window without tabs."""
    if sys.platform == "win32":
        roots = [os.environ.get(name) for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        parts = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
        candidates = [Path(root) / part for part in parts for root in roots if root]
    elif sys.platform == "darwin":
        candidates = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                      Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    else:
        names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
        candidates = [Path(found) for name in names if (found := shutil.which(name))]
    return next((str(path) for path in candidates if path.exists()), None)


def open_window(link: str) -> None:
    browser = _app_browser()
    if browser:
        try:
            subprocess.Popen([browser, f"--app={link}", "--window-size=1280,860"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            log.warning("could not start %s", browser)
    webbrowser.open(link)


def _open_when_ready(server: uvicorn.Server, link: str, show: bool) -> None:
    while not server.started and not server.should_exit:
        time.sleep(0.05)
    if server.should_exit:
        return
    _show(link, show)


def main() -> None:
    multiprocessing.freeze_support()
    options = _arguments()
    paths = Paths((options.data_dir or default_data_dir()).resolve()).create()
    _logging(paths)
    lock = InstanceLock(paths)
    if lock.take():
        _serve(paths, options)
    else:
        _join_running(paths, options)
    lock.close()


def _show(link: str, window: bool) -> None:
    if window:
        open_window(link)
    elif sys.stdout:
        print(f"Türker AI: {link}", flush=True)


def _join_running(paths: Paths, options: argparse.Namespace) -> None:
    """The app is already open (or just starting): show its window instead of a second copy."""
    keys = Keys(load_token(paths.root / "session.key"))
    address = wait_for_running(paths, keys)
    if not address:
        raise SystemExit("Türker AI is running but does not answer. Close it in the task manager and try again.")
    _show(f"{address}/start?k={keys.link_key()}", not options.no_window)


def _serve(paths: Paths, options: argparse.Namespace) -> None:
    from .server import create_app
    listener = _bind(options.port)
    port = listener.getsockname()[1]
    app = create_app(paths, request_exit=lambda: setattr(server, "should_exit", True))
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=3))
    announce(paths, port)
    link = f"http://127.0.0.1:{port}/start?k={app.state.keys.link_key()}"
    threading.Thread(target=_open_when_ready, args=(server, link, not options.no_window), daemon=True).start()
    try:
        server.run(sockets=[listener])
    finally:
        paths.instance_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
