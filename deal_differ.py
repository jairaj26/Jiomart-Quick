"""
=============================================================================
JioMart Smart Deal Diffing & Categorization Engine
=============================================================================
1. Groups deals into clean visual category buckets:
   - 🌾 Atta, Rice, Dal & Oil
   - 🥨 Dry Fruits, Snacks & Dairy
   - 🧼 Kitchen, Cookware & Cleaning
   - 🧴 Personal Care, Bath & Beauty
   - 🎧 Electronics & Gadgets
   - 🎁 Pooja, Seasonal & General
2. Manages Two-Tier Alert Cycles:
   - Daily Master Digest (12:05 AM IST): Resets daily tracker and sends full top deals.
   - Intra-Day Delta Alerts (6am, 12pm, 4pm, 8pm IST): Only alerts for fresh changes/price drops today.
=============================================================================
"""

import re
import datetime
from typing import Dict, List, Any, Tuple, Optional
from database import get_product_history, upsert_product_history, mark_products_alerted


class DiffType:
    NEW = "NEW"
    PRICE_DROP = "PRICE_DROP"
    DISCOUNT_UP = "DISCOUNT_UP"
    RESTOCKED = "RESTOCKED"
    STALE = "STALE"


# --- Category Buckets & Classification ---

CATEGORY_MAP = {
    "cat_atta": "🌾 Atta, Rice, Dal & Oil",
    "cat_snacks": "🥨 Dry Fruits, Snacks & Dairy",
    "cat_kitchen": "🧼 Kitchen, Cookware & Cleaning",
    "cat_personal": "🧴 Personal Care, Bath & Beauty",
    "cat_electronics": "🎧 Electronics & Gadgets",
    "cat_general": "🎁 Pooja, Seasonal & General",
    "cat_all": "🔥 All Top Deals"
}

CATEGORY_KEYWORD_BUCKETS = [
    # 1. Pooja / Festive first so "Swastik Rakhi", "Shubh Labh", etc. never false match oil/kitchen
    ("🎁 Pooja, Seasonal & General", [
        "rakhi", "pooja", "puja", "toran", "shubh labh", "agarbatti", "dhoop",
        "diya", "camphor", "havan", "festival", "festive", "stationery", "notebook",
        "luggage", "backpack", "toy", "candles", "matchbox"
    ]),
    # 2. Atta, Rice, Dal & Oil
    ("🌾 Atta, Rice, Dal & Oil", [
        "atta", "flour", "sooji", "rice", "oil", "ghee", "dal", "dhal", "pulse",
        "pulses", "masala", "spice", "spices", "sugar", "jaggery", "salt", "besan",
        "poha", "wheat", "grain", "grains", "staples", "refined oil", "rajma",
        "chana", "moong", "toor", "urad", "rava", "maida", "mustard oil", "sunflower oil"
    ]),
    # 3. Dry Fruits, Snacks & Dairy
    ("🥨 Dry Fruits, Snacks & Dairy", [
        "snack", "snacks", "dry fruit", "dry fruits", "nut", "nuts", "date", "dates",
        "biscuit", "biscuits", "cookie", "cookies", "beverage", "beverages", "tea",
        "coffee", "juice", "dairy", "bakery", "milk", "butter", "cheese", "chocolate",
        "chocolates", "sweet", "sweets", "almond", "almonds", "cashew", "cashews",
        "chia", "seed", "seeds", "pista", "raisin", "raisins", "namkeen", "noodle",
        "noodles", "pasta", "khakhra", "syrup", "drink", "drinks", "kaju", "badam",
        "kishmish", "makhana", "peanut", "peanuts", "chips"
    ]),
    # 4. Kitchen, Cookware & Cleaning
    ("🧼 Kitchen, Cookware & Cleaning", [
        "home care", "kitchen", "cleaning", "detergent", "disposable", "plastic",
        "chopper", "bottle", "scissor", "board", "mop", "container", "cookware",
        "utensil", "utensils", "plate", "plates", "flask", "knife", "cutlery",
        "storage", "broom", "scrubber", "dishwash", "floor cleaner", "tissue",
        "tissues", "foil", "glassware", "lunch box", "bucket", "hanger", "tiffin",
        "pan", "kadai", "pressure cooker"
    ]),
    # 5. Personal Care, Bath & Beauty
    ("🧴 Personal Care, Bath & Beauty", [
        "personal care", "hair care", "skin care", "oral care", "baby care",
        "bath", "hand wash", "handwash", "soap", "shampoo", "face wash", "facewash",
        "lotion", "cream", "toothpaste", "toothbrush", "deo", "perfume", "sanitary",
        "diaper", "diapers", "shaving", "conditioner", "sunscreen", "body wash",
        "bodywash", "serum", "cleanse", "dettol", "savlon", "lifebuoy", "nivea", "colgate"
    ]),
    # 6. Electronics & Gadgets
    ("🎧 Electronics & Gadgets", [
        "mobile", "audio", "smart watch", "appliance", "appliances", "electronic",
        "electronics", "headphone", "headphones", "earphone", "earphones", "tws",
        "speaker", "speakers", "cable", "charger", "trimmer", "kettle", "iron",
        "watch", "power bank", "gadget", "bluetooth", "adapter"
    ])
]

