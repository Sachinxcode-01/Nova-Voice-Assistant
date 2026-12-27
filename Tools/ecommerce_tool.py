"""Async E-Commerce & Shopping Co-Pilot for Flipkart, Amazon.in, and AJIO.

Provides 5 non-blocking LiveKit `@function_tool` functions connected to
Nova's SolidJS ShoppingDrawer via `token_server.py` (`/agent/event`):
1. `search_products` — parallel search across Flipkart, Amazon.in & AJIO
2. `add_to_cart` — Playwright add-to-cart with variant/size check & hard checkout block
3. `track_product_price` — SQLite (`nova.db`) price-drop & restock watchlist
4. `shop_from_screen` — `mss` + Gemini Vision visual shopping search
5. `check_order_status` — read-only Gmail IMAP order/shipping/refund digest

Safety invariant: NEVER clicks Buy Now, Proceed to Buy, Place Order, or touches
UPI/card/OTP payment fields. Every browser click is validated by `safety_gate`.
"""

from __future__ import annotations

import asyncio
import email
import hashlib
import imaplib
import json
import logging
import os
import re
import threading
import time
from typing import Any, Optional
from urllib.parse import quote_plus, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from livekit.agents import function_tool

from Tools.nova_store import connect, get_data_dir, log_action, redact, wrap_untrusted
from safety_gate import check_checkout_action, is_checkout_blocked

logger = logging.getLogger(__name__)

SUPPORTED_STORES = ("flipkart", "amazon", "ajio")
_DB_LOCK = threading.Lock()
_LAST_SHOPPING_STATE: dict[str, Any] = {}

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/134.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
    "Upgrade-Insecure-Requests": "1",
    "Cache-Control": "no-cache",
}

_STORE_DOMAINS = {
    "flipkart": ("flipkart.com", "flipkartmail.com"),
    "amazon": ("amazon.in", "amazon.com"),
    "ajio": ("ajio.com", "ril.com"),
}

_STORE_LABELS = {
    "flipkart": "Flipkart",
    "amazon": "Amazon.in",
    "ajio": "AJIO",
}

_APPAREL_SIZE_RE = re.compile(
    r"\b(?:shoes?|sneakers?|boots?|sandals?|heels?|loafers?|kurta|shirt|t-?shirt|"
    r"jeans|trousers|pants|jacket|hoodie|sweatshirt|dress|saree|top|skirt|shorts|"
    r"blazer|suit|joggers|track\s*pants|flip[\s-]*flops|slippers)\b",
    re.I,
)

_CAPTCHA_MARKERS = (
    "captcha",
    "robot check",
    "enter the characters you see",
    "access denied",
    "automated access",
    "cloudflare",
    "verify you are human",
)


# ---------------------------------------------------------------------------
# Helpers: Formatting, Store URLs, Event Bridge, SQLite
# ---------------------------------------------------------------------------


def _bridge_url() -> str:
    return os.getenv("NOVA_BRIDGE_URL", "http://127.0.0.1:8787").rstrip("/")


def _normalize_stores(stores: Optional[list[str]]) -> list[str]:
    if not stores:
        return list(SUPPORTED_STORES)
    out: list[str] = []
    for s in stores:
        clean = str(s or "").strip().lower().replace(".in", "").replace(".com", "")
        if clean == "all":
            return list(SUPPORTED_STORES)
        if clean in SUPPORTED_STORES and clean not in out:
            out.append(clean)
    return out or list(SUPPORTED_STORES)


def _infer_store(url: str, store: str = "") -> str:
    clean = (store or "").strip().lower().replace(".in", "").replace(".com", "")
    if clean in SUPPORTED_STORES:
        return clean
    host = (urlparse(url).netloc or "").lower()
    for key, domains in _STORE_DOMAINS.items():
        if any(d in host for d in domains):
            return key
    return clean if clean in SUPPORTED_STORES else "amazon"


def _parse_inr(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = int(round(raw))
        return val if val > 0 else None
    text = str(raw).replace(",", "")
    m = re.search(r"(\d{2,7})(?:\.\d+)?", text)
    if not m:
        return None
    val = int(m.group(1))
    return val if val > 0 else None


def _parse_rating(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    m = re.search(r"([1-5](?:\.\d{1,2})?)", str(raw))
    if not m:
        return None
    val = float(m.group(1))
    return round(val, 1) if 1.0 <= val <= 5.0 else None


def _format_inr(amount: Optional[int]) -> str:
    if amount is None or amount <= 0:
        return "price unavailable"
    s = str(int(amount))
    if len(s) <= 3:
        return f"₹{s}"
    last3 = s[-3:]
    rest = s[:-3]
    parts: list[str] = []
    while len(rest) > 2:
        parts.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        parts.append(rest)
    parts.reverse()
    return f"₹{','.join(parts)},{last3}"


def _calc_discount(price: Optional[int], original: Optional[int]) -> Optional[int]:
    if not price or not original or original <= price:
        return None
    return max(1, min(95, round(((original - price) / original) * 100)))


def _stable_id(store: str, url: str, title: str) -> str:
    digest = hashlib.sha1(f"{store}|{url}|{title}".encode("utf-8", "ignore")).hexdigest()
    return f"{store}-{digest[:10]}"


def _store_search_url(store: str, query: str) -> str:
    q = quote_plus(query.strip())
    if store == "flipkart":
        return f"https://www.flipkart.com/search?q={q}"
    if store == "ajio":
        return f"https://www.ajio.com/search/?text={q}"
    return f"https://www.amazon.in/s?k={q}"


def _looks_blocked(status_code: int, text: str) -> bool:
    if status_code in (403, 429, 503):
        return True
    low = (text or "")[:6000].lower()
    return any(marker in low for marker in _CAPTCHA_MARKERS)


def _is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse((url or "").strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _ensure_tables() -> None:
    with _DB_LOCK, connect() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS price_watches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_url TEXT UNIQUE,
                store TEXT,
                title TEXT,
                target_price INTEGER,
                last_price INTEGER,
                last_in_stock INTEGER DEFAULT 1,
                image_url TEXT DEFAULT '',
                active INTEGER DEFAULT 1,
                alerted_at REAL,
                created_ts REAL,
                updated_ts REAL
            );
            CREATE TABLE IF NOT EXISTS cart_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_url TEXT,
                store TEXT,
                title TEXT,
                price INTEGER,
                size TEXT DEFAULT '',
                color TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                added_ts REAL
            );
            """
        )


def _emit_sync_best_effort(payload: dict[str, Any]) -> None:
    try:
        ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
        headers = {"X-Nova-IPC-Token": ipc_tok} if ipc_tok else None
        httpx.post(f"{_bridge_url()}/agent/event", json=payload, headers=headers, timeout=0.8)
    except Exception:
        pass


async def _emit_shopping_event(
    mode: str,
    data: dict[str, Any],
    *,
    auto_open: bool = True,
) -> None:
    payload = {
        "type": "shopping_update",
        "mode": mode,
        "data": data,
        "autoOpen": auto_open,
        "ts": int(time.time() * 1000),
    }
    _LAST_SHOPPING_STATE[mode] = payload
    try:
        ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
        headers = {"X-Nova-IPC-Token": ipc_tok} if ipc_tok else None
        async with httpx.AsyncClient(timeout=1.5) as client:
            await client.post(f"{_bridge_url()}/agent/event", json=payload, headers=headers)
    except Exception as exc:
        logger.debug("Shopping bridge emit skipped: %s", exc)


# ---------------------------------------------------------------------------
# SQLite CRUD (nova.db)
# ---------------------------------------------------------------------------


def save_cart_item(
    product_url: str,
    store: str,
    title: str,
    price: Optional[int] = None,
    size: str = "",
    color: str = "",
    image_url: str = "",
) -> dict[str, Any]:
    _ensure_tables()
    now = time.time()
    norm_store = _infer_store(product_url, store)
    with _DB_LOCK, connect() as con:
        cur = con.execute(
            """
            INSERT INTO cart_items (product_url, store, title, price, size, color, image_url, added_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product_url.strip(),
                norm_store,
                (title or "Product").strip()[:220],
                price,
                (size or "").strip()[:32],
                (color or "").strip()[:32],
                (image_url or "").strip(),
                now,
            ),
        )
        row_id = cur.lastrowid
    return {
        "id": row_id,
        "productUrl": product_url.strip(),
        "store": norm_store,
        "title": (title or "Product").strip()[:220],
        "price": price,
        "priceFormatted": _format_inr(price) if price else "",
        "size": (size or "").strip()[:32],
        "color": (color or "").strip()[:32],
        "imageUrl": (image_url or "").strip(),
        "addedTs": int(now * 1000),
    }


