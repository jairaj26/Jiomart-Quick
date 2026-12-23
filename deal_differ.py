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
2. Smart Brand & Keyword Discount Cap Engine:
   - Rule A: 90% OFF (or price <= ₹15) Cap for Festive, Pooja, Decor, String Lights,
     Toys, Bedding, Bags & Inflated Gadget Brands.
   - Rule B: 85% OFF (or price <= ₹15) Cap for JioMart Private-Label / Generic Home,
     Plasticware & Deo Brands (exempts Priority Home Brands like Prestige, Milton, etc.).
   - Rule C: 80% OFF Cap for Olive Oil / Pomace.
   - Default Rule: User minimum discount (default 60%).
3. Manages Two-Tier Alert Cycles:
   - Daily Master Digest (12:02 AM IST): Resets daily tracker and sends full top deals.
   - Intra-Day Radar Alerts (Hourly :02 IST): Only alerts for fresh changes/price drops.
=============================================================================
"""

import re
import datetime
from typing import Dict, List, Any, Tuple, Optional
from database import get_product_histories, upsert_product_history_batch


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
    # 1. Pooja / Festive first so "Swastik Rakhi", "Shubh Labh", "Pan Aromas", etc. never false match oil/kitchen
    ("🎁 Pooja, Seasonal & General", [
        "rakhi", "pooja", "puja", "toran", "shubh labh", "agarbatti", "dhoop",
        "diya", "camphor", "havan", "festival", "festive", "stationery", "notebook",
        "luggage", "backpack", "toy", "candles", "matchbox", "pan aroma", "pan aromas",
        "divine sutra", "shubhkart", "om bhakti", "mangaldeep", "incense", "kapoor",
        "dani", "aarti", "chowki", "thali", "kumkum", "kum kum", "haldi", "roli",
        "chawal", "kalash", "shringar", "laddu gopal", "assan", "aasan", "idol",
        "murti", "statue", "rangoli", "bandhanwar", "mala", "decorative", "showpiece",
        "wall hanging", "shagun", "string light", "fairy light", "rice light", "led light"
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
        "home care", "kitchen", "cleaning", "cleaner", "toilet cleaner", "detergent",
        "disposable", "plastic", "chopper", "bottle", "scissor", "board", "mop",
        "container", "cookware", "utensil", "utensils", "plate", "plates", "flask",
        "knife", "cutlery", "storage", "broom", "scrubber", "dishwash", "floor cleaner",
        "tissue", "tissues", "foil", "glassware", "lunch box", "bucket", "hanger",
        "tiffin", "pan", "kadai", "pressure cooker", "harpic", "lizol"
    ]),
    # 5. Personal Care, Bath & Beauty
    ("🧴 Personal Care, Bath & Beauty", [
        "personal care", "hair care", "skin care", "oral care", "baby care",
        "bath", "hand wash", "handwash", "soap", "shampoo", "face wash", "facewash",
        "lotion", "cream", "toothpaste", "toothbrush", "deo", "perfume", "sanitary",
        "diaper", "diapers", "shaving", "conditioner", "sunscreen", "body wash",
        "bodywash", "serum", "cleanse", "dettol", "savlon", "lifebuoy", "nivea",
        "colgate", "pantene"
    ]),
    # 6. Electronics & Gadgets
    ("🎧 Electronics & Gadgets", [
        "mobile", "audio", "smart watch", "appliance", "appliances", "electronic",
        "electronics", "headphone", "headphones", "earphone", "earphones", "tws",
        "speaker", "speakers", "cable", "charger", "trimmer", "kettle", "iron",
        "watch", "power bank", "gadget", "bluetooth", "adapter"
    ])
]

_COMPILED_CATEGORY_KEYWORD_BUCKETS = [
    (bucket_name, [re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE) for kw in keywords])
    for bucket_name, keywords in CATEGORY_KEYWORD_BUCKETS
]

CATEGORY_BUCKETS = CATEGORY_KEYWORD_BUCKETS


# --- Smart Brand & Keyword Discount Cap Engine Rules ---

RULE_A_BRANDS = {
    "pan aroma", "pan aromas", "divine sutra", "house of festival",
    "house of festival (hof)", "hof", "igp", "elite utssav", "shubhkart",
    "om bhakti", "mangaldeep", "gerat elektro", "gsons", "anmol toys",
    "itoys", "kiara", "ulhaas", "happy living", "le gear", "safari",
    "lavie sport", "priority", "hammer", "nu republic", "dubstep",
    "kratos", "motu patlu", "garfield", "paw patrol"
}

RULE_A_KEYWORDS = [
    # Pooja & Festive
    "pooja", "puja", "rakhi", "toran", "shubh labh", "diya", "agarbatti",
    "dhoop", "camphor", "kapoor", "dani", "aarti", "chowki",
    "kumkum", "kum kum", "roli", "kalash", "shringar",
    "laddu gopal", "assan", "aasan", "idol", "murti", "statue", "rangoli",
    "bandhanwar", "mala", "havan", "incense", "decorative", "showpiece",
    "wall hanging", "shagun",
    # Lights & Seasonal
    "lighting chain", "string light", "fairy light", "rice light", "strip light",
    "led light", "jhalar", "seasonal-decorations", "seasonal decorations",
    # Toys & Novelty
    "toy", "toys", "doll", "roll cap", "slime", "balloon", "party",
    "keychain", "bandana", "selfie stick",
    # Bedding & Luggage
    "bedsheet", "comforter", "dohar", "pillow", "pillow cover", "cushion",
    "curtain", "doormat", "duffle", "daypack", "backpack", "college bag",
    "trolley", "luggage"
]
_RULE_A_BRAND_REGEXES = [re.compile(rf"\b{re.escape(b)}\b", re.IGNORECASE) for b in RULE_A_BRANDS]
_RULE_A_REGEXES = [re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE) for kw in RULE_A_KEYWORDS]

RULE_B_BRANDS = {
    "home one", "all time", "joyo", "polyset", "ratan", "mastercook",
    "veer steel", "jayco", "my home", "myhome", "my home scrubz",
    "my home mopz", "my home expelz", "scrubz", "chakaachak", "b vishal",
    "anjali", "simply smart", "project eve", "glimmer"
}

RULE_B_KEYWORDS = [
    "chopper", "mason jar", "plastic container", "plastic basket",
    "chopping board", "whisk", "tea strainer", "ice cube tray",
    "soap case", "cloth clip", "hanger", "hook"
]
_RULE_B_BRAND_REGEXES = [re.compile(rf"\b{re.escape(b)}\b", re.IGNORECASE) for b in RULE_B_BRANDS]
_RULE_B_REGEXES = [re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE) for kw in RULE_B_KEYWORDS]

PRIORITY_HOME_BRANDS = {
    "prestige", "milton", "pigeon", "hawkins", "cello",
    "scotch-brite", "scotch brite", "borosil", "philips",
    "wonderchef", "bajaj", "butterfly", "treo", "tupperware", "signoraware"
}
_PRIORITY_BRAND_REGEXES = [re.compile(rf"\b{re.escape(pb)}\b", re.IGNORECASE) for pb in PRIORITY_HOME_BRANDS]

RULE_C_KEYWORDS = ["olive oil", "pomace"]
_RULE_C_REGEXES = [re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE) for kw in RULE_C_KEYWORDS]


def _matches_brand_in_set(brand: str, brand_set: set, regex_list: List[re.Pattern]) -> bool:
    """Helper to check if a brand matches an entry in a given set with word boundaries."""
    if not brand:
        return False
    b_norm = brand.lower().strip()
    if b_norm in brand_set:
        return True
    return any(rx.search(b_norm) for rx in regex_list)


def is_priority_brand(brand: str) -> bool:
    """Checks if a brand is recognized as a reputable, high-demand household brand."""
    if not brand:
        return False
    b_lower = brand.lower().strip()
    if b_lower in PRIORITY_HOME_BRANDS:
        return True
    return any(rx.search(b_lower) for rx in _PRIORITY_BRAND_REGEXES)


def passes_smart_discount_cap(product: Dict[str, Any], user_min_discount: float = 60.0) -> bool:
    """
    Evaluates whether a product passes the Smart Brand & Keyword Discount Cap Engine.

    - Rule A: 90% OFF (or price <= ₹15) Cap for Festive, Pooja, Decor, String Lights,
              Toys, Bedding, Bags & Inflated Gadget Brands.
    - Rule B: 85% OFF (or price <= ₹15) Cap for JioMart Private-Label / Generic Home,
              Plasticware & Deo Brands (exempts Priority Home Brands like Prestige, Milton, etc.).
    - Rule C: 80% OFF Cap for Olive Oil / Pomace.
    - Default Rule: User minimum discount (default 60%).
    """
    name = (product.get("name") or "").lower()
    brand = (product.get("brand") or "").lower().strip()
    cats = " ".join(product.get("categories") or []).lower()
    l1 = (product.get("l1_slug") or "").lower()
    l2 = (product.get("l2_slug") or "").lower()
    l3 = (product.get("l3_slug") or "").lower()
    search_text = f"{name} {brand} {cats} {l1} {l2} {l3}"

    disc = float(product.get("discount_pct", 0.0))
    price = float(product.get("effective_price", 0.0))

    # --- Rule A: 90% OFF (or Ultra-Low Price <= 15) Cap ---
    is_rule_a = False
    if brand:
        is_rule_a = _matches_brand_in_set(brand, RULE_A_BRANDS, _RULE_A_BRAND_REGEXES)

    if not is_rule_a:
        for rx in _RULE_A_BRAND_REGEXES:
            if rx.search(name):
                is_rule_a = True
                break

    if not is_rule_a and not is_priority_brand(brand):
        for rx in _RULE_A_REGEXES:
            if rx.search(search_text):
                is_rule_a = True
                break

    if is_rule_a:
        if not (disc >= 90.0 or price <= 15.0):
            return False
        return disc >= user_min_discount or price <= 15.0

    # --- Rule B: 85% OFF (or Ultra-Low Price <= 15) Cap ---
    is_rule_b = False
    if brand:
        is_rule_b = _matches_brand_in_set(brand, RULE_B_BRANDS, _RULE_B_BRAND_REGEXES)

    if not is_rule_b:
        for rx in _RULE_B_BRAND_REGEXES:
            if rx.search(name):
                is_rule_b = True
                break

    if not is_rule_b and not is_priority_brand(brand):
        for rx in _RULE_B_REGEXES:
            if rx.search(search_text):
                is_rule_b = True
                break

    if is_rule_b:
        if not (disc >= 85.0 or price <= 15.0):
            return False
        return disc >= user_min_discount or price <= 15.0

    # --- Rule C: 80% OFF Cap for Olive Oil ---
    is_rule_c = False
    for rx in _RULE_C_REGEXES:
        if rx.search(search_text):
            is_rule_c = True
            break

    if is_rule_c:
        if not (disc >= 80.0):
            return False
        return disc >= user_min_discount

    # --- Default Rule ---
    return disc >= user_min_discount or price <= 15.0


def classify_category_bucket(product: Dict[str, Any]) -> str:
    """
    Classifies a product into one of the clean category buckets using:
    1. Deterministic L1/L2/L3 category slugs from JioMart Vertex hierarchy.
    2. Fallback regex word-boundary keyword matching (checking Pooja first).
    """
    l1_slug = str(product.get("l1_slug") or "").strip().lower()
    l2_slug = str(product.get("l2_slug") or "").strip().lower()
    l3_slug = str(product.get("l3_slug") or "").strip().lower()
    dept = str(product.get("department") or "").strip().lower()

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

    # B. Personal Care, Bath & Beauty
    if l1_slug in {"personal-care", "beauty", "mom-baby-care"}:
        return "🧴 Personal Care, Bath & Beauty"

    # C. Atta, Rice, Dal & Oil
    if l1_slug == "cooking-essentials" and l2_slug != "dry-fruits-nuts":
        return "🌾 Atta, Rice, Dal & Oil"

    # D. Dry Fruits, Snacks & Dairy
    if l1_slug in {"biscuits-drinks-packaged-foods", "fresh-l1"} or l2_slug == "dry-fruits-nuts":
        return "🥨 Dry Fruits, Snacks & Dairy"

    # E. Kitchen, Cookware & Cleaning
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

    # F. Electronics & Gadgets
    electronics_l1_slugs = {
        "electronics", "gadgets", "mobiles-tablets", "home-appliances", "cameras",
        "computers-tablets", "audio", "personal-care-appliances", "smart-devices",
        "office-devices", "gaming", "tv-video-appliances", "large-appliances",
        "wearables-smart-tech-l1", "tv-home-entertainment", "audio-smart-home-l1"
    }
    if dept == "electronics" or l1_slug in electronics_l1_slugs or l2_slug in {"audio", "small-appliances", "electronics", "smart-watches"}:
        return "🎧 Electronics & Gadgets"

    # 2. Fallback Regex Word-Boundary Keyword Matching
    search_text = (
        f"{product.get('name', '')} "
        f"{product.get('brand', '')} "
        f"{' '.join(product.get('categories', []))} "
        f"{l1_slug} {l2_slug} {l3_slug} "
        f"{product.get('url', '')}"
    ).lower()

    for bucket_name, regex_list in _COMPILED_CATEGORY_KEYWORD_BUCKETS:
        for rx in regex_list:
            if rx.search(search_text):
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
    commit_alerts: bool = True,
    user_min_discount: float = 60.0
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Compares current deals against historical database records with hybrid 7-day cooldown.
    
    Filters products through passes_smart_discount_cap(p, user_min_discount=user_min_discount).
    All categories flow directly into main_deals without category suppression.
    
    When commit_alerts=False (interactive /deals, /more, /search, category buttons):
      Returns all matching deals in main_deals without overwriting last_alert_date.
    
    When commit_alerts=True (scheduled broadcasts):
      Only includes genuinely changed deals (NEW, PRICE_DROP, RESTOCKED, DISCOUNT_UP,
      or WEEKLY TOP PICK / is_master_digest) and stamps last_alert_date=today_date.
    
    Returns:
        (main_deals, stale_deals)
    """
    today_date = get_current_ist_date()
    today_dt = datetime.datetime.strptime(today_date, "%Y-%m-%d").date()

    main_deals: List[Dict[str, Any]] = []
    stale_deals: List[Dict[str, Any]] = []

    eligible: List[Tuple[Dict[str, Any], str]] = []
    seen_uids = set()
    for p in current_products:
        # 1. Apply Smart Brand & Keyword Discount Cap Engine
        if not passes_smart_discount_cap(p, user_min_discount=user_min_discount):
            continue
        uid = str(p.get("uid") or p.get("url") or p.get("name"))
        if uid in seen_uids:
            continue
        seen_uids.add(uid)
        eligible.append((p, uid))

    histories = get_product_histories([uid for _, uid in eligible], pincode)
    db_updates: List[Dict[str, Any]] = []

    for p, uid in eligible:
        curr_price = float(p.get("effective_price", 0.0))
        curr_disc = float(p.get("discount_pct", 0.0))
        curr_stock = bool(p.get("in_stock", True))
        bucket = p.get("category_bucket") or classify_category_bucket(p)
        p["category_bucket"] = bucket

        history = histories.get(uid)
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
            raw_last_alert_price = history.get("last_alert_price")
            last_alert_price = prev_price if raw_last_alert_price is None else float(raw_last_alert_price)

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

            if last_alert_date_str is None:
                diff_type = DiffType.NEW
                diff_tag = "🆕 NEW DEAL"
                diff_reason = "First time alerted at high discount"
            elif has_price_drop:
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

        if commit_alerts:
            # Scheduled broadcast: only alert on genuine price changes/refreshes
            if diff_type != DiffType.STALE:
                main_deals.append(p_copy)
                db_updates.append({"product": p, "last_alert_date": today_date, "last_alert_price": curr_price})
            else:
                stale_deals.append(p_copy)
                db_updates.append({"product": p, "last_alert_date": None, "last_alert_price": None})
        else:
            # Interactive UI browsing (/deals, /more, /search, category buttons):
            # Display active deals without altering last_alert_date
            main_deals.append(p_copy)
            db_updates.append({"product": p, "last_alert_date": None, "last_alert_price": None})

    upsert_product_history_batch(db_updates, pincode)
    return main_deals, stale_deals