CATEGORY_BUCKETS = CATEGORY_KEYWORD_BUCKETS


def classify_category_bucket(product: Dict[str, Any]) -> str:
    """
    Classifies a product into one of the clean category buckets using:
    1. Deterministic L1/L2/L3 category slugs from JioMart Vertex hierarchy.
    2. Fallback regex word-boundary keyword matching (checking Pooja first).
    """
    l1_slug = str(product.get("l1_slug") or "").strip().lower()
    l2_slug = str(product.get("l2_slug") or "").strip().lower()
    l3_slug = str(product.get("l3_slug") or "").strip().lower()

    # 1. Deterministic Category Slugs
    # A. Pooja, Seasonal & General (Evaluated first to catch festive/stationery items)
    pooja_l2_slugs = {
        "pooja-needs", "decor-gifting", "party-accessories", "notebooks-paper-products",
        "writing-instruments-accessories", "school-supplies", "office-supplies",
        "art-craft-hobby", "bags-travel-luggage", "games-toys-activities-l2l"
    }
    pooja_l3_slugs = {
        "seasonal-decorations", "agarbatti-dhoop-stick", "pooja-accessories",
        "camphor-wicks-l3", "lamp-and-lamp-oil", "diya-candles-and-match-box",
        "party-decorations", "party-accessories-l3"
    }
    if (l1_slug == "school-office-stationery" or
            l2_slug in pooja_l2_slugs or
            l3_slug in pooja_l3_slugs):
        return "🎁 Pooja, Seasonal & General"

    # B. Kitchen, Cookware & Cleaning
    kitchen_l1_slugs = {"home", "kitchenware-l1", "tableware-l1", "disposables"}
    kitchen_l2_slugs = {
        "dishwash", "dining", "food-wrapping-essentials", "detergents-cleaners",
        "home-hygiene", "cups-mugs-and-more-l2", "gas-stove", "fresheners-repellents",
        "plates-cutlery", "pots-pans", "cutlery", "home-cleaning-tools",
        "containers-and-storage-l2", "tissues-napkins", "barware-l2",
        "flask-bottle-tiffin-boxes", "basic-electricals", "cutting-chopping",
        "kitchen-tools", "home-needs", "furnishing-personal-wear", "furniture"
    }
    if l1_slug in kitchen_l1_slugs or l2_slug in kitchen_l2_slugs:
        return "🧼 Kitchen, Cookware & Cleaning"

    # C. Atta, Rice, Dal & Oil
    if l1_slug == "cooking-essentials" and l2_slug != "dry-fruits-nuts":
        return "🌾 Atta, Rice, Dal & Oil"

    # D. Dry Fruits, Snacks & Dairy
    if l1_slug in {"biscuits-drinks-packaged-foods", "fresh-l1"} or l2_slug == "dry-fruits-nuts":
        return "🥨 Dry Fruits, Snacks & Dairy"

    # E. Personal Care, Bath & Beauty
    if l1_slug in {"personal-care", "beauty", "mom-baby-care"}:
        return "🧴 Personal Care, Bath & Beauty"

    # F. Electronics & Gadgets
    if l1_slug in {"electronics", "gadgets"} or l2_slug in {"audio", "small-appliances", "electronics"}:
        return "🎧 Electronics & Gadgets"

    # 2. Fallback Regex Word-Boundary Keyword Matching
    search_text = (
        f"{product.get('name', '')} "
        f"{product.get('brand', '')} "
        f"{' '.join(product.get('categories', []))} "
        f"{product.get('url', '')}"
    ).lower()

    for bucket_name, keywords in CATEGORY_KEYWORD_BUCKETS:
        for kw in keywords:
            pattern = rf"\b{re.escape(kw)}\b"
            if re.search(pattern, search_text, re.IGNORECASE):
                return bucket_name

    return "🎁 Pooja, Seasonal & General"