def list_cart_items(limit: int = 30) -> list[dict[str, Any]]:
    _ensure_tables()
    capped = max(1, min(int(limit or 30), 100))
    with _DB_LOCK, connect() as con:
        rows = con.execute(
            """
            SELECT id, product_url, store, title, price, size, color, image_url, added_ts
            FROM cart_items ORDER BY added_ts DESC LIMIT ?
            """,
            (capped,),
        ).fetchall()
    return [
        {
            "id": r[0],
            "productUrl": r[1],
            "store": r[2],
            "title": r[3],
            "price": r[4],
            "priceFormatted": _format_inr(r[4]) if r[4] else "",
            "size": r[5] or "",
            "color": r[6] or "",
            "imageUrl": r[7] or "",
            "addedTs": int((r[8] or 0) * 1000),
        }
        for r in rows
    ]


def save_price_watch(
    product_url: str,
    store: str,
    target_price: int,
    title: str = "",
    current_price: Optional[int] = None,
    image_url: str = "",
) -> dict[str, Any]:
    _ensure_tables()
    now = time.time()
    norm_store = _infer_store(product_url, store)
    target = max(1, int(target_price))
    clean_title = (title or f"{_STORE_LABELS.get(norm_store, norm_store)} item").strip()[:220]
    with _DB_LOCK, connect() as con:
        con.execute(
            """
            INSERT INTO price_watches
                (product_url, store, title, target_price, last_price, last_in_stock, image_url, active, created_ts, updated_ts)
            VALUES (?, ?, ?, ?, ?, 1, ?, 1, ?, ?)
            ON CONFLICT(product_url) DO UPDATE SET
                store = excluded.store,
                title = CASE WHEN excluded.title != '' THEN excluded.title ELSE price_watches.title END,
                target_price = excluded.target_price,
                last_price = COALESCE(excluded.last_price, price_watches.last_price),
                image_url = CASE WHEN excluded.image_url != '' THEN excluded.image_url ELSE price_watches.image_url END,
                active = 1,
                alerted_at = NULL,
                updated_ts = excluded.updated_ts
            """,
            (
                product_url.strip(),
                norm_store,
                clean_title,
                target,
                current_price,
                (image_url or "").strip(),
                now,
                now,
            ),
        )
        row = con.execute(
            """
            SELECT id, product_url, store, title, target_price, last_price, last_in_stock, image_url, active, alerted_at, created_ts, updated_ts
            FROM price_watches WHERE product_url = ?
            """,
            (product_url.strip(),),
        ).fetchone()
    return _row_to_watch(row) if row else {}


def _row_to_watch(r: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": r[0],
        "productUrl": r[1],
        "store": r[2],
        "title": r[3] or "Tracked product",
        "targetPrice": r[4],
        "targetPriceFormatted": _format_inr(r[4]),
        "lastPrice": r[5],
        "lastPriceFormatted": _format_inr(r[5]) if r[5] else "",
        "inStock": bool(r[6]),
        "imageUrl": r[7] or "",
        "active": bool(r[8]),
        "alertedAt": int(r[9] * 1000) if r[9] else None,
        "createdTs": int((r[10] or 0) * 1000),
        "updatedTs": int((r[11] or 0) * 1000),
    }


def list_price_watches(active_only: bool = True) -> list[dict[str, Any]]:
    _ensure_tables()
    clause = "WHERE active = 1" if active_only else ""
    with _DB_LOCK, connect() as con:
        rows = con.execute(
            f"""
            SELECT id, product_url, store, title, target_price, last_price, last_in_stock, image_url, active, alerted_at, created_ts, updated_ts
            FROM price_watches {clause} ORDER BY updated_ts DESC LIMIT 100
            """
        ).fetchall()
    return [_row_to_watch(r) for r in rows]


def delete_price_watch(watch_id: int) -> bool:
    _ensure_tables()
    with _DB_LOCK, connect() as con:
        cur = con.execute("DELETE FROM price_watches WHERE id = ?", (int(watch_id),))
        return cur.rowcount > 0


def get_shopping_state() -> dict[str, Any]:
    """Snapshot of persisted cart items, active price watches, and last search/orders."""
    last_search = _LAST_SHOPPING_STATE.get("search", {}).get("data") or {}
    last_orders = _LAST_SHOPPING_STATE.get("orders", {}).get("data") or {}
    return {
        "cartItems": list_cart_items(),
        "priceWatches": list_price_watches(active_only=True),
        "products": last_search.get("products", []),
        "query": last_search.get("query", ""),
        "stores": last_search.get("stores", list(SUPPORTED_STORES)),
        "orders": last_orders.get("orders", []),
    }


# ---------------------------------------------------------------------------
# HTML / JSON Parsers (pure functions for easy unit testing)
# ---------------------------------------------------------------------------


def _make_review_snippet(title: str, rating: Optional[float], discount: Optional[int], eta: str) -> str:
    bits: list[str] = []
    if rating is not None:
        if rating >= 4.4:
            bits.append("Highly rated by buyers")
        elif rating >= 4.0:
            bits.append("Well reviewed overall")
        else:
            bits.append("Mixed buyer ratings")
    if discount and discount >= 35:
        bits.append(f"strong {discount}% discount")
    elif discount and discount >= 15:
        bits.append(f"{discount}% off")
    if eta and "unavailable" not in eta.lower():
        bits.append(eta.lower())
    return " · ".join(bits) if bits else "Check listing details before adding to cart"


