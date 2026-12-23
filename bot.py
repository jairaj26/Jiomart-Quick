#!/usr/bin/env python3
"""
=============================================================================
Dynamic Multi-User JioMart Telegram Bot & Hourly Radar Deal Engine
=============================================================================
A standalone, interactive Telegram Bot that:
1. Greets users on /start and dynamically saves their 6-digit delivery PIN.
2. Supports interactive Category Buttons (Atta/Rice/Oil, Snacks, Kitchen, Electronics).
3. Supports /more pagination, /search <keyword>, and category commands.
4. Automatically runs hourly (2 minutes past every hour IST).
5. Uses smart deal diffing and a Two-Tier Alert Cycle (Daily 12:02 AM Master Digest
   and Hourly Radar Price Drops).
=============================================================================
"""

import os
import re
import sys
import json
import time
import datetime
import threading
import urllib.request
import urllib.parse
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any, Optional, Tuple

# Ensure UTF-8 and line-buffered stdout so Render live logs flush immediately
try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    else:
        sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

# Import core fetcher and database modules
from jiomart_fetcher import JioMartProductFetcher, resolve_jiomart_location, Colors
from database import (
    init_db,
    get_user,
    save_or_update_user,
    update_user_pincode,
    set_user_min_discount,
    set_user_nav_state,
    get_user_nav_state,
    toggle_user_active,
    get_all_active_users,
    get_unique_active_pincodes,
    get_users_by_pincode,
    add_blocked_keyword,
    remove_blocked_keyword,
    get_blocked_keywords,
    mark_products_alerted_with_price,
    prune_scheduler_history,
    seed_user_from_env,
    is_slot_executed,
    record_slot_execution,
    DEFAULT_BLOCKED_KEYWORDS
)
from deal_differ import (
    analyze_and_update_deals,
    get_current_ist_date,
    group_products_by_category,
    filter_by_category_code,
    CATEGORY_MAP,
    DiffType
)

# Load .env if present
def load_env(filepath: str = ".env") -> None:
    if not os.path.isabs(filepath) and not os.path.exists(filepath):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        alt_path = os.path.join(script_dir, filepath)
        if os.path.exists(alt_path):
            filepath = alt_path
        else:
            return
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                delimiter = "=" if "=" in line else (":" if ":" in line else None)
                if not delimiter:
                    continue
                k, v = line.split(delimiter, 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k and k not in os.environ:
                    os.environ[k] = v
    except Exception:
        pass

load_env()

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()

# Global runtime diagnostics for /status and Render live logs
BOT_START_TIME = datetime.datetime.now(datetime.timezone.utc)
LAST_CRON_PING_TIME: Optional[str] = None
TOTAL_CRON_PINGS: int = 0
LAST_BROADCAST_TIME: Optional[str] = None
LAST_BROADCAST_INFO: str = "Pending first interval run"


# Bounded worker pool so slow JioMart API scans never block Telegram polling
FETCH_EXECUTOR = ThreadPoolExecutor(max_workers=3, thread_name_prefix="jm-fetch")


def submit_async(fn: Any, *args: Any, **kwargs: Any) -> None:
    """Runs a handler in the background executor with safe error logging."""
    def _runner() -> None:
        try:
            fn(*args, **kwargs)
        except Exception as e:
            print(f"Async handler error ({getattr(fn, '__name__', 'task')}): {e}")

    FETCH_EXECUTOR.submit(_runner)


# --- Telegram API Client ---

def escape_html(text: str, quote: bool = False) -> str:
    if not text:
        return ""
    escaped = str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if quote:
        escaped = escaped.replace('"', "&quot;").replace("'", "&#x27;")
    return escaped


def call_telegram_api(
    method: str,
    params: Optional[Dict[str, Any]] = None,
    http_timeout: int = 25
) -> Optional[Dict[str, Any]]:
    """Calls Telegram Bot API methods with parsed error bodies and 429 Retry-After backoff."""
    if not BOT_TOKEN:
        return None
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    data = json.dumps(params or {}).encode("utf-8")

    for attempt in range(2):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "User-Agent": "JioMartBot/2.0"}
        )
        try:
            with urllib.request.urlopen(req, timeout=http_timeout) as response:
                res_body = response.read().decode("utf-8")
                return json.loads(res_body)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            parsed_err: Optional[Dict[str, Any]] = None
            try:
                parsed_err = json.loads(err_body)
            except Exception:
                parsed_err = None

            if e.code == 429 and attempt == 0:
                retry_after = 5
                if isinstance(parsed_err, dict):
                    ra = parsed_err.get("parameters", {}).get("retry_after")
                    if isinstance(ra, (int, float)):
                        retry_after = min(max(int(ra), 1), 30)
                print(f"Telegram API 429 ({method}): retrying after {retry_after}s")
                time.sleep(retry_after)
                continue

            print(f"Telegram API Error ({method}): HTTP {e.code} - {err_body}")
            if isinstance(parsed_err, dict):
                return parsed_err
            return {"ok": False, "error_code": e.code, "description": err_body}
        except Exception as e:
            print(f"Telegram API Exception ({method}): {e}")
            return None
    return None


def answer_callback_query(callback_query_id: str, text: Optional[str] = None) -> None:
    """Answers a Telegram inline button click to stop the loading spinner."""
    params = {"callback_query_id": callback_query_id}
    if text:
        params["text"] = text
    call_telegram_api("answerCallbackQuery", params)


def _chunk_message_text(text: str, max_len: int = 3800) -> List[str]:
    """Splits a message cleanly on paragraph boundaries, falling back to lines if a block exceeds max_len."""
    if len(text) <= max_len:
        return [text]

    chunks: List[str] = []
    curr = ""
    for block in text.split("\n\n"):
        if len(block) > max_len:
            if curr:
                chunks.append(curr.rstrip())
                curr = ""
            for line in block.split("\n"):
                candidate_line = f"{curr}\n{line}" if curr else line
                if len(candidate_line) > max_len:
                    if curr:
                        chunks.append(curr.rstrip())
                        curr = line
                    else:
                        chunks.append(line[:max_len].rstrip())
                        curr = ""
                else:
                    curr = candidate_line
            continue

        candidate = f"{curr}\n\n{block}" if curr else block
        if len(candidate) > max_len:
            if curr:
                chunks.append(curr.rstrip())
            curr = block
        else:
            curr = candidate
    if curr:
        chunks.append(curr.rstrip())
    return chunks


