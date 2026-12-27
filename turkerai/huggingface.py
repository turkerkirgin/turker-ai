"""Search Hugging Face and describe the GGUF files of a repository."""

import re
from urllib.parse import quote

import httpx

from . import gguf
from .errors import AppError

HOST = "https://huggingface.co"
QUANT = re.compile(
    r"(UD-)?(IQ\d(?:_[A-Z]+){1,2}|Q\d_K(?:_(?:XXS|XS|S|M|L|XL))?|Q\d_[01]|TQ\d_\d|BF16|F16|F32|MXFP4)", re.I)
SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
NOT_CHAT = re.compile(r"(^|[/_.-])(mmproj|mtp|dflash|eagle\d?|dspark|draft|imatrix|vocab)([/_.-]|$)", re.I)
REPO = re.compile(r"[\w-][\w.-]{0,95}/[\w-][\w.-]{0,95}")
TASKS = {"text-generation", "image-text-to-text", "any-to-any", "conversational", "question-answering", None}


def parse_repo(text: str) -> str | None:
    """Repository id from a pasted link or 'owner/name'."""
    cleaned = re.sub(r"^https?://(www\.)?(huggingface\.co|hf\.co)/", "", text.strip())
    cleaned = "/".join(cleaned.split("?")[0].split("/")[:2])
    return cleaned if REPO.fullmatch(cleaned) else None


def group_files(tree: list[dict]) -> dict:
    """Turn a file listing into quantizations (joining split files) and vision parts."""
    groups: dict[str, dict] = {}
    vision = []
    for item in tree:
        path = item.get("path", "")
        if item.get("type") != "file" or not path.lower().endswith(".gguf"):
            continue
        entry = {"path": path, "size": item["size"], "sha256": (item.get("lfs") or {}).get("oid")}
        if "mmproj" in path.lower():
            vision.append({**entry, "quant": _quant(path)})
        elif not NOT_CHAT.search(path):
            group = groups.setdefault(SHARD.sub(".gguf", path), {"parts": [], "quant": _quant(path)})
            group["parts"].append(entry)
    files = [_joined(name, group) for name, group in groups.items() if _complete(group["parts"])]
    return {"files": sorted(files, key=lambda file: file["size"]), "vision": pick_vision(vision)}


def _quant(path: str) -> str:
    found = QUANT.findall(path.split("/")[-1]) or QUANT.findall(path)
    return "".join(found[-1]).upper() if found else "GGUF"


def _complete(parts: list[dict]) -> bool:
    match = SHARD.search(parts[0]["path"])
    return len(parts) == (int(match[2]) if match else 1)


def _joined(name: str, group: dict) -> dict:
    parts = sorted(group["parts"], key=lambda part: part["path"])
    return {"name": name, "quant": group["quant"], "size": sum(part["size"] for part in parts), "parts": parts}


def pick_vision(options: list[dict]) -> dict | None:
    """Half precision is the safest vision part; full precision only wastes memory."""
    order = {"F16": 0, "BF16": 1, "Q8_0": 2}
    return min(options, key=lambda item: (order.get(item["quant"], 3), item["size"]), default=None)


class HuggingFace:
    def __init__(self, token, client: httpx.AsyncClient | None = None):
        self._token = token
        self._client = client or httpx.AsyncClient(timeout=25, follow_redirects=True)
        self._headers_cache: dict[str, dict] = {}

    async def _get(self, path: str, **params):
        headers = {"Authorization": f"Bearer {self._token()}"} if self._token() else {}
        try:
            response = await self._client.get(f"{HOST}{path}", params=params, headers=headers)
        except httpx.HTTPError as error:
            raise AppError("hub_unreachable", 502) from error
        if response.status_code in (401, 403):
            raise AppError("gated", 403)
        if response.status_code == 404:
            raise AppError("repo_not_found", 404)
        if response.status_code >= 400:
            raise AppError("hub_unreachable", 502)
        return response

    async def search(self, query: str, sort: str = "trending", limit: int = 30) -> list[dict]:
        keys = {"trending": "trendingScore", "downloads": "downloads", "likes": "likes", "new": "createdAt"}
        repo = parse_repo(query) if "/" in query else None
        response = await self._get("/api/models", filter="gguf", search=repo or query,
                                   sort=keys.get(sort, "trendingScore"), direction=-1, limit=limit)
        return [{"repo": item["id"], "downloads": item.get("downloads", 0), "likes": item.get("likes", 0),
                 "created": item.get("createdAt", "")[:10], "gated": bool(item.get("gated")),
                 "vision": item.get("pipeline_tag") in ("image-text-to-text", "any-to-any")}
                for item in response.json() if item.get("pipeline_tag") in TASKS]

    async def details(self, repo: str) -> dict:
        if not REPO.fullmatch(repo):
            raise AppError("repo_not_found", 404)
        info = (await self._get(f"/api/models/{repo}")).json()
        revision = info.get("sha", "main")
        tree = (await self._get(f"/api/models/{repo}/tree/{revision}", recursive="true")).json()
        grouped = group_files(tree)
        if not grouped["files"]:
            raise AppError("no_gguf", repo=repo)
        card = info.get("cardData") or {}
        license_name = card.get("license") or ""
        return {"repo": repo, "revision": revision, "gated": bool(info.get("gated")),
                "license": license_name if isinstance(license_name, str) else ", ".join(license_name),
                "downloads": info.get("downloads", 0), "likes": info.get("likes", 0),
                "info": await self._header(repo, revision, grouped["files"][0]), **grouped}

    async def _header(self, repo: str, revision: str, file: dict) -> dict:
        """Model dimensions from the first bytes of the smallest file; {} when unreadable."""
        key = f"{repo}@{revision}"
        if key not in self._headers_cache:
            headers = {"Range": f"bytes=0-{gguf.HEADER_BYTES - 1}"}
            if self._token():
                headers["Authorization"] = f"Bearer {self._token()}"
            data = bytearray()
            try:
                url = file_url(repo, revision, file["parts"][0]["path"])
                async with self._client.stream("GET", url, headers=headers) as response:
                    async for block in response.aiter_bytes():
                        data += block
                        if len(data) >= gguf.HEADER_BYTES or response.status_code >= 400:
                            break
                self._headers_cache[key] = gguf.summarize(gguf.parse_header(bytes(data)))
            except (httpx.HTTPError, ValueError):
                return {}
        return self._headers_cache[key]

    async def close(self) -> None:
        await self._client.aclose()


def file_url(repo: str, revision: str, path: str) -> str:
    return f"{HOST}/{repo}/resolve/{quote(revision, safe='')}/{quote(path)}"