def group_products_by_category(products: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Groups a list of products by their category bucket preserving internal order."""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for p in products:
        bucket = p.get("category_bucket") or classify_category_bucket(p)
        p["category_bucket"] = bucket
        if bucket not in grouped:
            grouped[bucket] = []
        grouped[bucket].append(p)
    return grouped


def filter_by_category_code(products: List[Dict[str, Any]], cat_code: str) -> List[Dict[str, Any]]:
    """Filters products to match a specific category code (e.g. cat_atta)."""
    if not cat_code or cat_code == "cat_all":
        return products
    target_bucket_name = CATEGORY_MAP.get(cat_code)
    if not target_bucket_name:
        return products

    return [p for p in products if (p.get("category_bucket") or classify_category_bucket(p)) == target_bucket_name]


PRIORITY_HOME_BRANDS = {
    "prestige", "milton", "pigeon", "hawkins", "cello",
    "scotch-brite", "scotch brite", "borosil", "philips",
    "wonderchef", "bajaj", "butterfly", "treo", "tupperware", "signoraware"
}


def is_priority_brand(brand: str) -> bool:
    """Checks if a brand is recognized as a reputable, high-demand household brand."""
    if not brand:
        return False
    b_lower = brand.lower().strip()
    return any(pb in b_lower for pb in PRIORITY_HOME_BRANDS)


# --- Deal Diffing & Daily Alert Engine ---

def get_current_ist_date() -> str:
    """Returns today's date string in IST (YYYY-MM-DD)."""
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)
    return ist_now.strftime("%Y-%m-%d")


