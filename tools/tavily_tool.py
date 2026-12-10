import hashlib
import json
import logging
import os
import re
import time
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from tavily import TavilyClient

from tools.cache import TTLCache, get_cache

load_dotenv()

logger = logging.getLogger(__name__)

TAVILY_CACHE_TTL_SECONDS = int(os.getenv("TAVILY_CACHE_TTL_SECONDS", "1800"))
_client: TavilyClient | None = None

_AMENITY_KEYWORDS: list[tuple[str, str]] = [
    ("free wi-fi", "Free Wi-Fi"),
    ("wifi", "Wi-Fi"),
    ("breakfast", "Breakfast"),
    ("pool", "Swimming Pool"),
    ("spa", "Spa & Wellness"),
    ("gym", "Fitness Center"),
    ("fitness", "Fitness Center"),
    ("airport", "Airport Access"),
    ("shuttle", "Shuttle"),
    ("rooftop", "Rooftop"),
    ("central", "Central Location"),
    ("downtown", "City Center"),
    ("beach", "Beach Access"),
    ("metro", "Near Metro"),
    ("station", "Near Transit"),
    ("family", "Family Friendly"),
    ("restaurant", "On-site Dining"),
]

_BLOCKED_IMAGE_PATTERNS = (
    "logo",
    "icon",
    "favicon",
    "avatar",
    "sprite",
    ".svg",
    "placeholder",
    "1x1",
)


def get_tavily_client() -> TavilyClient:
    global _client
    if _client is None:
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key:
            raise ValueError(
                "TAVILY_API_KEY is missing. Please add it to your .env file."
            )
        _client = TavilyClient(api_key=api_key)
    return _client


def _infer_price_tier(text: str) -> str:
    lower = text.lower()
    if any(
        k in lower
        for k in ("luxury", "5-star", "5 star", "five-star", "resort", "boutique luxury")
    ):
        return "Luxury"
    if any(
        k in lower
        for k in ("budget", "cheap", "affordable", "hostel", "backpacker", "economy")
    ):
        return "Budget"
    if any(
        k in lower
        for k in ("mid-range", "4-star", "4 star", "3-star", "3 star", "business")
    ):
        return "Mid-Range"
    return "Flexible"


def _extract_amenities(text: str) -> list[str]:
    lower = text.lower()
    found: list[str] = []
    for keyword, label in _AMENITY_KEYWORDS:
        if keyword in lower and label not in found:
            found.append(label)
        if len(found) >= 6:
            break
    return found


def _build_hotel_id(title: str, url: str) -> str:
    seed = (url or title or "hotel").strip().lower()
    return f"htl_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:10]}"


def _extract_domain(url: str) -> str:
    if not url:
        return "travel-guide"
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.") or "travel-guide"


def _normalize_images(raw_images: Any, fallback_caption: str = "") -> list[dict[str, str]]:
    """Normalize Tavily image items (str URL or {url, description}) and filter junk URLs."""
    if not isinstance(raw_images, list):
        return []

    seen: set[str] = set()
    cleaned: list[dict[str, str]] = []
    for entry in raw_images:
        if isinstance(entry, str):
            url = entry.strip()
            caption = fallback_caption
        elif isinstance(entry, dict):
            url = str(entry.get("url") or "").strip()
            caption = str(entry.get("description") or fallback_caption).strip()
        else:
            continue

        if not url.startswith(("https://", "http://")):
            continue
        lower_url = url.lower()
        if any(bad in lower_url for bad in _BLOCKED_IMAGE_PATTERNS):
            continue
        if url in seen:
            continue

        seen.add(url)
        cleaned.append({"url": url, "caption": caption[:160]})
        if len(cleaned) >= 10:
            break

    return cleaned


def _format_hotels_markdown(hotels: list[dict[str, Any]]) -> str:
    if not hotels:
        return "No hotel search results found."
    lines = []
    for idx, hotel in enumerate(hotels, 1):
        lines.append(
            f"{idx}. **{hotel['name']}**\n  {hotel['url']}\n {hotel['summary']}"
        )
    return "\n\n".join(lines)


def parse_hotels_from_markdown(markdown: str, query: str = "") -> list[dict[str, Any]]:
    """Parse structured hotel items from formatted Markdown fallback."""
    if not markdown or "No hotel search results" in markdown:
        return []

    pattern = re.compile(
        r"(?:^|\n)\d+\.\s+\*\*(.+?)\*\*\s*\n\s*(https?://\S+)?\s*\n\s*(.+?)(?=\n\n\d+\.\s+\*\*|\Z)",
        re.DOTALL,
    )
    hotels: list[dict[str, Any]] = []
    for match in pattern.finditer(markdown):
        name = match.group(1).strip()
        url = (match.group(2) or "").strip()
        summary = " ".join(match.group(3).strip().split())
        combined = f"{name} {summary}"
        hotels.append(
            {
                "id": _build_hotel_id(name, url),
                "name": name,
                "url": url,
                "source_domain": _extract_domain(url),
                "summary": summary[:300],
                "details": summary,
                "match_score": 88,
                "price_tier": _infer_price_tier(combined),
                "amenities": _extract_amenities(combined),
                "image_url": "",
                "images": [],
                "query": query,
            }
        )
    return hotels