def send_message_with_status(
    chat_id: int,
    text: str,
    parse_mode: str = "HTML",
    disable_web_page_preview: bool = True,
    reply_markup: Optional[Dict[str, Any]] = None
) -> Tuple[bool, Optional[int]]:
    """Sends a Telegram message and returns (success, last_error_code)."""
    chunks = _chunk_message_text(text, max_len=3800)
    success = True
    last_error_code: Optional[int] = None

    for idx, chunk in enumerate(chunks):
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview
        }
        # Attach reply markup to the last chunk
        if idx == len(chunks) - 1 and reply_markup:
            payload["reply_markup"] = reply_markup

        res = call_telegram_api("sendMessage", payload)
        if not (res and res.get("ok")):
            success = False
            if isinstance(res, dict) and isinstance(res.get("error_code"), int):
                last_error_code = res["error_code"]
    return success, last_error_code


def send_message(
    chat_id: int,
    text: str,
    parse_mode: str = "HTML",
    disable_web_page_preview: bool = True,
    reply_markup: Optional[Dict[str, Any]] = None
) -> bool:
    """Sends a Telegram message to a specific chat/user with clean paragraph chunking and buttons."""
    ok, _ = send_message_with_status(
        chat_id=chat_id,
        text=text,
        parse_mode=parse_mode,
        disable_web_page_preview=disable_web_page_preview,
        reply_markup=reply_markup
    )
    return ok


# --- Interactive Keyboards ---

def get_more_inline_keyboard() -> Dict[str, Any]:
    """Generates dynamic action buttons below deals: only /more pagination."""
    return {
        "inline_keyboard": [
            [{"text": "⏩ Next 10 Pages (/more)", "callback_data": "action_more"}]
        ]
    }


def get_categories_inline_keyboard() -> Dict[str, Any]:
    """Generates clean category selection buttons (for /categories only)."""
    return {
        "inline_keyboard": [
            [
                {"text": "🌾 Atta, Rice & Oil", "callback_data": "cat_atta"},
                {"text": "🥨 Dry Fruits & Snacks", "callback_data": "cat_snacks"}
            ],
            [
                {"text": "🧼 Kitchen & Cookware", "callback_data": "cat_kitchen"},
                {"text": "🧴 Bath & Beauty", "callback_data": "cat_personal"}
            ],
            [
                {"text": "🎧 Electronics & Gadgets", "callback_data": "cat_electronics"},
                {"text": "🎁 Festive & General", "callback_data": "cat_general"}
            ],
            [
                {"text": "🔥 All Top Deals", "callback_data": "cat_all"}
            ]
        ]
    }


# --- Keyword Filtering & Clean Deal Formatting Helpers ---

def filter_blocked_products(products: List[Dict[str, Any]], blocked_keywords: List[str]) -> List[Dict[str, Any]]:
    """Filters out any product matching any blocked keyword on word boundaries in name or brand."""
    if not blocked_keywords:
        return products
    patterns = [
        re.compile(rf"\b{re.escape(kw.strip())}\b", re.IGNORECASE)
        for kw in blocked_keywords if kw and kw.strip()
    ]
    if not patterns:
        return products
    clean = []
    for p in products:
        text = f"{p.get('name') or ''} {p.get('brand') or ''}"
        if any(rx.search(text) for rx in patterns):
            continue
        clean.append(p)
    return clean


def format_deals_list(
    products: List[Dict[str, Any]],
    location_title: str,
    pincode: str,
    header_title: str = "JioMart Top Deals",
    header_subtitle: str = "",
    include_diff_tag: bool = False
) -> str:
    """Formats products into a clean, minimal linear list without clutter."""
    if not products:
        return f"🔥 <b>JioMart Deals</b>\n\nNo matching deals found for <b>{escape_html(location_title)}</b> (PIN: <code>{pincode}</code>)."

    utc_now = datetime.datetime.now(datetime.timezone.utc)
    ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)
    time_str = ist_now.strftime("%d %b, %I:%M %p IST")

    sub_line = f"\n<i>{escape_html(header_subtitle)}</i>" if header_subtitle else ""

    msg = (
        f"🔥 <b>{escape_html(header_title)}</b>\n"
        f"Location: {escape_html(location_title)} (PIN: <code>{pincode}</code>)\n"
        f"Updated: {time_str}{sub_line}\n"
        f"{'═' * 18}\n\n"
    )

    for item_idx, p in enumerate(products, 1):
        raw_name = (p.get("name") or "Product").strip()
        raw_brand = (p.get("brand") or "").strip()
        if raw_brand and raw_brand.lower() != "jiomart" and not raw_name.lower().startswith(raw_brand.lower()):
            title_text = f"<b>{escape_html(raw_brand)}</b> - {escape_html(raw_name)}"
        else:
            title_text = f"<b>{escape_html(raw_name)}</b>"

        price = p.get("effective_price", 0.0)
        mrp = p.get("mrp", 0.0)
        disc = p.get("discount_pct", 0.0)
        url = p.get("url", "")
        diff_tag = p.get("diff_tag")

        tag_str = f" <i>[{escape_html(diff_tag)}]</i>" if (include_diff_tag and diff_tag) else ""
        title_line = f"<b>{item_idx}.</b> {title_text}{tag_str}"
        link_str = f" | <a href=\"{escape_html(url, quote=True)}\">Click here</a>" if url else ""
        price_line = f"   💰 <b>₹{price:,.2f}</b> <s>₹{mrp:,.2f}</s> (<b>{disc:.0f}% OFF</b>){link_str}"

        msg += f"{title_line}\n{price_line}\n\n"

    return msg.strip()


# --- Bot Command Handlers ---

def handle_start(user_id: int, username: str, first_name: str) -> None:
    user = get_user(user_id)
    if user and user.get("pincode"):
        pincode = user["pincode"]
        city = user.get("city", "Your Area")
        text = (
            f"👋 <b>Welcome back, {escape_html(first_name)}!</b>\n\n"
            f"📍 <b>Current Location:</b> {escape_html(city)} (PIN: <code>{pincode}</code>)\n"
            f"🎯 <b>Min Discount:</b> {user.get('min_discount', 60.0):.0f}%\n"
            f"🔔 <b>Alerts:</b> {'Active (Hourly Radar)' if user.get('is_active', 1) else 'Paused'}\n\n"
            f"<b>Quick Actions:</b>\n"
            f"• <code>/deals</code> — Fetch latest top deals (with category buttons)\n"
            f"• <code>/more</code> — Browse next 10 pages\n"
            f"• <code>/search &lt;keyword&gt;</code> — Search (e.g. <code>/search atta</code>)\n"
            f"• <code>/pincode &lt;PIN&gt;</code> — Change your delivery location\n"
            f"• <code>/mindiscount &lt;%&gt;</code> — Change discount filter\n"
            f"• <code>/pause</code> / <code>/resume</code> — Toggle automated alerts"
        )
        send_message(user_id, text, reply_markup=get_categories_inline_keyboard())
    else:
        save_or_update_user(user_id=user_id, username=username, first_name=first_name)
        text = (
            f"👋 <b>Hello {escape_html(first_name)}! Welcome to JioMart Deals Hunter.</b>\n\n"
            f"I help you find high-discount grocery & electronics deals directly from JioMart without ads or slow pages.\n\n"
            f"📍 <b>To get started, please reply with your 6-digit delivery PIN code:</b>\n"
            f"<i>Example: Send <code>560045</code> or type <code>/pincode 560045</code></i>"
        )
        send_message(user_id, text)