def analyze_and_update_deals(
    current_products: List[Dict[str, Any]],
    pincode: str,
    is_master_digest: bool = False,
    commit_alerts: bool = True
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Compares current deals against historical database records with hybrid 7-day cooldown.
    
    Separates items into:
    - main_deals: Core essentials, priority home brands, new deals, and price drops.
    - home_deals_pool: Suppressed static/all Home & Kitchen items (accessible via Telegram button).
    - pooja_deals_pool: Suppressed static/all Pooja & Seasonal items (accessible via Telegram button).
    - stale_deals: Items already alerted today or without changes.
    
    Returns:
        (main_deals, home_deals_pool, pooja_deals_pool, stale_deals)
    """
    today_date = get_current_ist_date()
    today_dt = datetime.datetime.strptime(today_date, "%Y-%m-%d").date()

    main_deals = []
    home_deals_pool = []
    pooja_deals_pool = []
    stale_deals = []

    for p in current_products:
        uid = str(p.get("uid") or p.get("url") or p.get("name"))
        curr_price = float(p.get("effective_price", 0.0))
        curr_disc = float(p.get("discount_pct", 0.0))
        curr_stock = bool(p.get("in_stock", True))
        brand = p.get("brand", "")
        bucket = classify_category_bucket(p)
        p["category_bucket"] = bucket

        is_home = (bucket == "🧼 Kitchen, Cookware & Cleaning")
        is_pooja = (bucket == "🎁 Pooja, Seasonal & General")
        is_prio = is_priority_brand(brand)

        history = get_product_history(uid, pincode)

        p_copy = dict(p)

        if not history:
            diff_type = DiffType.NEW
            diff_tag = "🆕 NEW DEAL"
            diff_reason = "First time detected at high discount"
        else:
            prev_price = float(history.get("effective_price", curr_price))
            prev_disc = float(history.get("discount_pct", curr_disc))
            prev_stock = bool(history.get("in_stock", True))
            last_alert_date_str = history.get("last_alert_date")
            last_alert_price = float(history.get("last_alert_price") or prev_price)

            days_since_alert = 999
            if last_alert_date_str:
                try:
                    last_alert_dt = datetime.datetime.strptime(last_alert_date_str, "%Y-%m-%d").date()
                    days_since_alert = (today_dt - last_alert_dt).days
                except Exception:
                    pass

            has_price_drop = curr_price < (prev_price - 1.0) or curr_price < (last_alert_price - 1.0)
            has_disc_increase = curr_disc >= (prev_disc + 2.0)
            was_restocked = not prev_stock and curr_stock

            if has_price_drop:
                drop_amt = min(prev_price, last_alert_price) - curr_price
                diff_type = DiffType.PRICE_DROP
                diff_tag = f"📉 PRICE DROP (-₹{drop_amt:,.0f})"
                diff_reason = f"Dropped from ₹{last_alert_price:,.0f} to ₹{curr_price:,.0f}"
            elif was_restocked:
                diff_type = DiffType.RESTOCKED
                diff_tag = "🔄 BACK IN STOCK"
                diff_reason = "Previously out of stock"
            elif has_disc_increase:
                disc_diff = curr_disc - prev_disc
                diff_type = DiffType.DISCOUNT_UP
                diff_tag = f"💥 DISCOUNT UP (+{disc_diff:.0f}%)"
                diff_reason = f"Discount increased from {prev_disc:.0f}% to {curr_disc:.0f}%"
            elif days_since_alert >= 7 or is_master_digest:
                diff_type = DiffType.NEW
                diff_tag = "🗓️ WEEKLY TOP PICK"
                diff_reason = "7-day refresh for active high-discount item"
            else:
                diff_type = DiffType.STALE
                diff_tag = "STALE"
                diff_reason = "Unchanged price within 7 days"

        p_copy["diff_type"] = diff_type
        p_copy["diff_tag"] = diff_tag
        p_copy["diff_reason"] = diff_reason

        # Enforce Category Hiding across ALL diff states:
        # 1. Pooja deals: Always route to pooja_deals_pool, never to main_deals
        if is_pooja:
            pooja_deals_pool.append(p_copy)
            upsert_product_history(p, pincode)

        # 2. Non-priority Home deals: Always route to home_deals_pool, never to main_deals
        elif is_home and not is_prio:
            home_deals_pool.append(p_copy)
            upsert_product_history(p, pincode)

        # 3. Core essentials, electronics, personal care, OR Priority Home Brands (Prestige/Milton/etc.)
        else:
            if is_home and is_prio:
                home_deals_pool.append(p_copy)

            if commit_alerts:
                # Scheduled broadcast: only alert on genuine price changes/refreshes
                if diff_type != DiffType.STALE:
                    main_deals.append(p_copy)
                    upsert_product_history(p, pincode, last_alert_date=today_date, last_alert_price=curr_price)
                else:
                    stale_deals.append(p_copy)
                    upsert_product_history(p, pincode)
            else:
                # Interactive UI browsing (/deals, /more, /search): display active deals
                main_deals.append(p_copy)
                upsert_product_history(p, pincode)

    return main_deals, home_deals_pool, pooja_deals_pool, stale_deals