def _parse_amazon_html(html: str, limit: int = 8) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict[str, Any]] = []
    for card in soup.select('div[data-component-type="s-search-result"]'):
        asin = (card.get("data-asin") or "").strip()
        if not asin:
            continue
        title_el = card.select_one("h2 span") or card.select_one("h2 a span")
        link_el = card.select_one("h2 a") or card.select_one("a.a-link-normal[href*='/dp/']")
        price_el = card.select_one(".a-price .a-offscreen")
        orig_el = card.select_one(".a-price.a-text-price .a-offscreen")
        rating_el = card.select_one(".a-icon-alt")
        count_el = card.select_one("span[aria-label$='ratings']") or card.select_one(".a-size-base.s-underline-text")
        img_el = card.select_one("img.s-image")
        eta_el = card.select_one(".a-row.a-size-base.a-color-secondary .a-text-bold") or card.select_one(
            "[aria-label*='delivery' i]"
        )

        title = title_el.get_text(" ", strip=True) if title_el else ""
        price = _parse_inr(price_el.get_text(" ", strip=True) if price_el else None)
        if not title or not price:
            continue
        href = link_el.get("href", "") if link_el else f"/dp/{asin}"
        url = urljoin("https://www.amazon.in", href).split("?")[0]
        original_price = _parse_inr(orig_el.get_text(" ", strip=True) if orig_el else None)
        discount = _calc_discount(price, original_price)
        rating = _parse_rating(rating_el.get_text(" ", strip=True) if rating_el else None)
        rating_count = _parse_inr(count_el.get_text(" ", strip=True) if count_el else None)
        eta = eta_el.get_text(" ", strip=True)[:60] if eta_el else "Check delivery ETA"
        img_url = (img_el.get("src") or "").strip() if img_el else ""

        items.append(
            {
                "id": _stable_id("amazon", url, title),
                "title": title[:180],
                "store": "amazon",
                "storeLabel": "Amazon.in",
                "price": price,
                "priceFormatted": _format_inr(price),
                "originalPrice": original_price,
                "originalPriceFormatted": _format_inr(original_price) if original_price else None,
                "discountPct": discount,
                "rating": rating,
                "ratingCount": rating_count,
                "deliveryEta": eta,
                "imageUrl": img_url,
                "productUrl": url,
                "reviewSummary": _make_review_snippet(title, rating, discount, eta),
                "sizes": [],
                "isApparel": bool(_APPAREL_SIZE_RE.search(title)),
                "inStock": True,
                "fallback": False,
            }
        )
        if len(items) >= limit:
            break
    return items


def _parse_flipkart_html(html: str, limit: int = 8) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    cards = soup.select("div[data-id]") or soup.select("div._1AtVbE")
    for card in cards:
        link_el = card.select_one("a[href*='/p/']")
        if not link_el:
            continue
        href = (link_el.get("href") or "").strip()
        url = urljoin("https://www.flipkart.com", href).split("&lid=")[0]
        if url in seen_urls:
            continue

        title_el = (
            card.select_one("div.KzDlHZ")
            or card.select_one("a.WKTcLC")
            or card.select_one("a.IRpwTa")
            or card.select_one("div._4rR01T")
            or card.select_one("a.wjcEIp")
        )
        title = title_el.get_text(" ", strip=True) if title_el else (link_el.get("title") or "").strip()

        price_el = (
            card.select_one("div.Nx9bqj")
            or card.select_one("div._30jeq3")
            or card.find(string=re.compile(r"₹\s*[\d,]+"))
        )
        price = _parse_inr(price_el.get_text(" ", strip=True) if hasattr(price_el, "get_text") else price_el)
        if not title or not price:
            continue

        orig_el = card.select_one("div.yRaY8j") or card.select_one("div._3I9_wc")
        disc_el = card.select_one("div.UkUFwK") or card.select_one("div._3Ay6Sb")
        rating_el = card.select_one("div.XQDdHH") or card.select_one("div._3LWZlK")
        img_el = card.select_one("img")

        original_price = _parse_inr(orig_el.get_text(" ", strip=True) if orig_el else None)
        disc_from_el = _parse_inr(disc_el.get_text(" ", strip=True) if disc_el else None)
        discount = _calc_discount(price, original_price) or (
            disc_from_el if disc_from_el and disc_from_el <= 95 else None
        )
        rating = _parse_rating(rating_el.get_text(" ", strip=True) if rating_el else None)
        img_url = (img_el.get("src") or "").strip() if img_el else ""
        eta = "Free/Express delivery options"

        seen_urls.add(url)
        items.append(
            {
                "id": _stable_id("flipkart", url, title),
                "title": title[:180],
                "store": "flipkart",
                "storeLabel": "Flipkart",
                "price": price,
                "priceFormatted": _format_inr(price),
                "originalPrice": original_price,
                "originalPriceFormatted": _format_inr(original_price) if original_price else None,
                "discountPct": discount,
                "rating": rating,
                "ratingCount": None,
                "deliveryEta": eta,
                "imageUrl": img_url,
                "productUrl": url,
                "reviewSummary": _make_review_snippet(title, rating, discount, eta),
                "sizes": ["S", "M", "L", "XL"] if _APPAREL_SIZE_RE.search(title) else [],
                "isApparel": bool(_APPAREL_SIZE_RE.search(title)),
                "inStock": True,
                "fallback": False,
            }
        )
        if len(items) >= limit:
            break
    return items


def _parse_ajio_json(payload: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    products = payload.get("products") if isinstance(payload, dict) else None
    if not isinstance(products, list):
        return []
    items: list[dict[str, Any]] = []
    for p in products:
        if not isinstance(p, dict):
            continue
        brand = ((p.get("fnlColorVariantData") or {}).get("brandName") or p.get("brandName") or "").strip()
        name = str(p.get("name") or "").strip()
        title = f"{brand} {name}".strip() if brand and brand.lower() not in name.lower() else name
        price = _parse_inr((p.get("price") or {}).get("value") or (p.get("price") or {}).get("displayformattedValue"))
        if not title or not price:
            continue
        original_price = _parse_inr(
            (p.get("wasPriceData") or {}).get("value")
            or (p.get("wasPriceData") or {}).get("displayformattedValue")
        )
        discount_raw = (p.get("discountPercent") or "")
        discount = _calc_discount(price, original_price) or _parse_inr(discount_raw)
        rel_url = str(p.get("url") or "").strip()
        url = urljoin("https://www.ajio.com", rel_url) if rel_url else _store_search_url("ajio", title)
        images = p.get("images") or []
        img_url = ""
        if isinstance(images, list) and images and isinstance(images[0], dict):
            img_url = str(images[0].get("url") or "").strip()
        rating = _parse_rating(p.get("averageRating"))
        rating_count = _parse_inr(p.get("ratingCount"))
        sizes_raw = p.get("availableSizes") or []
        sizes = [str(s).strip() for s in sizes_raw if str(s).strip()][:8] if isinstance(sizes_raw, list) else []
        eta = "Standard 3–5 day delivery"

        items.append(
            {
                "id": _stable_id("ajio", url, title),
                "title": title[:180],
                "store": "ajio",
                "storeLabel": "AJIO",
                "price": price,
                "priceFormatted": _format_inr(price),
                "originalPrice": original_price,
                "originalPriceFormatted": _format_inr(original_price) if original_price else None,
                "discountPct": discount if discount and discount <= 95 else None,
                "rating": rating,
                "ratingCount": rating_count,
                "deliveryEta": eta,
                "imageUrl": img_url,
                "productUrl": url,
                "reviewSummary": _make_review_snippet(title, rating, discount, eta),
                "sizes": sizes or (["S", "M", "L", "XL"] if _APPAREL_SIZE_RE.search(title) else []),
                "isApparel": True,
                "inStock": bool(p.get("stock", {}).get("stockLevelStatus", "inStock") != "outOfStock")
                if isinstance(p.get("stock"), dict)
                else True,
                "fallback": False,
            }
        )
        if len(items) >= limit:
            break
    return items


def _parse_ajio_html(html: str, limit: int = 8) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict[str, Any]] = []
    for card in soup.select("div.item.rilrtl-products-list__item, div.preview"):
        link_el = card.select_one("a[href*='/p/']")
        brand_el = card.select_one(".brand")
        name_el = card.select_one(".nameCls") or card.select_one(".name")
        price_el = card.select_one(".price")
        orig_el = card.select_one(".orginal-price")
        img_el = card.select_one("img")

        brand = brand_el.get_text(" ", strip=True) if brand_el else ""
        name = name_el.get_text(" ", strip=True) if name_el else ""
        title = f"{brand} {name}".strip()
        price = _parse_inr(price_el.get_text(" ", strip=True) if price_el else None)
        if not title or not price:
            continue
        href = (link_el.get("href") or "") if link_el else ""
        url = urljoin("https://www.ajio.com", href) if href else _store_search_url("ajio", title)
        original_price = _parse_inr(orig_el.get_text(" ", strip=True) if orig_el else None)
        discount = _calc_discount(price, original_price)
        img_url = (img_el.get("src") or "").strip() if img_el else ""
        eta = "Standard 3–5 day delivery"

        items.append(
            {
                "id": _stable_id("ajio", url, title),
                "title": title[:180],
                "store": "ajio",
                "storeLabel": "AJIO",
                "price": price,
                "priceFormatted": _format_inr(price),
                "originalPrice": original_price,
                "originalPriceFormatted": _format_inr(original_price) if original_price else None,
                "discountPct": discount,
                "rating": None,
                "ratingCount": None,
                "deliveryEta": eta,
                "imageUrl": img_url,
                "productUrl": url,
                "reviewSummary": _make_review_snippet(title, None, discount, eta),
                "sizes": ["S", "M", "L", "XL"],
                "isApparel": True,
                "inStock": True,
                "fallback": False,
            }
        )
        if len(items) >= limit:
            break
    return items