def handle_set_pincode(user_id: int, pincode_str: str) -> None:
    pincode_str = pincode_str.strip()
    if not (len(pincode_str) == 6 and pincode_str.isdigit()):
        send_message(user_id, "⚠️ Please provide a valid <b>6-digit Indian PIN code</b> (e.g. <code>/pincode 560045</code>).")
        return

    send_message(user_id, f"🔍 Validating PIN <code>{pincode_str}</code> with JioMart logistics...")

    resolved = resolve_jiomart_location(pincode_str)
    if not resolved:
        send_message(user_id, f"❌ PIN code <code>{pincode_str}</code> was not found in JioMart's logistics network. Please check the digits and try again.")
        return

    city = resolved.get("city", "Bengaluru")
    state = resolved.get("state", "Karnataka")

    save_or_update_user(
        user_id=user_id,
        pincode=pincode_str,
        city=city,
        state=state
    )

    msg = (
        f"✅ <b>Location Saved Successfully!</b>\n\n"
        f"📍 <b>City:</b> {escape_html(city)}, {escape_html(state)}\n"
        f"📮 <b>PIN Code:</b> <code>{pincode_str}</code>\n"
        f"⏰ <b>Scheduled Alerts:</b> Active at 12:02 AM (Daily Master Digest) & Hourly Radar (:02 past every hour IST).\n\n"
        f"⚡ <i>Fetching top deals for your location right now...</i>"
    )
    send_message(user_id, msg)

    # Deliver immediate deals
    handle_fetch_deals(user_id, target_pincode=pincode_str, category_code="cat_all", page_start=1)


# In-memory fetcher cache with TTL and thread-safe lock
FETCHER_CACHE: Dict[str, Tuple[float, float, JioMartProductFetcher]] = {}
FETCHER_CACHE_LOCK = threading.Lock()
FETCHER_CACHE_TTL = 6 * 3600       # 6 hours for healthy resolved fetchers
FETCHER_SHORT_TTL = 5 * 60         # 5 minutes if delivery-promise returned no QC stores
FETCHER_CACHE_MAX_SIZE = 50

def get_cached_fetcher(pincode: str) -> JioMartProductFetcher:
    """Returns a cached JioMartProductFetcher without silently falling back on failed PIN resolution."""
    now = time.time()
    with FETCHER_CACHE_LOCK:
        # Purge expired entries to keep memory bounded
        expired_keys = [k for k, (ts, ttl, _) in FETCHER_CACHE.items() if now - ts >= ttl]
        for k in expired_keys:
            FETCHER_CACHE.pop(k, None)

        if pincode in FETCHER_CACHE:
            _, _, fetcher = FETCHER_CACHE[pincode]
            return fetcher

    # Resolve outside the lock so other PINs aren't blocked by network I/O
    fetcher = JioMartProductFetcher(pincode=pincode, strict_pincode=True)
    if not fetcher.location_resolved:
        detail = f" ({fetcher.location_error})" if fetcher.location_error else ""
        raise RuntimeError(f"Could not resolve PIN {pincode} with JioMart logistics{detail}.")

    ttl = FETCHER_CACHE_TTL if fetcher.delivery_resolved else FETCHER_SHORT_TTL
    with FETCHER_CACHE_LOCK:
        if len(FETCHER_CACHE) >= FETCHER_CACHE_MAX_SIZE:
            oldest_key = min(FETCHER_CACHE.items(), key=lambda item: item[1][0])[0]
            FETCHER_CACHE.pop(oldest_key, None)
        FETCHER_CACHE[pincode] = (time.time(), ttl, fetcher)
    return fetcher


def send_chat_action(chat_id: int, action: str = "typing") -> None:
    """Sends chat action indicator (typing...) to Telegram client."""
    call_telegram_api("sendChatAction", {"chat_id": chat_id, "action": action})


CATEGORY_L1_SLUGS = {
    "cat_atta": "cooking-essentials",
    "cat_snacks": "biscuits-drinks-packaged-foods||fresh-l1",
    "cat_kitchen": "home||kitchenware-l1||tableware-l1||disposables",
    "cat_personal": "personal-care||beauty||mom-baby-care",
    "cat_general": "school-office-stationery||home",
    "cat_electronics": ""
}


