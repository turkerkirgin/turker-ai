"""Rebuild turkerai/data/catalog.json: pins revision, sizes and checksums from Hugging Face.

Usage: python scripts/update_catalog.py
Edit MODELS to add or remove a model. `rank` orders models by general ability (higher = stronger).
"""

import asyncio
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from turkerai.huggingface import HOST, HuggingFace  # noqa: E402

OUTPUT = Path(__file__).resolve().parent.parent / "turkerai" / "data" / "catalog.json"
KEEP = {"Q3_K_M", "Q4_K_M", "Q5_K_M", "Q6_K", "Q8_0", "UD-Q3_K_M", "UD-Q3_K_XL", "UD-Q4_K_M", "UD-Q4_K_XL",
        "UD-Q2_K_XL", "UD-Q5_K_M", "UD-Q6_K", "MXFP4"}

MODELS = [
    ("qwen3.5-0.8b", "Qwen 3.5 0.8B", "Alibaba", 10, "ggml-org/Qwen3.5-0.8B-GGUF", ["vision"],
     "Çok küçük; eski bilgisayarlarda bile çalışır. Basit sorular için.",
     "Tiny; runs even on old computers. For simple questions."),
    ("qwen3.5-2b", "Qwen 3.5 2B", "Alibaba", 20, "unsloth/Qwen3.5-2B-GGUF", ["vision"],
     "Küçük ve hızlı; ekran kartı olmayan bilgisayarlar için.",
     "Small and quick; for computers without a graphics card."),
    ("gemma-4-e2b", "Gemma 4 E2B", "Google", 25, "unsloth/gemma-4-E2B-it-GGUF", ["vision"],
     "Dizüstüler için hafif, çok dilli model.", "Light multilingual model for laptops."),
    ("qwen3.5-4b", "Qwen 3.5 4B", "Alibaba", 35, "unsloth/Qwen3.5-4B-GGUF", ["vision", "reasoning"],
     "Hız ve kalite dengesi; 4-6 GB ekran kartları için.",
     "Balances speed and quality; for 4-6 GB graphics cards."),
    ("gemma-4-e4b", "Gemma 4 E4B", "Google", 40, "unsloth/gemma-4-E4B-it-GGUF", ["vision", "reasoning"],
     "Çok dilli günlük sohbet ve yazı işleri.", "Multilingual everyday chat and writing."),
    ("qwen3.5-9b", "Qwen 3.5 9B", "Alibaba", 50, "unsloth/Qwen3.5-9B-GGUF", ["vision", "reasoning"],
     "8 GB ekran kartları için güçlü genel model.", "Strong general model for 8 GB graphics cards."),
    ("gemma-4-12b", "Gemma 4 12B", "Google", 55, "unsloth/gemma-4-12B-it-qat-GGUF", ["vision", "reasoning"],
     "Yazı ve çeviri için; 10-12 GB ekran kartlarına uygun.",
     "For writing and translation; suits 10-12 GB graphics cards."),
    ("gpt-oss-20b", "gpt-oss 20B", "OpenAI", 60, "ggml-org/gpt-oss-20b-GGUF", ["reasoning"],
     "OpenAI'ın açık modeli; mantık soruları ve kod. Resim göremez.",
     "OpenAI's open model; reasoning and code. Cannot see images."),
    ("gemma-4-26b-a4b", "Gemma 4 26B A4B", "Google", 66, "unsloth/gemma-4-26B-A4B-it-GGUF", ["vision", "reasoning"],
     "Uzman karışımı: büyük model kalitesi, küçük model hızı. 24 GB+ RAM ister.",
     "Mixture of experts: large-model quality at small-model speed. Wants 24 GB+ RAM."),
    ("qwen3-coder-30b", "Qwen3 Coder 30B", "Alibaba", 62, "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF", ["code"],
     "Programlama için eğitilmiş uzman karışımı model.", "Mixture-of-experts model trained for programming."),
    ("qwen3.8-27b", "Qwen 3.8 27B", "Alibaba", 75, "unsloth/Qwen3.8-27B-GGUF", ["vision", "reasoning"],
     "24 GB ekran kartları için üst düzey genel model.", "High-end general model for 24 GB graphics cards."),
    ("muse-glimmer-1.5-30b", "Muse Glimmer 1.5 30B", "Meta", 78, "unsloth/Muse-Glimmer-1.5-30B-GGUF",
     ["vision", "reasoning"],
     "Yeni nesil genel model; 24 GB ekran kartı önerilir.", "New-generation general model; 24 GB graphics card advised."),
    ("qwen4-35b-a3b", "Qwen 4 35B A3B", "Alibaba", 85, "unsloth/Qwen4-35B-A3B-GGUF", ["vision", "reasoning"],
     "Katalogdaki en yeni uzman karışımı model; 48 GB+ RAM ister.",
     "The newest mixture-of-experts model here; wants 48 GB+ RAM."),
]


def _slim(files: list[dict]) -> list[dict]:
    kept = [file for file in files if file["quant"] in KEEP]
    return kept or files


async def build() -> dict:
    hub = HuggingFace(lambda: "")
    try:
        details = await asyncio.gather(*(hub.details(entry[4]) for entry in MODELS))
    finally:
        await hub.close()
    models = []
    for (model_id, name, maker, rank, repo, tags, tr, en), detail in zip(MODELS, details, strict=True):
        models.append({"id": model_id, "name": name, "maker": maker, "rank": rank, "repo": repo,
                       "revision": detail["revision"], "license": detail["license"], "tags": tags,
                       "about": {"tr": tr, "en": en}, "info": detail["info"],
                       "vision": detail["vision"] if "vision" in tags else None, "files": _slim(detail["files"])})
    return {"models": models}


EXTRAS = {  # single files used by the picture and document-search features
    "embedding": ("ggml-org/embeddinggemma-2-GGUF", "embeddinggemma-2-Q8_0.gguf"),
    "diffusion": ("unsloth/Z-Image-Turbo-GGUF", "z-image-turbo-Q4_K_M.gguf"),
    "text": ("unsloth/Qwen3-4B-Instruct-2507-GGUF", "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
    "vae": ("Comfy-Org/z_image_turbo", "split_files/vae/ae.safetensors"),
}


async def pin(client: httpx.AsyncClient, repo: str, path: str) -> dict:
    info = (await client.get(f"{HOST}/api/models/{repo}")).raise_for_status().json()
    tree = (await client.get(f"{HOST}/api/models/{repo}/tree/{info['sha']}", params={"recursive": "true"})).json()
    file = next(item for item in tree if item["path"] == path)
    return {"repo": repo, "path": path, "revision": info["sha"], "size": file["size"], "sha256": file["lfs"]["oid"]}


async def build_extras() -> dict:
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        pins = await asyncio.gather(*(pin(client, *source) for source in EXTRAS.values()))
    named = dict(zip(EXTRAS, pins, strict=True))
    return {"embedding": named.pop("embedding"), "image": named}


if __name__ == "__main__":
    extras = asyncio.run(build_extras())
    OUTPUT.with_name("extras.json").write_text(json.dumps(extras, indent=1) + "\n", encoding="utf-8")
    catalog = asyncio.run(build())
    OUTPUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for model in catalog["models"]:
        print(model["name"], model["license"], [(f["quant"], round(f["size"] / 1e9, 1)) for f in model["files"]],
              "vision" if model["vision"] else "")