def _tavily_query_with_retry(
    client: TavilyClient,
    *,
    query: str,
    max_results: int,
    include_images: bool = True,
) -> dict[str, Any] | None:
    for attempt in range(1, 4):
        try:
            return client.search(
                query=query,
                max_results=max_results,
                include_images=include_images,
                include_image_descriptions=include_images,
            )
        except TypeError:
            # Older tavily-python fallback if include_image_descriptions is unsupported
            try:
                return client.search(
                    query=query,
                    max_results=max_results,
                    include_images=include_images,
                )
            except Exception as exc:
                logger.warning("Tavily search attempt %d/3 failed: %s", attempt, exc)
        except Exception as exc:
            logger.warning("Tavily search attempt %d/3 failed: %s", attempt, exc)
        if attempt < 3:
            time.sleep(0.5 * attempt)
    return None


def tavily_search_hotels(query: str, max_results: int = 6) -> dict[str, Any]:
    """Search hotels via Tavily and return structured hotel items, photos, and Markdown."""
    cache = get_cache()
    cache_key = TTLCache.build_key("tavily_hotels_v2", f"{query}:{max_results}")
    cached = cache.get(cache_key)
    if cached is not None:
        try:
            return json.loads(cached)
        except json.JSONDecodeError:
            pass

    try:
        client = get_tavily_client()
    except ValueError as exc:
        return {
            "hotels": [],
            "photos": [],
            "markdown": f"Hotel search unavailable: {exc}",
            "error": str(exc),
        }

    response = _tavily_query_with_retry(
        client,
        query=query,
        max_results=max_results,
        include_images=True,
    )
    if response is None:
        return {
            "hotels": [],
            "photos": [],
            "markdown": "Hotel search failed after retries.",
            "error": "Hotel search failed after retries.",
        }

    photos = _normalize_images(response.get("images"), fallback_caption=query)

    hotels: list[dict[str, Any]] = []
    for idx, item in enumerate(response.get("results", [])):
        name = (item.get("title") or "Recommended Hotel").strip()
        url = (item.get("url") or "").strip()
        raw_content = (item.get("content") or "").strip()

        summary = raw_content
        if len(summary) > 300:
            summary = summary[:300].rsplit(" ", 1)[0] + "..."

        details = raw_content[:1200] if raw_content else summary
        raw_score = item.get("score")
        match_score = (
            max(60, min(99, round(float(raw_score) * 100)))
            if isinstance(raw_score, (int, float))
            else 85
        )
        combined = f"{name} {details}"

        # Assign a primary photo + gallery slice from Tavily results for this search
        primary_photo = photos[idx % len(photos)]["url"] if photos else ""
        hotel_gallery = (
            [photos[idx % len(photos)]]
            + [p for i, p in enumerate(photos) if i != (idx % len(photos))][:4]
            if photos
            else []
        )

        hotels.append(
            {
                "id": _build_hotel_id(name, url),
                "name": name,
                "url": url,
                "source_domain": _extract_domain(url),
                "summary": summary,
                "details": details,
                "match_score": match_score,
                "price_tier": _infer_price_tier(combined),
                "amenities": _extract_amenities(combined),
                "image_url": primary_photo,
                "images": hotel_gallery,
                "query": query,
            }
        )

    payload = {
        "hotels": hotels,
        "photos": photos,
        "markdown": _format_hotels_markdown(hotels),
    }
    if hotels or photos:
        cache.set(cache_key, json.dumps(payload), ttl_seconds=TAVILY_CACHE_TTL_SECONDS)

    return payload


def tavily_search_destination_photos(query: str, limit: int = 8) -> list[dict[str, str]]:
    """Fetch scenic destination & landmark photos via Tavily (cached)."""
    cache = get_cache()
    cache_key = TTLCache.build_key("tavily_trip_photos", f"{query}:{limit}")
    cached = cache.get(cache_key)
    if cached is not None:
        try:
            return json.loads(cached)
        except json.JSONDecodeError:
            pass

    try:
        client = get_tavily_client()
    except ValueError:
        return []

    response = _tavily_query_with_retry(
        client,
        query=f"top scenic tourist attractions landmarks {query}",
        max_results=4,
        include_images=True,
    )
    if not response:
        return []

    photos = _normalize_images(response.get("images"), fallback_caption=query)[:limit]
    if photos:
        cache.set(cache_key, json.dumps(photos), ttl_seconds=TAVILY_CACHE_TTL_SECONDS)
    return photos


def tavily_search(query: str, max_results: int = 5) -> str:
    """Backward-compatible Markdown hotel/destination search wrapper."""
    result = tavily_search_hotels(query=query, max_results=max_results)
    return result["markdown"]