def handle_fetch_deals(
    user_id: int,
    target_pincode: Optional[str] = None,
    category_code: str = "cat_all",
    page_start: int = 1,
    query: Optional[str] = None
) -> None:
    """Fetches deals with high speed, instant visual feedback, and category depth."""
    user = get_user(user_id)
    pincode = target_pincode or (user.get("pincode") if user else None)

    if not pincode:
        send_message(user_id, "📍 Please set your PIN code first by sending a 6-digit number (e.g. <code>560045</code>) or <code>/pincode 560045</code>.")
        return

    # Visual loading indication
    send_chat_action(user_id, "typing")

    user_min_discount = user.get("min_discount", 60.0) if user else 60.0
    display_limit = user.get("deal_limit", 20) if user else 20

    # Update navigation state in DB
    set_user_nav_state(user_id, page=page_start, category=category_code, query=query or "")

    # Determine department, category slug, and search query
    department = "electronics" if category_code == "cat_electronics" else "groceries"
    api_query = query.strip() if query else None
    category_slug = CATEGORY_L1_SLUGS.get(category_code) if (not api_query and category_code != "cat_all") else None

    # For search queries or staple categories, adjust discount floor appropriately
    effective_min_discount = user_min_discount
    if api_query:
        effective_min_discount = min(user_min_discount, 10.0)
    elif category_code in ["cat_atta", "cat_snacks"]:
        effective_min_discount = min(user_min_discount, 20.0)

    try:
        fetcher = get_cached_fetcher(pincode)
    except RuntimeError as e:
        send_message(
            user_id,
            f"⚠️ Could not reach JioMart logistics for PIN <code>{escape_html(pincode)}</code> right now.\n"
            f"<code>{escape_html(str(e)[:260])}</code>"
        )
        return

    result = fetcher.fetch_products(
        department=department,
        sort_on="discount_dsc",
        limit=500,
        page_start=page_start,
        max_pages=10,
        category=category_slug,
        query=api_query,
        min_discount=effective_min_discount,
        in_stock_only=True
    )

    all_products = list(result.get("products", []))
    error_pages = result.get("error_pages", 0)

    # Dry Fruits live under cooking-essentials/dry-fruits-nuts, so include them for cat_snacks
    if category_code == "cat_snacks" and not api_query:
        df_result = fetcher.fetch_products(
            department="groceries",
            sort_on="discount_dsc",
            limit=200,
            page_start=page_start,
            max_pages=5,
            l2_category="dry-fruits-nuts",
            min_discount=effective_min_discount,
            in_stock_only=True
        )
        error_pages += df_result.get("error_pages", 0)
        seen_uids = {str(p.get("uid") or p.get("url") or p.get("name")) for p in all_products}
        for dp in df_result.get("products", []):
            d_uid = str(dp.get("uid") or dp.get("url") or dp.get("name"))
            if d_uid not in seen_uids:
                seen_uids.add(d_uid)
                all_products.append(dp)
        all_products.sort(key=lambda x: float(x.get("discount_pct", 0.0)), reverse=True)

    city = fetcher.location_info.get("city", "Bengaluru")

    # Analyze & update database history with hybrid 7-day cooldown (commit_alerts=False for on-demand user browsing)
    main_deals, stale = analyze_and_update_deals(
        all_products, pincode, commit_alerts=False, user_min_discount=effective_min_discount
    )

    # Filter to requested category or use all smart-capped main deals
    if category_code and category_code != "cat_all" and not api_query:
        products = filter_by_category_code(main_deals, category_code)
    else:
        products = main_deals

    # Apply user's blocked keywords filter
    blocked_kws = get_blocked_keywords(user_id)
    products = filter_blocked_products(products, blocked_kws)

    cat_title = CATEGORY_MAP.get(category_code, "Top Deals")

    if query:
        header_title = f"Search: '{query}'"
        header_sub = f"Location: {city}"
    else:
        header_title = f"{cat_title}"
        disc_label = f" (≥{effective_min_discount:.0f}% OFF)" if effective_min_discount else ""
        header_sub = f"Location: {city}{disc_label}"

    if not products and error_pages > 0 and not all_products:
        msg = (
            f"⚠️ <b>JioMart API Temporarily Unavailable</b>\n\n"
            f"Could not fetch deals for PIN <code>{escape_html(pincode)}</code> right now. Please try again in a moment."
        )
    elif not products:
        msg = (
            f"🛒 <b>No Matching Deals Found</b>\n\n"
            f"No deals in <b>{escape_html(cat_title)}</b> currently match your criteria.\n"
            f"💡 Tap <b>⏩ Next 10 Pages (/more)</b> below to scan deeper, or try /categories:"
        )
    else:
        msg = format_deals_list(
            products=products[:display_limit],
            location_title=city,
            pincode=pincode,
            header_title=header_title,
            header_subtitle=header_sub
        )

    send_message(
        user_id,
        msg,
        reply_markup=get_more_inline_keyboard()
    )


def handle_more_deals(user_id: int) -> None:
    """Fetches the next batch of deals (Pages 11-20, 21-30, etc.)."""
    curr_page, curr_cat, curr_query = get_user_nav_state(user_id)
    next_page = curr_page + 10
    handle_fetch_deals(
        user_id,
        category_code=curr_cat or "cat_all",
        page_start=next_page,
        query=curr_query if curr_query else None
    )


def handle_set_mindiscount(user_id: int, disc_str: str) -> None:
    try:
        disc_val = float(disc_str.replace("%", "").strip())
        if not (1 <= disc_val <= 95):
            send_message(user_id, "⚠️ Please enter a discount percentage between <b>1</b> and <b>95</b> (e.g. <code>/mindiscount 70</code>).")
            return
        set_user_min_discount(user_id, disc_val)
        send_message(user_id, f"✅ Minimum discount filter updated to <b>{disc_val:.0f}%</b>. You will only receive deals with ≥{disc_val:.0f}% discount.")
    except ValueError:
        send_message(user_id, "⚠️ Invalid format. Example usage: <code>/mindiscount 65</code>")


def handle_settings(user_id: int) -> None:
    user = get_user(user_id)
    if not user:
        send_message(user_id, "📍 No profile found. Send your 6-digit PIN code to register!")
        return

    pincode = user.get("pincode") or "Not set"
    city = user.get("city") or "Not set"
    min_disc = user.get("min_discount", 60.0)
    is_active = bool(user.get("is_active", 1))

    text = (
        f"⚙️ <b>Your Deal Preferences</b>\n\n"
        f"📮 <b>PIN Code:</b> <code>{pincode}</code>\n"
        f"📍 <b>City:</b> {escape_html(city)}\n"
        f"🎯 <b>Min Discount:</b> {min_disc:.0f}%\n"
        f"🔔 <b>Scheduled Broadcasts:</b> {'✅ Active (Hourly :02 IST)' if is_active else '⏸️ Paused'}\n\n"
        f"<b>Commands to modify:</b>\n"
        f"• <code>/pincode &lt;pin&gt;</code> — Change location\n"
        f"• <code>/mindiscount &lt;pct&gt;</code> — Change discount threshold\n"
        f"• <code>/pause</code> / <code>/resume</code> — Toggle automated alerts"
    )
    send_message(user_id, text, reply_markup=get_categories_inline_keyboard())


def handle_toggle_pause(user_id: int, pause: bool) -> None:
    toggle_user_active(user_id, not pause)
    if pause:
        send_message(user_id, "⏸️ <b>Scheduled alerts paused.</b> You will not receive automated hourly broadcasts. Type <code>/resume</code> to re-enable anytime.")
    else:
        send_message(user_id, "🔔 <b>Scheduled alerts resumed!</b> You will receive hourly updates at 2 minutes past every hour (silent if no deals changed).")


