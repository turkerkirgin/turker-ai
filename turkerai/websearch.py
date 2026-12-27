"""Web search and weather for the tools.

"auto" needs no account but reads public result pages, which search engines sometimes
refuse. The other providers are official interfaces with a key, or the user's own SearXNG.
"""

import asyncio
import logging
from urllib.parse import urlsplit

import httpx

from .errors import AppError
from .textutil import shorten

log = logging.getLogger(__name__)
RESULTS = 6
TIMEOUT = 12
FREE_ENGINES = ("yahoo", "duckduckgo", "brave", "mojeek")
GEOCODER = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "rime fog", 51: "light drizzle",
         53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
         67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
         81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
         96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def _link(title, url, snippet) -> dict:
    return {"title": shorten(str(title or url), 160), "url": str(url), "snippet": shorten(str(snippet or ""), 320)}


def _free_engine(engine: str, query: str) -> list[dict]:
    from ddgs import DDGS
    from ddgs.exceptions import DDGSException
    try:
        found = DDGS(timeout=TIMEOUT).text(query, max_results=RESULTS, backend=engine)
    except DDGSException as error:
        log.info("search engine %s gave nothing: %s", engine, type(error).__name__)
        return []
    return [_link(item.get("title"), item.get("href"), item.get("body")) for item in found
            if str(item.get("href", "")).startswith("http")]


async def _free(query: str, **_) -> list[dict]:
    for engine in FREE_ENGINES:
        links = await asyncio.to_thread(_free_engine, engine, query)
        if links:
            return links
    raise AppError("search_blocked", 502)


async def _brave(query: str, *, client: httpx.AsyncClient, key: str, **_) -> list[dict]:
    reply = await client.get("https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": RESULTS},
                             headers={"X-Subscription-Token": key})
    reply.raise_for_status()
    return [_link(item.get("title"), item["url"], item.get("description"))
            for item in reply.json().get("web", {}).get("results", [])]


async def _tavily(query: str, *, client: httpx.AsyncClient, key: str, **_) -> list[dict]:
    reply = await client.post("https://api.tavily.com/search", json={"query": query, "max_results": RESULTS},
                              headers={"Authorization": f"Bearer {key}"})
    reply.raise_for_status()
    return [_link(item.get("title"), item["url"], item.get("content")) for item in reply.json().get("results", [])]


async def _searxng(query: str, *, client: httpx.AsyncClient, url: str, **_) -> list[dict]:
    if urlsplit(url).scheme not in ("http", "https"):
        raise AppError("bad_url")
    reply = await client.get(f"{url.rstrip('/')}/search", params={"q": query, "format": "json"})
    reply.raise_for_status()
    return [_link(item.get("title"), item["url"], item.get("content"))
            for item in reply.json().get("results", [])[:RESULTS]]


PROVIDERS = {"auto": _free, "brave": _brave, "tavily": _tavily, "searxng": _searxng}


async def search(query: str, provider: str = "auto", key: str = "", url: str = "") -> list[dict]:
    """Up to six results as {title, url, snippet}."""
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        try:
            return await PROVIDERS[provider](query, client=client, key=key, url=url)
        except (httpx.HTTPError, ValueError, KeyError) as error:
            log.info("search provider %s failed: %s", provider, type(error).__name__)
            raise AppError("search_failed", 502) from error


async def weather(place: str) -> str:
    """Current weather and a four-day forecast from Open-Meteo, as plain text for the model."""
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        try:
            found = (await client.get(GEOCODER, params={"name": place, "count": 1})).raise_for_status().json()
            if not found.get("results"):
                raise AppError("place_not_found", place=place)
            spot = found["results"][0]
            data = (await client.get(FORECAST, params={
                "latitude": spot["latitude"], "longitude": spot["longitude"], "timezone": "auto", "forecast_days": 4,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
                "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
            })).raise_for_status().json()
            return _describe(spot, data)
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise AppError("search_failed", 502) from error


def _describe(spot: dict, data: dict) -> str:
    current, daily = data["current"], data["daily"]
    lines = [f"{spot['name']}, {spot.get('country', '')} · {current['time']}",
             f"Now: {current['temperature_2m']} °C (feels like {current['apparent_temperature']} °C), "
             f"{CODES.get(current['weather_code'], 'unknown')}, humidity {current['relative_humidity_2m']}%, "
             f"wind {current['wind_speed_10m']} km/h"]
    for index, day in enumerate(daily["time"]):
        lines.append(f"{day}: {CODES.get(daily['weather_code'][index], 'unknown')}, "
                     f"{daily['temperature_2m_min'][index]}–{daily['temperature_2m_max'][index]} °C, "
                     f"rain chance {daily['precipitation_probability_max'][index]}%")
    return "\n".join([*lines, "Source: https://open-meteo.com"])