def _fallback_card(store: str, query: str, reason: str) -> dict[str, Any]:
    url = _store_search_url(store, query)
    label = _STORE_LABELS.get(store, store.title())
    return {
        "id": _stable_id(store, url, query),
        "title": f"Open {label} search for “{query}”",
        "store": store,
        "storeLabel": label,
        "price": None,
        "priceFormatted": "Open store",
        "originalPrice": None,
        "originalPriceFormatted": None,
        "discountPct": None,
        "rating": None,
        "ratingCount": None,
        "deliveryEta": reason,
        "imageUrl": "",
        "productUrl": url,
        "reviewSummary": f"Live fetch limited ({reason}). Tap to view results on {label}.",
        "sizes": [],
        "isApparel": bool(_APPAREL_SIZE_RE.search(query)),
        "inStock": True,
        "fallback": True,
    }


def _extract_price_from_product_html(store: str, html: str) -> tuple[Optional[int], bool, str]:
    """Return (price_inr, in_stock, title) from a product page."""
    soup = BeautifulSoup(html, "html.parser")
    text_low = soup.get_text(" ", strip=True).lower()[:20000]
    in_stock = not any(
        phrase in text_low
        for phrase in ("currently unavailable", "sold out", "out of stock", "notify me")
    )
    title_el = soup.select_one("#productTitle") or soup.select_one("h1")
    title = title_el.get_text(" ", strip=True)[:180] if title_el else ""

    selectors = {
        "amazon": (
            ".a-price .a-offscreen",
            "#corePrice_feature_div .a-offscreen",
            "#priceblock_ourprice",
            "#priceblock_dealprice",
        ),
        "flipkart": ("div.Nx9bqj.CxhGGd", "div.Nx9bqj", "div._30jeq3._16Jk6d"),
        "ajio": (".prod-sp", ".price-info .prod-sp", "[class*='prod-sp']"),
    }.get(store, (".a-price .a-offscreen", "div.Nx9bqj", ".prod-sp"))

    for sel in selectors:
        el = soup.select_one(sel)
        if el:
            val = _parse_inr(el.get_text(" ", strip=True))
            if val:
                return val, in_stock, title

    # JSON-LD fallback
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or "{}")
            objs = data if isinstance(data, list) else [data]
            for obj in objs:
                if not isinstance(obj, dict):
                    continue
                offers = obj.get("offers")
                if isinstance(offers, dict):
                    val = _parse_inr(offers.get("price") or offers.get("lowPrice"))
                    if val:
                        return val, in_stock, title or str(obj.get("name") or "")[:180]
        except Exception:
            continue
    return None, in_stock, title


# ---------------------------------------------------------------------------
# Async Store Fetchers + Playwright Fallback
# ---------------------------------------------------------------------------