def handle_status(user_id: int) -> None:
    """Displays real-time cloud health, cron pings, next interval, and last run result."""
    user = get_user(user_id)
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)

    # Calculate uptime
    uptime_delta = utc_now - BOT_START_TIME
    hours, rem = divmod(int(uptime_delta.total_seconds()), 3600)
    minutes, seconds = divmod(rem, 60)
    uptime_str = f"{hours}h {minutes}m {seconds}s"

    pincode = user.get("pincode") if user else "Not set"
    city = user.get("city") if user else "Not set"
    is_active = bool(user.get("is_active", 1)) if user else False

    # Next upcoming interval
    curr_hour = ist_now.hour
    curr_min = ist_now.minute
    next_slot = "12:02 AM (Tomorrow)"
    for slot_name, h, m, _ in SCHEDULED_SLOTS:
        if (h > curr_hour) or (h == curr_hour and m > curr_min):
            ampm = "AM" if h < 12 else "PM"
            disp_h = h if (1 <= h <= 12) else (h - 12 if h > 12 else 12)
            next_slot = f"{disp_h:02d}:{m:02d} {ampm} IST"
            break

    ping_str = LAST_CRON_PING_TIME or "Waiting for ping from cron-job.org"
    bcast_str = LAST_BROADCAST_TIME or "Pending next scheduled trigger"

    msg = (
        f"📊 <b>JioMart Deals Hunter — Status Dashboard</b>\n\n"
        f"🤖 <b>Bot Engine:</b> 🟢 <b>Online & Healthy</b>\n"
        f"⏱️ <b>Uptime:</b> {uptime_str}\n"
        f"🕒 <b>Current Time:</b> {ist_now.strftime('%d %b, %I:%M %p IST')}\n\n"
        f"🌐 <b>Cloud Server (Render):</b>\n"
        f"• Keep-Alive Pings: <b>{TOTAL_CRON_PINGS} received</b>\n"
        f"• Last Ping: <i>{escape_html(ping_str)}</i>\n\n"
        f"⏰ <b>Scheduled Broadcasts:</b> {'✅ Active (Hourly :02 past hour)' if is_active else '⏸️ Paused'}\n"
        f"• Next Trigger: <b>{next_slot}</b>\n"
        f"• Last Run Time: <i>{escape_html(bcast_str)}</i>\n"
        f"• Last Result: <i>{escape_html(LAST_BROADCAST_INFO)}</i>\n\n"
        f"📍 <b>Your Saved Location:</b> {escape_html(city)} (PIN: <code>{pincode}</code>)\n\n"
        f"⚡ <i>Tip: Send /deals anytime for instant top picks.</i>"
    )
    send_message(user_id, msg, reply_markup=get_categories_inline_keyboard())


def handle_block_keyword(user_id: int, keyword: str) -> None:
    kw = keyword.strip().lower()
    if not kw:
        send_message(user_id, "⚠️ Please specify a keyword to block. Example: <code>/block rakhi</code> or <code>/block pooja</code>")
        return
    add_blocked_keyword(user_id, kw)
    send_message(user_id, f"🚫 <b>Blocked keyword:</b> <code>{escape_html(kw)}</code>\n\nProducts matching this keyword will be filtered out from your deals.\nView your list anytime with <code>/blocked</code>.")


def handle_unblock_keyword(user_id: int, keyword: str) -> None:
    kw = keyword.strip().lower()
    if not kw:
        send_message(user_id, "⚠️ Please specify a keyword to unblock. Example: <code>/unblock rakhi</code>")
        return
    removed = remove_blocked_keyword(user_id, kw)
    if removed:
        send_message(user_id, f"✅ <b>Unblocked:</b> <code>{escape_html(kw)}</code>\n\nProducts with this keyword can now appear in your deals.")
    else:
        send_message(user_id, f"ℹ️ <code>{escape_html(kw)}</code> was not in your blocked keywords list.")


def handle_list_blocked(user_id: int) -> None:
    kws = get_blocked_keywords(user_id)
    if not kws:
        send_message(user_id, "🛡️ <b>You currently have no blocked keywords.</b>\n\nTo block an item keyword, send <code>/block &lt;word&gt;</code> (e.g. <code>/block rakhi</code> or <code>/block pooja</code>).")
        return
    kw_list_str = "\n".join(f"• <code>{escape_html(k)}</code>" for k in kws)
    msg = (
        f"🛡️ <b>Your Blocked Keywords:</b>\n\n"
        f"{kw_list_str}\n\n"
        f"<b>Commands:</b>\n"
        f"• <code>/block &lt;keyword&gt;</code> — Block a keyword (e.g. <code>/block clock</code>)\n"
        f"• <code>/unblock &lt;keyword&gt;</code> — Unblock a keyword"
    )
    send_message(user_id, msg)


def handle_help(user_id: int) -> None:
    text = (
        f"📖 <b>JioMart Deals Hunter — Commands & Shortcuts</b>\n\n"
        f"<b>Deals & Categories:</b>\n"
        f"• <code>/deals</code> — Top deals for your location\n"
        f"• <code>/more</code> — Browse next 10 pages\n"
        f"• <code>/categories</code> — Show category selection buttons\n"
        f"• <code>/atta</code> or <code>/rice</code> or <code>/oil</code> — Atta, Rice, Dal & Oil deals\n"
        f"• <code>/snacks</code> or <code>/dryfruits</code> — Dry Fruits & Snacks deals\n"
        f"• <code>/kitchen</code> or <code>/home</code> — Kitchen & Cookware deals\n"
        f"• <code>/beauty</code> or <code>/personal</code> — Personal Care deals\n"
        f"• <code>/electronics</code> — Gadgets & Electronics\n"
        f"• <code>/search &lt;item&gt;</code> — Search any keyword (e.g. <code>/search ghee</code>)\n\n"
        f"<b>Filters & Blocklist:</b>\n"
        f"• <code>/blocked</code> — View your blocked keywords list\n"
        f"• <code>/block &lt;keyword&gt;</code> — Block an item (e.g. <code>/block rakhi</code>)\n"
        f"• <code>/unblock &lt;keyword&gt;</code> — Unblock a keyword\n"
        f"• <code>/mindiscount &lt;pct&gt;</code> — Filter by minimum discount (e.g. 70)\n\n"
        f"<b>Settings & Diagnostics:</b>\n"
        f"• <code>/status</code> — View bot health, cron pings & next alert time\n"
        f"• <code>/settings</code> — View current profile\n"
        f"• <code>/pincode &lt;pin&gt;</code> — Update delivery location\n"
        f"• <code>/pause</code> / <code>/resume</code> — Toggle scheduled alerts\n\n"
        f"⏰ <b>Broadcast Schedule:</b>\n"
        f"• <b>12:02 AM IST:</b> Daily Master Digest (All Top Deals)\n"
        f"• <b>Hourly Radar (:02 past every hour IST):</b> Fresh Price Drops & Restocks"
    )
    send_message(user_id, text, reply_markup=get_categories_inline_keyboard())


# --- Bot Commands Registration (Native Telegram Menu Button) ---

def register_bot_commands() -> None:
    """Registers bot commands with Telegram API so the native 'Menu' popup button appears."""
    commands = [
        {"command": "deals", "description": "🔥 Top deals across categories"},
        {"command": "more", "description": "⏩ Browse next 10 pages"},
        {"command": "categories", "description": "📂 Interactive category buttons"},
        {"command": "search", "description": "🔍 Search items (e.g. /search atta)"},
        {"command": "blocked", "description": "🛡️ View & manage blocked keywords"},
        {"command": "block", "description": "🚫 Block a keyword (e.g. /block rakhi)"},
        {"command": "unblock", "description": "✅ Unblock a keyword"},
        {"command": "status", "description": "📊 Bot health, pings & next alert time"},
        {"command": "pincode", "description": "📍 Change delivery PIN code"},
        {"command": "mindiscount", "description": "🎯 Set minimum discount filter"},
        {"command": "settings", "description": "⚙️ View location & preferences"},
        {"command": "pause", "description": "⏸️ Pause daily alert broadcasts"},
        {"command": "resume", "description": "🔔 Resume daily alert broadcasts"},
        {"command": "help", "description": "📖 Help and shortcuts"}
    ]
    res = call_telegram_api("setMyCommands", {"commands": commands})
    if res and res.get("ok"):
        print(f"{Colors.GREEN}✓ Registered Telegram native Menu button commands successfully.{Colors.RESET}")


# --- Dispatcher for Incoming Messages & Callback Queries ---

def process_telegram_update(update: Dict[str, Any]) -> None:
    # 1. Handle Inline Button Callback Queries
    callback_query = update.get("callback_query")
    if callback_query:
        cb_id = callback_query.get("id")
        user_id = callback_query.get("from", {}).get("id")
        data = callback_query.get("data", "")

        if not user_id:
            if cb_id:
                answer_callback_query(cb_id)
            return

        # Show instant toast feedback so button stops loading immediately
        if data == "action_more":
            feedback_text = "⏩ Loading next 10 pages..."
        else:
            cat_name = CATEGORY_MAP.get(data, "deals")
            feedback_text = f"🔍 Loading {cat_name}..."

        answer_callback_query(cb_id, text=feedback_text)
        send_chat_action(user_id, "typing")

        if data == "action_more":
            submit_async(handle_more_deals, user_id)
        elif data.startswith("cat_"):
            submit_async(handle_fetch_deals, user_id, category_code=data, page_start=1)
        return

    # 2. Handle Text Messages
    message = update.get("message")
    if not message:
        return

    chat = message.get("chat", {})
    user_id = chat.get("id")
    username = message.get("from", {}).get("username", "")
    first_name = message.get("from", {}).get("first_name", "User")

    if not user_id:
        return

    # 3. Reject Media Uploads (photos, documents, audio, stickers, voice, etc.)
    non_text_types = [
        "photo", "document", "audio", "video", "voice", "sticker",
        "animation", "video_note", "contact", "location"
    ]
    if any(k in message for k in non_text_types):
        send_message(
            user_id,
            "⚠️ <b>Media uploads are not supported.</b>\n\nPlease select an option from the <b>Menu ☰</b> or tap /categories below:",
            reply_markup=get_categories_inline_keyboard()
        )
        return

    text = (message.get("text") or "").strip()
    if not text:
        return

    # Check for direct 6-digit PIN input
    if len(text) == 6 and text.isdigit():
        submit_async(handle_set_pincode, user_id, text)
        return

    # Command parsing (strip @botname suffix for group chats)
    parts = text.split()
    cmd = parts[0].lower().split("@", 1)[0]

    if cmd == "/start":
        handle_start(user_id, username, first_name)
    elif cmd == "/pincode" and len(parts) > 1:
        submit_async(handle_set_pincode, user_id, parts[1])
    elif cmd == "/pincode":
        send_message(user_id, "📍 Please specify your 6-digit PIN code. Example: <code>/pincode 560045</code>")
    elif cmd == "/deals" and len(parts) > 1:
        # Check if second argument is a PIN code or category
        arg = parts[1].strip()
        if len(arg) == 6 and arg.isdigit():
            submit_async(handle_fetch_deals, user_id, target_pincode=arg, category_code="cat_all", page_start=1)
        elif arg.lower() in ["atta", "rice", "oil", "staples"]:
            submit_async(handle_fetch_deals, user_id, category_code="cat_atta", page_start=1)
        elif arg.lower() in ["snacks", "dryfruits", "dairy"]:
            submit_async(handle_fetch_deals, user_id, category_code="cat_snacks", page_start=1)
        elif arg.lower() in ["kitchen", "home", "cleaning"]:
            submit_async(handle_fetch_deals, user_id, category_code="cat_kitchen", page_start=1)
        elif arg.lower() in ["beauty", "personal", "care"]:
            submit_async(handle_fetch_deals, user_id, category_code="cat_personal", page_start=1)
        elif arg.lower() in ["electronics", "gadgets"]:
            submit_async(handle_fetch_deals, user_id, category_code="cat_electronics", page_start=1)
        else:
            submit_async(handle_fetch_deals, user_id, query=" ".join(parts[1:]), page_start=1)
    elif cmd == "/deals":
        submit_async(handle_fetch_deals, user_id, category_code="cat_all", page_start=1)
    elif cmd == "/more":
        submit_async(handle_more_deals, user_id)
    elif cmd in ["/atta", "/rice", "/oil", "/staples"]:
        submit_async(handle_fetch_deals, user_id, category_code="cat_atta", page_start=1)
    elif cmd in ["/snacks", "/dryfruits"]:
        submit_async(handle_fetch_deals, user_id, category_code="cat_snacks", page_start=1)
    elif cmd in ["/kitchen", "/home", "/cleaning"]:
        submit_async(handle_fetch_deals, user_id, category_code="cat_kitchen", page_start=1)
    elif cmd in ["/beauty", "/personal", "/personalcare"]:
        submit_async(handle_fetch_deals, user_id, category_code="cat_personal", page_start=1)
    elif cmd in ["/electronics", "/gadgets"]:
        submit_async(handle_fetch_deals, user_id, category_code="cat_electronics", page_start=1)
    elif cmd in ["/categories", "/cat"]:
        send_message(user_id, "📂 <b>Select a Category below:</b>", reply_markup=get_categories_inline_keyboard())
    elif cmd == "/search" and len(parts) > 1:
        query_str = " ".join(parts[1:])
        submit_async(handle_fetch_deals, user_id, query=query_str, page_start=1)
    elif cmd == "/search":
        send_message(user_id, "🔍 Please specify a keyword to search. Example: <code>/search dry fruits</code> or <code>/search atta</code>")
    elif cmd == "/mindiscount" and len(parts) > 1:
        handle_set_mindiscount(user_id, parts[1])
    elif cmd == "/mindiscount":
        send_message(user_id, "🎯 Please specify discount percentage. Example: <code>/mindiscount 70</code>")
    elif cmd == "/settings":
        handle_settings(user_id)
    elif cmd in ["/status", "/ping", "/health"]:
        handle_status(user_id)
    elif cmd == "/block" and len(parts) > 1:
        handle_block_keyword(user_id, " ".join(parts[1:]))
    elif cmd == "/block":
        send_message(user_id, "⚠️ Please specify a keyword to block. Example: <code>/block rakhi</code> or <code>/block pooja</code>")
    elif cmd == "/unblock" and len(parts) > 1:
        handle_unblock_keyword(user_id, " ".join(parts[1:]))
    elif cmd == "/unblock":
        send_message(user_id, "⚠️ Please specify a keyword to unblock. Example: <code>/unblock rakhi</code>")
    elif cmd in ["/blocked", "/blocklist", "/blocks"]:
        handle_list_blocked(user_id)
    elif cmd == "/pause":
        handle_toggle_pause(user_id, pause=True)
    elif cmd == "/resume":
        handle_toggle_pause(user_id, pause=False)
    elif cmd in ["/help", "help", "?"]:
        handle_help(user_id)
    else:
        # Enforce valid choice for arbitrary text/sentences
        guidance = (
            "💡 <b>Please choose an option from the Menu ☰ or tap a category below:</b>\n\n"
            "• <code>/deals</code> — Top deals across all categories\n"
            "• <code>/categories</code> — Browse specific categories\n"
            "• <code>/more</code> — Browse next 10 pages\n"
            "• <code>/search &lt;item&gt;</code> — Search products (e.g. <code>/search ghee</code>)\n"
            "• <code>/blocked</code> — Manage blocked keywords (e.g. rakhi, pooja)\n"
            "• <code>/status</code> — View bot uptime, cron pings & next alert\n"
            "• Send your <b>6-digit PIN code</b> to update delivery location"
        )
        send_message(user_id, guidance, reply_markup=get_categories_inline_keyboard())