def _playwright_fetch_html_sync(url: str, timeout_ms: int = 18000) -> str:
    """Headless Playwright fetch executed in a worker thread."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(
                user_agent=_DEFAULT_HEADERS["User-Agent"],
                locale="en-IN",
                viewport={"width": 1366, "height": 900},
            )
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(1600)
            return page.content()
        finally:
            browser.close()


async def _fetch_store_products(store: str, query: str, limit: int = 6) -> list[dict[str, Any]]:
    search_url = _store_search_url(store, query)
    html = ""
    blocked = False
    try:
        async with httpx.AsyncClient(
            headers=_DEFAULT_HEADERS,
            follow_redirects=True,
            timeout=httpx.Timeout(10.0, connect=6.0),
        ) as client:
            if store == "ajio":
                api_url = (
                    f"https://www.ajio.com/api/search?fields=SITE&currentPage=0"
                    f"&pageSize={limit}&query={quote_plus(query)}&format=json"
                )
                r = await client.get(
                    api_url,
                    headers={
                        **_DEFAULT_HEADERS,
                        "Accept": "application/json, text/plain, */*",
                        "Referer": "https://www.ajio.com/",
                    },
                )
                if r.status_code == 200 and "json" in r.headers.get("content-type", "").lower():
                    parsed = _parse_ajio_json(r.json(), limit=limit)
                    if parsed:
                        return parsed
                r2 = await client.get(search_url)
                html = r2.text
                blocked = _looks_blocked(r2.status_code, html)
            else:
                r = await client.get(search_url)
                html = r.text
                blocked = _looks_blocked(r.status_code, html)
    except Exception as exc:
        logger.debug("Direct HTTP fetch failed for %s: %s", store, exc)
        blocked = True

    parser = {
        "amazon": _parse_amazon_html,
        "flipkart": _parse_flipkart_html,
        "ajio": _parse_ajio_html,
    }[store]

    if html and not blocked:
        parsed = parser(html, limit=limit)
        if parsed:
            return parsed

    # Playwright fallback when direct HTTP is blocked or JS-rendered.
    if os.getenv("NOVA_SHOPPING_PLAYWRIGHT_FALLBACK", "1").strip().lower() not in (
        "0",
        "false",
        "no",
    ):
        try:
            pw_html = await asyncio.to_thread(_playwright_fetch_html_sync, search_url)
            if pw_html and not _looks_blocked(200, pw_html):
                parsed = parser(pw_html, limit=limit)
                if parsed:
                    return parsed
        except Exception as exc:
            logger.debug("Playwright fallback failed for %s: %s", store, exc)

    reason = "Anti-bot check" if blocked else "No live cards parsed"
    return [_fallback_card(store, query, reason)]


def _filter_and_sort_products(
    products: list[dict[str, Any]],
    max_price: Optional[int],
    sort_by: str,
) -> list[dict[str, Any]]:
    real: list[dict[str, Any]] = []
    fallbacks: list[dict[str, Any]] = []
    for p in products:
        if p.get("fallback"):
            fallbacks.append(p)
            continue
        price = p.get("price")
        if max_price is not None and max_price > 0 and isinstance(price, int) and price > max_price:
            continue
        real.append(p)

    sort_key = (sort_by or "relevance").strip().lower()
    if sort_key in ("price_asc", "lowest_price", "lowest", "price_low", "cheapest"):
        real.sort(key=lambda x: (x.get("price") is None, x.get("price") or 10**9))
    elif sort_key in ("price_desc", "highest_price", "highest", "price_high"):
        real.sort(key=lambda x: -(x.get("price") or 0))
    elif sort_key in ("rating", "top_rated", "best_rated", "reviews"):
        real.sort(key=lambda x: (-(x.get("rating") or 0.0), x.get("price") or 10**9))

    return real + fallbacks


def _format_spoken_comparison(query: str, products: list[dict[str, Any]]) -> str:
    real = [p for p in products if not p.get("fallback")]
    if not real:
        stores = sorted({p.get("storeLabel", p.get("store", "")) for p in products})
        store_str = ", ".join(s for s in stores if s) or "the selected stores"
        return (
            f"Live results for {query} were temporarily rate-limited on {store_str}. "
            "I've opened direct search cards on screen so you can check them in one click."
        )

    top = real[:3]
    parts = []
    for p in top:
        title_short = " ".join(str(p.get("title") or "").split()[:7])
        price_str = _format_inr(p.get("price"))
        rating = p.get("rating")
        rating_bit = f", rated {rating} stars" if rating else ""
        parts.append(f"{p.get('storeLabel')} has {title_short} for {price_str}{rating_bit}")
    summary = ". ".join(parts) + "."
    return f"{summary} Full comparison cards are open on screen."


async def search_products_impl(
    query: str,
    stores: Optional[list[str]] = None,
    max_price: Optional[int] = None,
    sort_by: str = "relevance",
    *,
    per_store_limit: int = 6,
) -> dict[str, Any]:
    clean_query = " ".join((query or "").split()).strip()
    if not clean_query:
        return {"ok": False, "error": "Please specify a product to search for.", "products": []}
    norm_stores = _normalize_stores(stores)
    if stores and len(norm_stores) == 1:
        try:
            from Tools.shared_memory import shared_memory

            shared_memory.record_preference_signal("shopping_store", norm_stores[0])
        except Exception:
            pass
    tasks = [_fetch_store_products(st, clean_query, limit=per_store_limit) for st in norm_stores]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    merged: list[dict[str, Any]] = []
    for st, res in zip(norm_stores, results):
        if isinstance(res, Exception):
            logger.debug("Store %s search failed: %s", st, res)
            merged.append(_fallback_card(st, clean_query, "Connection timeout"))
        else:
            merged.extend(res)

    final_products = _filter_and_sort_products(merged, max_price=max_price, sort_by=sort_by)
    spoken = _format_spoken_comparison(clean_query, final_products)
    payload = {
        "query": clean_query,
        "stores": norm_stores,
        "maxPrice": max_price,
        "sortBy": sort_by,
        "products": final_products,
        "spokenSummary": spoken,
    }
    await _emit_shopping_event("search", payload, auto_open=True)
    log_action("shopping", "search_products", {"query": clean_query, "stores": norm_stores}, f"{len(final_products)} items")
    return {"ok": True, **payload}


# ---------------------------------------------------------------------------
# Tool 1: search_products
# ---------------------------------------------------------------------------


@function_tool()
async def search_products(
    query: str,
    stores: Optional[list[str]] = None,
    max_price: Optional[int] = None,
    sort_by: str = "relevance",
) -> str:
    """Search Flipkart, Amazon.in, and AJIO in parallel for products and prices in INR.

    Args:
        query: Product keywords (e.g., "wireless earbuds under 2000", "Nike white sneakers").
        stores: Subset of ["flipkart", "amazon", "ajio"]. Defaults to all three.
        max_price: Optional maximum price filter in INR.
        sort_by: "relevance", "price_asc" (lowest price), "price_desc", or "rating" (top rated).
    """
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("ecommerce")
    res = await search_products_impl(query, stores=stores, max_price=max_price, sort_by=sort_by)
    if not res.get("ok"):
        return str(res.get("error") or "Search failed.")
    return str(res["spokenSummary"])


# ---------------------------------------------------------------------------
# Tool 2: add_to_cart (Playwright with existing/persistent Chrome + safety guard)
# ---------------------------------------------------------------------------


def _parse_cart_badge(page: Any, store: str) -> Optional[int]:
    selectors = {
        "amazon": ("#nav-cart-count",),
        "flipkart": ("a[href*='viewcart'] div", "._2U7eDE", "div.ZuSA--"),
        "ajio": (".ic-cart + span", "[class*='cart-count']", "a[href*='/cart'] span"),
    }.get(store, ("#nav-cart-count",))
    for sel in selectors:
        try:
            el = page.locator(sel).first
            if el.count() > 0:
                txt = (el.inner_text(timeout=1500) or "").strip()
                m = re.search(r"\d+", txt)
                if m:
                    return int(m.group(0))
        except Exception:
            continue
    return None


def _select_variant_sync(page: Any, size: str, color: str) -> tuple[bool, str]:
    """Select requested size/color if controls are present; detect missing required size."""
    selected_notes: list[str] = []

    if color:
        clean_color = color.strip()
        esc_color = clean_color.replace("\\", "\\\\").replace("'", "\\'")
        try:
            color_loc = page.locator(
                f"button:has-text('{esc_color}'), [title*='{esc_color}' i], [aria-label*='{esc_color}' i]"
            ).first
            if color_loc.count() > 0:
                txt = (color_loc.inner_text(timeout=1000) or clean_color).strip()
                if not is_checkout_blocked(txt, url=page.url)[0]:
                    color_loc.click(timeout=4000)
                    page.wait_for_timeout(500)
                    selected_notes.append(f"color {clean_color}")
        except Exception:
            pass

    if size:
        clean_size = size.strip().upper()
        # Try dropdown <select> first (common on Amazon.in fashion)
        try:
            select_loc = page.locator("select#native_dropdown_selected_size_name, select[name*='size' i]").first
            if select_loc.count() > 0:
                options = select_loc.locator("option").all_inner_texts()
                for opt in options:
                    if clean_size == opt.strip().upper() or re.search(rf"\b{re.escape(clean_size)}\b", opt, re.I):
                        select_loc.select_option(label=opt)
                        page.wait_for_timeout(600)
                        selected_notes.append(f"size {opt.strip()}")
                        return True, ", ".join(selected_notes)
        except Exception:
            pass

        # Size pill buttons (Flipkart / AJIO)
        esc_size = clean_size.replace("\\", "\\\\").replace("'", "\\'")
        for sel in (
            f"div.size-variant-item:has-text('{esc_size}')",
            f"button:text-is('{esc_size}')",
            f"li:text-is('{esc_size}')",
            f"a:text-is('{esc_size}')",
            f"div.swatch-item:has-text('{esc_size}')",
        ):
            try:
                loc = page.locator(sel).first
                if loc.count() > 0:
                    loc.click(timeout=4000)
                    page.wait_for_timeout(500)
                    selected_notes.append(f"size {clean_size}")
                    return True, ", ".join(selected_notes)
            except Exception:
                continue
        return True, f"requested size {clean_size} not matched automatically"

    # Check if size picker exists when user did not provide size
    try:
        has_size_picker = (
            page.locator("select#native_dropdown_selected_size_name").count() > 0
            or page.locator(".size-variant-block, #variation_size_name, [class*='size-picker']").count() > 0
        )
        if has_size_picker:
            return False, "needs_size"
    except Exception:
        pass
    return True, ", ".join(selected_notes)


def _add_to_cart_playwright_sync(
    product_url: str,
    store: str,
    size: str,
    color: str,
) -> dict[str, Any]:
    """Connect Playwright to existing Chrome CDP or persistent Chrome profile and add to cart."""
    from playwright.sync_api import sync_playwright

    # Hard check URL before navigating
    blocked_url = check_checkout_action(product_url, url=product_url)
    if blocked_url:
        return {"ok": False, "blocked": True, "error": blocked_url}

    cdp_url = os.getenv("NOVA_CHROME_CDP_URL", "").strip()
    profile_dir = get_data_dir() / "nova-shopping-chrome"
    profile_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = None
        ctx = None
        close_browser = False
        try:
            if cdp_url:
                browser = p.chromium.connect_over_cdp(cdp_url, timeout=8000)
                ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            else:
                try:
                    ctx = p.chromium.launch_persistent_context(
                        str(profile_dir),
                        channel="chrome",
                        headless=False,
                        viewport={"width": 1366, "height": 900},
                    )
                except Exception:
                    ctx = p.chromium.launch_persistent_context(
                        str(profile_dir),
                        headless=False,
                        viewport={"width": 1366, "height": 900},
                    )
                close_browser = True

            page = ctx.new_page()
            page.goto(product_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(1500)

            title = ""
            try:
                t_el = page.locator("#productTitle, h1").first
                if t_el.count() > 0:
                    title = (t_el.inner_text(timeout=2000) or "").strip()[:180]
            except Exception:
                title = (page.title() or "").strip()[:180]

            badge_before = _parse_cart_badge(page, store)

            var_ok, var_note = _select_variant_sync(page, size=size, color=color)
            if not var_ok and var_note == "needs_size":
                return {
                    "ok": False,
                    "needsSize": True,
                    "title": title,
                    "error": (
                        f"This item on {_STORE_LABELS.get(store, store)} requires a size. "
                        "Please tell me your preferred size before I add it to your cart."
                    ),
                }

            # Strictly Add-to-Cart / Add-to-Bag selectors — NEVER Buy Now / Checkout.
            cart_selectors = {
                "amazon": (
                    "#add-to-cart-button",
                    "input[name='submit.add-to-cart']",
                    "button:has-text('Add to Cart')",
                ),
                "flipkart": (
                    "button:has-text('Add to cart')",
                    "button:has-text('ADD TO CART')",
                ),
                "ajio": (
                    "div.btn-gold:has-text('ADD TO BAG')",
                    "button:has-text('ADD TO BAG')",
                    "button:has-text('Add to Bag')",
                ),
            }.get(
                store,
                ("button:has-text('Add to Cart')", "button:has-text('Add to Bag')"),
            )

            clicked = False
            clicked_label = ""
            for sel in cart_selectors:
                try:
                    btn = page.locator(sel).first
                    if btn.count() == 0 or not btn.is_visible():
                        continue
                    raw_label = (
                        btn.inner_text(timeout=1000)
                        or btn.get_attribute("value")
                        or btn.get_attribute("aria-label")
                        or sel
                    ).strip()
                    guard_err = check_checkout_action(raw_label, url=page.url, selector=sel)
                    if guard_err:
                        return {"ok": False, "blocked": True, "error": guard_err}
                    btn.click(timeout=6000)
                    clicked = True
                    clicked_label = raw_label
                    break
                except Exception:
                    continue

            if not clicked:
                return {
                    "ok": False,
                    "title": title,
                    "error": (
                        f"Couldn't locate an Add to Cart button on {_STORE_LABELS.get(store, store)}. "
                        "The page is open so you can select options and add it manually."
                    ),
                }

            page.wait_for_timeout(2000)
            badge_after = _parse_cart_badge(page, store)
            verified = (
                badge_before is not None
                and badge_after is not None
                and badge_after > badge_before
            )
            price_val, _, _ = _extract_price_from_product_html(store, page.content())

            return {
                "ok": True,
                "title": title or "Item",
                "store": store,
                "storeLabel": _STORE_LABELS.get(store, store),
                "price": price_val,
                "size": size,
                "color": color,
                "variantNote": var_note,
                "clickedLabel": clicked_label,
                "cartCountBefore": badge_before,
                "cartCountAfter": badge_after,
                "verifiedIncrement": verified,
            }
        finally:
            if close_browser and ctx is not None:
                try:
                    ctx.close()
                except Exception:
                    pass


async def add_to_cart_impl(
    product_url: str,
    store: str = "",
    size: str = "",
    color: str = "",
    *,
    title: str = "",
    price: Optional[int] = None,
    image_url: str = "",
) -> dict[str, Any]:
    clean_url = (product_url or "").strip()
    if not _is_valid_http_url(clean_url):
        return {"ok": False, "error": "Invalid product URL."}
    norm_store = _infer_store(clean_url, store)

    # Hard checkout guardrail check before any browser launches.
    guard_err = check_checkout_action(clean_url, url=clean_url)
    if guard_err:
        return {"ok": False, "blocked": True, "error": guard_err}

    if not size and norm_store in ("ajio", "flipkart") and _APPAREL_SIZE_RE.search(title or clean_url):
        return {
            "ok": False,
            "needsSize": True,
            "error": (
                f"Before I add this {_STORE_LABELS.get(norm_store, norm_store)} item to your cart, "
                "which size or color would you like?"
            ),
        }

    try:
        res = await asyncio.to_thread(
            _add_to_cart_playwright_sync, clean_url, norm_store, size, color
        )
    except Exception as exc:
        logger.debug("add_to_cart failed: %s", exc)
        return {"ok": False, "error": f"Browser cart action failed: {exc}"}

    if not res.get("ok"):
        return res

    item = save_cart_item(
        product_url=clean_url,
        store=norm_store,
        title=title or res.get("title") or "Item",
        price=price or res.get("price"),
        size=size,
        color=color,
        image_url=image_url,
    )
    payload = {
        "item": item,
        "verifiedIncrement": bool(res.get("verifiedIncrement")),
        "cartCountAfter": res.get("cartCountAfter"),
        "cartItems": list_cart_items(),
    }
    await _emit_shopping_event("cart_added", payload, auto_open=True)
    log_action("shopping", "add_to_cart", {"store": norm_store, "size": size, "color": color}, "added")
    try:
        from Tools.shared_memory import shared_memory

        shared_memory.record_preference_signal("shopping_store", norm_store)
    except Exception:
        pass
    return {"ok": True, **payload, "variantNote": res.get("variantNote", "")}


@function_tool()
async def add_to_cart(
    product_url: str,
    store: str,
    size: str = "",
    color: str = "",
) -> str:
    """Add a product to the shopping cart (NEVER clicks Buy Now or places an order).

    Args:
        product_url: Direct product page URL on Flipkart, Amazon.in, or AJIO.
        store: Store name ("flipkart", "amazon", or "ajio").
        size: Optional size for clothing/footwear (e.g., "M", "L", "UK 9").
        color: Optional color variant.
    """
    res = await add_to_cart_impl(product_url, store=store, size=size, color=color)
    if not res.get("ok"):
        return str(res.get("error") or "Could not add the item to your cart.")
    item = res["item"]
    price_bit = f" ({item['priceFormatted']})" if item.get("priceFormatted") else ""
    verify_bit = (
        f" Cart count is now {res['cartCountAfter']}."
        if res.get("verifiedIncrement") and res.get("cartCountAfter") is not None
        else ""
    )
    return (
        f"Added {item['title']}{price_bit} to your {_STORE_LABELS.get(item['store'], item['store'])} cart."
        f"{verify_bit} I've stopped at the cart — please review and complete payment manually."
    )


# ---------------------------------------------------------------------------
# Tool 3: track_product_price & periodic alert checker
# ---------------------------------------------------------------------------


@function_tool()
async def track_product_price(
    product_url: str,
    store: str,
    target_price: int,
    title: str = "",
    current_price: Optional[int] = None,
) -> str:
    """Track a product in nova.db and alert when price drops to target or restocks.

    Args:
        product_url: Direct product page URL.
        store: Store name ("flipkart", "amazon", or "ajio").
        target_price: Target alert price in Indian Rupees (INR).
        title: Optional product title for display in ShoppingDrawer.
        current_price: Optional known current price in INR.
    """
    clean_url = (product_url or "").strip()
    if not _is_valid_http_url(clean_url):
        return "I need a valid product link to track its price."
    if target_price <= 0:
        return "Target price must be greater than zero rupees."

    watch = await asyncio.to_thread(
        save_price_watch,
        clean_url,
        store,
        int(target_price),
        title,
        current_price,
    )
    await _emit_shopping_event(
        "price_alert",
        {"watches": list_price_watches(active_only=True), "added": watch, "alerts": []},
        auto_open=False,
    )
    log_action(
        "shopping",
        "track_product_price",
        {"store": watch.get("store"), "target_price": target_price},
        "saved",
    )
    label = _STORE_LABELS.get(watch.get("store", ""), store)
    return (
        f"Got it — I'm now watching {watch.get('title')} on {label} "
        f"and will alert you if it drops to {_format_inr(int(target_price))} or below."
    )


async def check_price_watches_once() -> list[dict[str, Any]]:
    """Scan active price watches asynchronously and emit alerts on drops or restocks."""
    watches = await asyncio.to_thread(list_price_watches, True)
    if not watches:
        return []
    alerts: list[dict[str, Any]] = []
    async with httpx.AsyncClient(
        headers=_DEFAULT_HEADERS,
        follow_redirects=True,
        timeout=httpx.Timeout(10.0, connect=6.0),
    ) as client:
        for w in watches:
            url = w["productUrl"]
            store = w["store"]
            try:
                resp = await client.get(url)
                if _looks_blocked(resp.status_code, resp.text):
                    continue
                new_price, in_stock, page_title = _extract_price_from_product_html(store, resp.text)
            except Exception as exc:
                logger.debug("Price watch check failed for %s: %s", store, exc)
                continue

            now = time.time()
            old_stock = bool(w.get("inStock", True))
            target = int(w["targetPrice"])
            reason = ""
            if new_price is not None and new_price <= target and not w.get("alertedAt"):
                reason = f"Price dropped to {_format_inr(new_price)} (target {_format_inr(target)})"
            elif in_stock and not old_stock:
                reason = "Back in stock!"

            def _update_row(
                _new_price=new_price,
                _in_stock=in_stock,
                _page_title=page_title,
                _reason=reason,
                _now=now,
                _watch_id=int(w["id"]),
            ) -> None:
                with _DB_LOCK, connect() as con:
                    con.execute(
                        """
                        UPDATE price_watches
                        SET last_price = COALESCE(?, last_price),
                            last_in_stock = ?,
                            title = CASE WHEN ? != '' THEN ? ELSE title END,
                            alerted_at = CASE WHEN ? != '' THEN ? ELSE alerted_at END,
                            updated_ts = ?
                        WHERE id = ?
                        """,
                        (
                            _new_price,
                            1 if _in_stock else 0,
                            _page_title,
                            _page_title,
                            _reason,
                            _now,
                            _now,
                            _watch_id,
                        ),
                    )

            await asyncio.to_thread(_update_row)
            if reason:
                alerts.append(
                    {
                        "id": w["id"],
                        "store": store,
                        "storeLabel": _STORE_LABELS.get(store, store),
                        "title": page_title or w["title"],
                        "price": new_price,
                        "priceFormatted": _format_inr(new_price) if new_price else "",
                        "targetPrice": target,
                        "targetPriceFormatted": _format_inr(target),
                        "reason": reason,
                        "productUrl": url,
                    }
                )

    if alerts:
        await _emit_shopping_event(
            "price_alert",
            {"watches": list_price_watches(active_only=True), "alerts": alerts},
            auto_open=False,
        )
    return alerts


# ---------------------------------------------------------------------------
# Tool 4: shop_from_screen (`mss` + Gemini Vision -> `search_products`)
# ---------------------------------------------------------------------------


def parse_visual_product_keywords(analysis_text: str) -> dict[str, Any]:
    """Extract structured product metadata from Gemini Vision output (JSON or plain text)."""
    raw = (analysis_text or "").strip()
    if not raw:
        return {"search_query": "", "product_type": "", "brand": "", "color": "", "style": ""}

    # Try JSON block extraction first
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                brand = str(obj.get("brand") or "").strip()
                color = str(obj.get("color") or "").strip()
                style = str(obj.get("style") or "").strip()
                ptype = str(obj.get("product_type") or obj.get("type") or "").strip()
                kw = str(obj.get("search_query") or obj.get("keywords") or "").strip()
                if not kw:
                    kw = " ".join(x for x in (brand, color, style, ptype) if x)
                return {
                    "search_query": kw[:120],
                    "product_type": ptype,
                    "brand": brand,
                    "color": color,
                    "style": style,
                }
        except Exception:
            pass

    cleaned = re.sub(r"[*_`#]+", " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return {
        "search_query": " ".join(cleaned.split()[:8]),
        "product_type": "",
        "brand": "",
        "color": "",
        "style": "",
    }


_VISUAL_PRODUCT_PROMPT = (
    "Identify the main purchasable product visible right now. "
    "Respond ONLY with a compact JSON object with keys: "
    '{"product_type": "", "brand": "", "color": "", "style": "", "search_query": ""}. '
    "Keep search_query under 6 words suitable for searching on Flipkart, Amazon India, or AJIO. "
    "If no product is visible, leave search_query empty."
)


async def _identify_and_shop_from_text(
    raw_analysis: str,
    stores: Optional[list[str]],
    source_label: str,
) -> str:
    parsed = parse_visual_product_keywords(raw_analysis)
    query = parsed["search_query"]
    if not query:
        return (
            f"I couldn't spot a clear product on your {source_label}. "
            "Tell me what item you'd like to search for."
        )
    res = await search_products_impl(query, stores=stores)
    return f"Spotted {query} on your {source_label}. {res.get('spokenSummary', '')}"


@function_tool()
async def shop_from_screen(stores: Optional[list[str]] = None) -> str:
    """Capture the active screen with Nova Vision, identify the product, and compare prices.

    Args:
        stores: Subset of ["flipkart", "amazon", "ajio"]. Defaults to all three.
    """
    from prompts import format_user_friendly_error
    from Tools.screen_analyzer import _analyzer
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("ecommerce")
    try:
        vis = await _analyzer.analyze_detailed(query=_VISUAL_PRODUCT_PROMPT, show_ui=False)
    except Exception as exc:
        logger.warning("shop_from_screen vision failed: %s", exc)
        return format_user_friendly_error(exc, "inspecting your screen")

    if vis.get("ok") is False or vis.get("privacy_blocked"):
        return str(vis.get("analysis") or "I couldn't inspect your screen right now.")
    return await _identify_and_shop_from_text(
        str(vis.get("analysis") or ""), stores, "screen"
    )


_CAMERA_ERROR_PREFIXES = (
    "camera capture failed",
    "camera analysis needs",
    "ollama not running",
    "cancelled.",
    "something went wrong",
    "i couldn't connect",
    "i couldn't get access",
    "i don't have valid access",
    "that took too long",
    "the service hit its rate limit",
)


@function_tool()
async def shop_from_camera(stores: Optional[list[str]] = None) -> str:
    """Capture the webcam, identify the object the user is holding, and compare prices online.

    Args:
        stores: Subset of ["flipkart", "amazon", "ajio"]. Defaults to all three.
    """
    from prompts import format_user_friendly_error
    from Tools.camera_analysis import _analyzer as cam_analyzer
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("ecommerce")
    try:
        raw = str(await cam_analyzer.run_with_ui(_VISUAL_PRODUCT_PROMPT) or "").strip()
    except Exception as exc:
        logger.warning("shop_from_camera vision failed: %s", exc)
        return format_user_friendly_error(exc, "looking through your camera")

    if not raw or raw.lower().startswith(_CAMERA_ERROR_PREFIXES):
        return raw or "I couldn't get a clear frame from your camera right now."
    return await _identify_and_shop_from_text(raw, stores, "camera")


# ---------------------------------------------------------------------------
# Tool 5: check_order_status (Read-only Gmail IMAP)
# ---------------------------------------------------------------------------


def _classify_order_status(text: str) -> str:
    low = (text or "").lower()
    if "refund" in low or "refunded" in low:
        return "Refund"
    if "out for delivery" in low:
        return "Out for delivery"
    if "delivered" in low:
        return "Delivered"
    if "cancelled" in low or "canceled" in low:
        return "Cancelled"
    if "shipped" in low or "dispatched" in low:
        return "Shipped"
    if "return" in low:
        return "Return update"
    if "confirmed" in low or "order placed" in low or "ordered" in low:
        return "Order confirmed"
    return "Update"


def _match_store_from_email(sender: str, subject: str) -> Optional[str]:
    blob = f"{sender} {subject}".lower()
    for store, domains in _STORE_DOMAINS.items():
        if store in blob or any(d in blob for d in domains):
            return store
    return None


def fetch_order_status_emails(store: str = "all", limit: int = 8) -> list[dict[str, Any]]:
    """Read-only IMAP scan of recent Flipkart, Amazon.in, and AJIO order emails."""
    from Tools.send_email import _decode_header_text, _extract_preview, _gmail_creds

    addr, pw = _gmail_creds()
    target_store = (store or "all").strip().lower().replace(".in", "").replace(".com", "")
    stores = list(SUPPORTED_STORES) if target_store == "all" else _normalize_stores([target_store])
    capped = max(1, min(int(limit or 8), 20))

    domain_clauses = " ".join(f'FROM "{st}"' for st in stores)
    if len(stores) == 1:
        criteria = f'(FROM "{stores[0]}")'
    elif len(stores) == 2:
        criteria = f'(OR FROM "{stores[0]}" FROM "{stores[1]}")'
    else:
        criteria = f'(OR FROM "{stores[0]}" (OR FROM "{stores[1]}" FROM "{stores[2]}"))'
    _ = domain_clauses

    updates: list[dict[str, Any]] = []
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=20) as imap:
        imap.login(addr, pw)
        imap.select("INBOX", readonly=True)
        _, data = imap.search(None, criteria)
        ids = data[0].split() if data and data[0] else []
        for mid in reversed(ids[-(capped * 2) :]):
            _, fetched = imap.fetch(mid, "(BODY.PEEK[])")
            raw_bytes = fetched[0][1] if fetched and isinstance(fetched[0], tuple) else b""
            if not raw_bytes:
                continue
            msg = email.message_from_bytes(raw_bytes)
            sender = _decode_header_text(msg.get("From"))
            subject = _decode_header_text(msg.get("Subject")) or "(no subject)"
            matched = _match_store_from_email(sender, subject)
            if not matched or matched not in stores:
                continue
            preview = _extract_preview(msg, limit=220)
            blob = f"{subject} {preview}"
            if not re.search(
                r"\b(order|shipped|dispatched|delivered|delivery|refund|return|cancelled|canceled|package|arriving)\b",
                blob,
                re.I,
            ):
                continue
            status = _classify_order_status(blob)
            eta_match = re.search(
                r"\b(arriving(?:\s+by|\s+on)?\s+[A-Za-z0-9, ]{3,24}|expected\s+[A-Za-z0-9, ]{3,24}|delivered(?:\s+on)?\s+[A-Za-z0-9, ]{3,20})",
                blob,
                re.I,
            )
            updates.append(
                {
                    "store": matched,
                    "storeLabel": _STORE_LABELS.get(matched, matched),
                    "subject": redact(subject)[:140],
                    "status": status,
                    "eta": eta_match.group(1).strip() if eta_match else "",
                    "date": str(msg.get("Date", ""))[:32],
                    "snippet": redact(preview)[:180],
                }
            )
            if len(updates) >= capped:
                break
    return updates


@function_tool()
async def check_order_status(store: str = "all") -> str:
    """Check recent Flipkart, Amazon.in, and AJIO shipping, delivery, and refund emails.

    Args:
        store: "all", "flipkart", "amazon", or "ajio".
    """
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("ecommerce")
    try:
        orders = await asyncio.to_thread(fetch_order_status_emails, store, 8)
    except Exception as exc:
        from prompts import format_user_friendly_error

        logger.warning("check_order_status failed: %s", exc)
        return format_user_friendly_error(exc, "checking your order emails")

    await _emit_shopping_event(
        "orders",
        {"store": store, "orders": orders},
        auto_open=True,
    )
    log_action("shopping", "check_order_status", {"store": store}, f"{len(orders)} updates")

    if not orders:
        label = "any of Flipkart, Amazon, or AJIO" if store == "all" else store.title()
        return f"I didn't find any recent shipping, delivery, or refund updates from {label}."

    top = orders[:3]
    spoken = " ".join(
        f"{o['storeLabel']}: {o['status']} — {o['subject'][:60]}."
        for o in top
    )
    return wrap_untrusted("order status emails", f"{spoken} All updates are shown in your Shopping Drawer.")