# --- Background Scheduler (Hourly Radar: 2 minutes past every hour IST) ---

SCHEDULED_SLOTS = [
    (f"{h:02d}:02", h, 2, (h == 0)) for h in range(24)
]

def run_scheduled_broadcast(is_master_digest: bool = False, slot_key: Optional[str] = None) -> None:
    """
    Executes a scheduled broadcast across all registered unique pincodes.
    - 12:02 AM IST (Master Digest): Resets daily tracker and sends full top deals.
    - Hourly (:02 past every hour IST): Sends fresh price drops or active deal alerts.
    """
    global LAST_BROADCAST_TIME, LAST_BROADCAST_INFO
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)
    LAST_BROADCAST_TIME = ist_now.strftime("%d %b, %I:%M %p IST")

    digest_type_str = "Daily Master Digest (12:02 AM)" if is_master_digest else "Hourly Radar Deals"
    print(f"\n[{ist_now.strftime('%I:%M:%S %p IST')}] ⏰ Running Scheduled Broadcast [{digest_type_str}] across unique pincodes...")

    pincodes = get_unique_active_pincodes()
    if not pincodes:
        print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] No active subscribed users found in database.")
        LAST_BROADCAST_INFO = "No subscribed users in DB"
        if slot_key:
            record_slot_execution(slot_key, deals_sent=0, info=LAST_BROADCAST_INFO)
        return

    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] Subscribed Pincodes: {pincodes}")

    total_broadcast_sent = 0
    today_ist = get_current_ist_date()
    for pin in pincodes:
        users = get_users_by_pincode(pin)
        if not users:
            continue

        try:
            fetcher = get_cached_fetcher(pin)
            min_user_disc_floor = min(float(u.get("min_discount") or 60.0) for u in users)
            result = fetcher.fetch_products(
                department="groceries",
                sort_on="discount_dsc",
                limit=500,
                page_start=1,
                max_pages=10,
                min_discount=min_user_disc_floor,
                in_stock_only=True
            )
            products = result.get("products", [])
            city = fetcher.location_info.get("city", "Your City")

            # Evaluate deals without prematurely stamping last_alert_date; only delivered deals are stamped below.
            evaluated_deals, _ = analyze_and_update_deals(
                products,
                pin,
                is_master_digest=is_master_digest,
                commit_alerts=False,
                user_min_discount=min_user_disc_floor
            )
            changed_deals = [d for d in evaluated_deals if d.get("diff_type") != DiffType.STALE]
            stale_deals = [d for d in evaluated_deals if d.get("diff_type") == DiffType.STALE]
            print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] PIN {pin}: {len(products)} total items | {len(changed_deals)} active deals | {len(stale_deals)} stale items.")

            sent_alerts: Dict[str, float] = {}
            # Broadcast to each user matching their min_discount threshold
            for u in users:
                user_min_disc = float(u.get("min_discount") or 60.0)
                user_limit = int(u.get("deal_limit") or 20)
                # Only broadcast deals that are genuinely new, price-dropped, or weekly refreshed
                user_deals = [d for d in changed_deals if d.get("discount_pct", 0) >= user_min_disc]

                # Filter out user's blocked keywords (e.g. custom blocked keywords)
                user_blocked_kws = get_blocked_keywords(u["user_id"])
                clean_user_deals = filter_blocked_products(user_deals, user_blocked_kws)[:user_limit]

                if not clean_user_deals:
                    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] PIN {pin}: 0 changed deals for User ID {u['user_id']}. Skipping to avoid sending repeated unchanged items.")
                    continue

                if is_master_digest:
                    header_title = "JioMart Daily Deals Digest"
                    header_sub = f"⚡ Fresh Price Drops & New Deals (≥{user_min_disc:.0f}% OFF)"
                    include_diff_tag = True
                else:
                    header_title = "JioMart Hourly Radar Deals"
                    header_sub = "⚡ Fresh Price Drops & Restocks"
                    include_diff_tag = True

                msg = format_deals_list(
                    products=clean_user_deals,
                    location_title=city,
                    pincode=pin,
                    header_title=header_title,
                    header_subtitle=header_sub,
                    include_diff_tag=include_diff_tag
                )
                ok, err_code = send_message_with_status(
                    u["user_id"],
                    msg,
                    reply_markup=get_more_inline_keyboard()
                )
                if ok:
                    for d in clean_user_deals:
                        d_uid = str(d.get("uid") or d.get("url") or d.get("name"))
                        sent_alerts[d_uid] = float(d.get("effective_price", 0.0))
                    total_broadcast_sent += len(clean_user_deals)
                    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] ✓ Sent {len(clean_user_deals)} deals to User ID: {u['user_id']} ({u.get('first_name', 'User')})")
                elif err_code == 403:
                    toggle_user_active(u["user_id"], False)
                    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] ⏸️ Paused User ID {u['user_id']} (HTTP 403: bot blocked or chat unavailable).")
                else:
                    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] ✗ Failed sending deals to User ID {u['user_id']} (error_code={err_code}).")

            if sent_alerts:
                mark_products_alerted_with_price(list(sent_alerts.items()), pin, today_ist)

        except Exception as e:
            print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] Error processing scheduled deals for PIN {pin}: {e}")

    if total_broadcast_sent > 0:
        LAST_BROADCAST_INFO = f"Broadcasted {total_broadcast_sent} deals ({digest_type_str})"
    else:
        LAST_BROADCAST_INFO = "Catalog evaluated: 0 deals matching threshold"

    if slot_key:
        record_slot_execution(slot_key, deals_sent=total_broadcast_sent, info=LAST_BROADCAST_INFO)
    try:
        prune_scheduler_history(keep_days=30)
    except Exception:
        pass

    # Force garbage collection after scan cycle to release memory back to OS
    try:
        import gc
        gc.collect()
    except Exception:
        pass


def scheduler_worker() -> None:
    """
    Robust scheduler with persistent SQLite slot tracking and 40-minute recovery window.
    Guarantees intervals are NEVER missed even if Render container boots late or sleeps.
    """
    while True:
        try:
            utc_now = datetime.datetime.now(datetime.timezone.utc)
            ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)
            today_str = ist_now.strftime("%Y-%m-%d")

            for slot_name, target_h, target_m, is_master in SCHEDULED_SLOTS:
                slot_key = f"{today_str}_{slot_name}"
                if is_slot_executed(slot_key):
                    continue

                target_dt = ist_now.replace(hour=target_h, minute=target_m, second=0, microsecond=0)
                diff_seconds = (ist_now - target_dt).total_seconds()

                # If current time is within [0, 40 minutes] after the slot's scheduled time:
                if 0 <= diff_seconds <= 2400:
                    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] ⏰ Executing scheduled slot: {slot_name} (IST)...")
                    run_scheduled_broadcast(is_master_digest=is_master, slot_key=slot_key)
                    break

        except Exception as e:
            print(f"Scheduler worker exception: {e}")

        time.sleep(20)


# --- HTTP Health Check Server (For Free Render / Koyeb Web Services) ---

def start_health_server() -> None:
    """Starts a minimal HTTP server on PORT so cloud platforms can verify service health."""
    port_str = os.environ.get("PORT")
    if not port_str:
        return

    try:
        from http.server import HTTPServer, BaseHTTPRequestHandler

        # Cache landing HTML and bookmarklet JS in memory
        html_bytes = b"OK"
        html_path = os.path.join(os.path.dirname(__file__), "index.html")
        if os.path.exists(html_path):
            try:
                with open(html_path, "rb") as f:
                    html_bytes = f.read()
            except Exception:
                pass

        js_path = os.path.join(os.path.dirname(__file__), "bookmarklet", "jiomart_deals.js")
        if not os.path.exists(js_path):
            js_path = os.path.join(os.path.dirname(__file__), "jiomart_deals.js")

        class HealthHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                global LAST_CRON_PING_TIME, TOTAL_CRON_PINGS
                utc_now = datetime.datetime.now(datetime.timezone.utc)
                ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)

                clean_path = self.path.split("?")[0].rstrip("/")
                status_code = 200
                count_ping = False

                if clean_path in ["", "/index.html"]:
                    body = html_bytes
                    content_type = "text/html; charset=utf-8"
                    count_ping = True
                elif clean_path in ["/health", "/ping"]:
                    body = b"OK"
                    content_type = "text/plain; charset=utf-8"
                    count_ping = True
                elif clean_path in ["/jiomart_deals.js", "/bookmarklet/jiomart_deals.js"]:
                    body = b""
                    if os.path.exists(js_path):
                        try:
                            with open(js_path, "rb") as f:
                                body = f.read()
                        except Exception:
                            body = b"console.error('jiomart_deals.js not readable');"
                    content_type = "application/javascript; charset=utf-8"
                elif clean_path == "/favicon.ico":
                    body = b""
                    content_type = "image/x-icon"
                    status_code = 404
                else:
                    body = b"OK"
                    content_type = "text/plain; charset=utf-8"

                if count_ping:
                    TOTAL_CRON_PINGS += 1
                    LAST_CRON_PING_TIME = ist_now.strftime("%d %b, %I:%M:%S %p IST")

                self.send_response(status_code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    if body:
                        self.wfile.write(body)
                        self.wfile.flush()
                except Exception:
                    pass
                if count_ping:
                    print(f"[{ist_now.strftime('%I:%M:%S %p IST')}] 🌐 Ping #{TOTAL_CRON_PINGS} received ({clean_path or '/'}, {status_code})")

            def do_HEAD(self):
                body = b"OK"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()

            def log_message(self, format, *args):
                pass

        port = int(port_str)
        server = HTTPServer(("0.0.0.0", port), HealthHandler)
        print(f"{Colors.CYAN}🌐 Lean Health-check server listening on port {port} for Free Web Service{Colors.RESET}")
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
    except Exception as e:
        print(f"Health server warning: {e}")


# --- Long Polling Listener ---

def start_polling() -> None:
    """Starts Telegram long-polling loop."""
    if not BOT_TOKEN:
        print(f"{Colors.RED}❌ Error: TELEGRAM_BOT_TOKEN is not set in environment or .env!{Colors.RESET}")
        print("Please configure TELEGRAM_BOT_TOKEN and rerun.")
        sys.exit(1)

    init_db()
    seeded = seed_user_from_env(resolve_location_fn=resolve_jiomart_location)
    if seeded:
        print(f"{Colors.GREEN}✓ Ensured seeded user ID {seeded.get('user_id')} (PIN: {seeded.get('pincode')}).{Colors.RESET}")
    print(f"\n{Colors.GREEN}===================================================={Colors.RESET}")
    print(f"{Colors.GREEN}🤖 JioMart Deals Hunter Bot is Online!{Colors.RESET}")
    print(f"⏰ Scheduler Active (Hourly Radar: 2 mins past every hour IST)")
    print(f"🔘 Interactive Category Buttons & /more Pagination Enabled")
    print(f"📋 Native Telegram Menu Button Registered")
    print(f"{Colors.GREEN}===================================================={Colors.RESET}\n")

    # Register native Telegram Menu button commands
    register_bot_commands()

    # Start HTTP health check server for Render Free Web Service
    start_health_server()

    # Start background scheduler thread
    sched_thread = threading.Thread(target=scheduler_worker, daemon=True)
    sched_thread.start()

    offset = 0
    while True:
        try:
            res = call_telegram_api("getUpdates", {"offset": offset, "timeout": 20}, http_timeout=35)
            if res and res.get("ok"):
                for update in res.get("result", []):
                    try:
                        process_telegram_update(update)
                    except Exception as upd_err:
                        print(f"Update handler error (update_id={update.get('update_id')}): {upd_err}")
                    finally:
                        offset = max(offset, update["update_id"] + 1)
            elif isinstance(res, dict) and res.get("error_code") == 409:
                print("⚠️ Telegram 409 Conflict: another bot instance is polling getUpdates. Retrying in 5s...")
                time.sleep(5)
                continue
            time.sleep(0.5)
        except Exception as e:
            print(f"Polling loop error: {e}")
            time.sleep(3)


if __name__ == "__main__":
    start_polling()
