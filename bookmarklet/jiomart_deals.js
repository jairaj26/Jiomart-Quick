/**
 * =============================================================================
 * ⚡ JioMart Smart Deals Hunter - Browser Bookmarklet
 * =============================================================================
 * Directly queries JioMart's Vertex API from inside jiomart.com.
 * Features:
 * - Auto-detects active PIN code from DOM / localStorage / cookies
 * - Smart Brand & Keyword Discount Cap Engine (90% / 85% / 80% caps)
 * - Configurable Discount Chips: 50%, 60%, 70%, 75%, 80%, 85% (default 60%)
 * - Instant Category Tabs with hierarchy slugs & word-boundary regex
 * - Non-destructive DOM rendering (search input never loses focus)
 * - Pagination ("⏩ Load Next 5 Pages") beyond page 3
 * - Multi-department support (Groceries & Electronics)
 * - Clean XSS escaping & deduplicated brand titles
 * =============================================================================
 */

(function () {
  'use strict';

  // Toggle existing drawer if already present
  if (window.__JIOMART_DEALS_ACTIVE__) {
    const existing = document.getElementById('jm-deals-drawer');
    if (existing) {
      existing.style.display = existing.style.display === 'none' ? 'flex' : 'none';
      return;
    }
  }

  // Ensure user is on JioMart
  if (!window.location.hostname.includes('jiomart.com')) {
    const proceed = confirm(
      '⚡ JioMart Deals Hunter must be opened on https://www.jiomart.com.\n\nWould you like to open JioMart now?'
    );
    if (proceed) {
      window.location.href = 'https://www.jiomart.com';
    }
    return;
  }

  window.__JIOMART_DEALS_ACTIVE__ = true;

  // --- Configuration ---
  const AUTH_BEARER = 'Bearer Njg1OTQ1ZjQ2YzhjN2FlZTNmM2FmNjA1OlRwS3c3d0Q5aA==';
  const DEFAULT_PINCODE = '560045';

  // --- Smart Brand & Keyword Discount Cap Rules ---
  const RULE_A_BRANDS = new Set([
    "pan aroma", "pan aromas", "divine sutra", "house of festival",
    "house of festival (hof)", "hof", "igp", "elite utssav", "shubhkart",
    "om bhakti", "mangaldeep", "gerat elektro", "gsons", "anmol toys",
    "itoys", "kiara", "ulhaas", "happy living", "le gear", "safari",
    "lavie sport", "priority", "hammer", "nu republic", "dubstep",
    "kratos", "motu patlu", "garfield", "paw patrol"
  ]);

  const RULE_A_KEYWORDS = [
    "pooja", "puja", "rakhi", "toran", "shubh labh", "diya", "agarbatti",
    "dhoop", "camphor", "kapoor", "dani", "aarti", "chowki",
    "kumkum", "kum kum", "roli", "kalash", "shringar",
    "laddu gopal", "assan", "aasan", "idol", "murti", "statue", "rangoli",
    "bandhanwar", "mala", "havan", "incense", "decorative", "showpiece",
    "wall hanging", "shagun",
    "lighting chain", "string light", "fairy light", "rice light", "strip light",
    "led light", "jhalar", "seasonal-decorations",
    "toy", "toys", "doll", "roll cap", "slime", "balloon", "party",
    "keychain", "bandana", "selfie stick",
    "bedsheet", "comforter", "dohar", "pillow", "pillow cover", "cushion",
    "curtain", "doormat", "duffle", "daypack", "backpack", "college bag",
    "trolley", "luggage"
  ];
  const RULE_A_BRAND_REGEXES = Array.from(RULE_A_BRANDS).map(b => new RegExp('\\b' + b.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));
  const RULE_A_REGEXES = RULE_A_KEYWORDS.map(kw => new RegExp('\\b' + kw.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));

  const RULE_B_BRANDS = new Set([
    "home one", "all time", "joyo", "polyset", "ratan", "mastercook",
    "veer steel", "jayco", "my home", "myhome", "my home scrubz",
    "my home mopz", "my home expelz", "scrubz", "chakaachak", "b vishal",
    "anjali", "simply smart", "project eve", "glimmer"
  ]);

  const RULE_B_KEYWORDS = [
    "chopper", "mason jar", "plastic container", "plastic basket",
    "chopping board", "whisk", "tea strainer", "ice cube tray",
    "soap case", "cloth clip", "hanger", "hook"
  ];
  const RULE_B_BRAND_REGEXES = Array.from(RULE_B_BRANDS).map(b => new RegExp('\\b' + b.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));
  const RULE_B_REGEXES = RULE_B_KEYWORDS.map(kw => new RegExp('\\b' + kw.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));

  const PRIORITY_HOME_BRANDS = [
    "prestige", "milton", "pigeon", "hawkins", "cello",
    "scotch-brite", "scotch brite", "borosil", "philips",
    "wonderchef", "bajaj", "butterfly", "treo", "tupperware", "signoraware"
  ];
  const PRIORITY_HOME_REGEXES = PRIORITY_HOME_BRANDS.map(pb => new RegExp('\\b' + pb.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));

  const RULE_C_KEYWORDS = ["olive oil", "pomace"];
  const RULE_C_REGEXES = RULE_C_KEYWORDS.map(kw => new RegExp('\\b' + kw.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));

  function matchesBrandInSet(brand, brandSet, regexList) {
    if (!brand) return false;
    const bNorm = brand.toLowerCase().trim();
    if (brandSet.has(bNorm)) return true;
    return regexList.some(rx => rx.test(bNorm));
  }

  function isPriorityBrand(brand) {
    if (!brand) return false;
    const bNorm = brand.toLowerCase().trim();
    if (PRIORITY_HOME_BRANDS.includes(bNorm)) return true;
    return PRIORITY_HOME_REGEXES.some(rx => rx.test(bNorm));
  }

  function passesSmartCap(product, minDiscount) {
    const name = (product.name || '').toLowerCase();
    const brand = (product.brand || '').toLowerCase().trim();
    const cats = (product.rawCategories || []).join(' ').toLowerCase();
    const l1 = (product.l1Slug || '').toLowerCase();
    const l2 = (product.l2Slug || '').toLowerCase();
    const l3 = (product.l3Slug || '').toLowerCase();
    const searchText = `${name} ${brand} ${cats} ${l1} ${l2} ${l3}`;

    const disc = Number(product.discountPct || 0);
    const price = Number(product.effectivePrice || 0);

    // Rule A — 90% OFF (or price <= 15) Cap
    let isRuleA = false;
    if (brand) {
      isRuleA = matchesBrandInSet(brand, RULE_A_BRANDS, RULE_A_BRAND_REGEXES);
    }
    if (!isRuleA) {
      isRuleA = RULE_A_BRAND_REGEXES.some(rx => rx.test(name));
    }
    if (!isRuleA && !isPriorityBrand(brand)) {
      isRuleA = RULE_A_REGEXES.some(rx => rx.test(searchText));
    }
    if (isRuleA) {
      if (!(disc >= 90 || price <= 15)) return false;
      return disc >= minDiscount || price <= 15;
    }

    // Rule B — 85% OFF (or price <= 15) Cap
    let isRuleB = false;
    if (brand) {
      isRuleB = matchesBrandInSet(brand, RULE_B_BRANDS, RULE_B_BRAND_REGEXES);
    }
    if (!isRuleB) {
      isRuleB = RULE_B_BRAND_REGEXES.some(rx => rx.test(name));
    }
    if (!isRuleB && !isPriorityBrand(brand)) {
      isRuleB = RULE_B_REGEXES.some(rx => rx.test(searchText));
    }
    if (isRuleB) {
      if (!(disc >= 85 || price <= 15)) return false;
      return disc >= minDiscount || price <= 15;
    }

    // Rule C — 80% OFF Cap for Olive Oil
    let isRuleC = false;
    for (const rx of RULE_C_REGEXES) {
      if (rx.test(searchText)) {
        isRuleC = true;
        break;
      }
    }
    if (isRuleC) {
      if (disc < 80) return false;
      return disc >= minDiscount;
    }

    // Default Rule
    return disc >= minDiscount || price <= 15;
  }

  // --- Category Definitions ---
  const CATEGORIES = [
    { id: 'all', name: '🔥 All Deals', keywords: [] },
    {
      id: 'staples',
      name: '🌾 Atta, Rice & Oil',
      l1Slugs: ['cooking-essentials'],
      keywords: [
        'atta', 'flour', 'sooji', 'rice', 'oil', 'ghee', 'dal', 'dhal', 'pulse',
        'pulses', 'masala', 'spice', 'spices', 'sugar', 'jaggery', 'salt', 'besan',
        'poha', 'wheat', 'grain', 'grains', 'staples', 'refined oil', 'rajma',
        'chana', 'moong', 'toor', 'urad', 'rava', 'maida', 'mustard oil', 'sunflower oil'
      ]
    },
    {
      id: 'snacks',
      name: '🥨 Snacks & Dry Fruits',
      l1Slugs: ['biscuits-drinks-packaged-foods', 'fresh-l1'],
      l2Slugs: ['dry-fruits-nuts'],
      keywords: [
        'snack', 'snacks', 'dry fruit', 'dry fruits', 'nut', 'nuts', 'date', 'dates',
        'biscuit', 'biscuits', 'cookie', 'cookies', 'beverage', 'beverages', 'tea',
        'coffee', 'juice', 'dairy', 'bakery', 'milk', 'butter', 'cheese', 'chocolate',
        'chocolates', 'sweet', 'sweets', 'almond', 'almonds', 'cashew', 'cashews',
        'chia', 'seed', 'seeds', 'pista', 'raisin', 'raisins', 'namkeen', 'noodle',
        'noodles', 'pasta', 'khakhra', 'syrup', 'drink', 'drinks', 'kaju', 'badam',
        'kishmish', 'makhana', 'peanut', 'peanuts', 'chips'
      ]
    },
    {
      id: 'kitchen',
      name: '🧼 Kitchen & Home',
      l1Slugs: ['home', 'kitchenware-l1', 'tableware-l1', 'disposables'],
      keywords: [
        'home care', 'kitchen', 'cleaning', 'cleaner', 'toilet cleaner', 'detergent', 'disposable', 'plastic',
        'chopper', 'bottle', 'scissor', 'board', 'mop', 'container', 'cookware',
        'utensil', 'utensils', 'plate', 'plates', 'flask', 'knife', 'cutlery',
        'storage', 'broom', 'scrubber', 'dishwash', 'floor cleaner', 'tissue',
        'tissues', 'foil', 'glassware', 'lunch box', 'bucket', 'hanger', 'tiffin',
        'pan', 'kadai', 'pressure cooker', 'harpic', 'lizol'
      ]
    },
    {
      id: 'personal',
      name: '🧴 Personal Care',
      l1Slugs: ['personal-care', 'beauty', 'mom-baby-care'],
      keywords: [
        'personal care', 'hair care', 'skin care', 'oral care', 'baby care',
        'bath', 'hand wash', 'handwash', 'soap', 'shampoo', 'face wash', 'facewash',
        'lotion', 'cream', 'toothpaste', 'toothbrush', 'deo', 'perfume', 'sanitary',
        'diaper', 'diapers', 'shaving', 'conditioner', 'sunscreen', 'body wash',
        'bodywash', 'serum', 'cleanse', 'dettol', 'savlon', 'lifebuoy', 'nivea', 'colgate'
      ]
    },
    {
      id: 'electronics',
      name: '🎧 Electronics',
      l1Slugs: [
        'electronics', 'gadgets', 'mobiles-tablets', 'home-appliances', 'cameras',
        'computers-tablets', 'audio', 'personal-care-appliances', 'smart-devices',
        'office-devices', 'gaming', 'tv-video-appliances', 'large-appliances',
        'wearables-smart-tech-l1', 'tv-home-entertainment', 'audio-smart-home-l1'
      ],
      l2Slugs: [
        'audio', 'small-appliances', 'electronics', 'smart-watches',
        'headphones-and-earbuds-l2', 'television-accessories-l2'
      ],
      keywords: [
        'mobile', 'audio', 'smart watch', 'smartwatch', 'smartwatches', 'watches',
        'wearable', 'wearables', 'appliance', 'appliances', 'electronic',
        'electronics', 'headphone', 'headphones', 'earphone', 'earphones', 'tws',
        'earbuds', 'buds', 'neckband', 'speaker', 'speakers', 'cable', 'charger',
        'charging', 'type-c', 'usb', 'trimmer', 'kettle', 'iron', 'watch',
        'power bank', 'gadget', 'bluetooth', 'adapter'
      ]
    },
    {
      id: 'pooja',
      name: '🎁 Pooja & Festive',
      l1Slugs: ['school-office-stationery'],
      l2Slugs: [
        'pooja-needs', 'decor-gifting', 'party-accessories', 'notebooks-paper-products',
        'writing-instruments-accessories', 'school-supplies', 'office-supplies',
        'art-craft-hobby', 'bags-travel-luggage', 'games-toys-activities-l2l'
      ],
      l3Slugs: [
        'seasonal-decorations', 'agarbatti-dhoop-stick', 'pooja-accessories',
        'camphor-wicks-l3', 'lamp-and-lamp-oil', 'diya-candles-and-match-box',
        'party-decorations', 'party-accessories-l3'
      ],
      keywords: [
        'rakhi', 'pooja', 'puja', 'toran', 'shubh labh', 'agarbatti', 'dhoop',
        'diya', 'camphor', 'havan', 'festival', 'festive', 'stationery', 'notebook',
        'luggage', 'backpack', 'toy', 'candles', 'matchbox', 'pan aroma', 'pan aromas',
        'divine sutra', 'shubhkart', 'om bhakti', 'mangaldeep', 'incense', 'kapoor',
        'dani', 'aarti', 'chowki', 'kumkum', 'kum kum', 'roli', 'kalash', 'shringar',
        'laddu gopal', 'assan', 'aasan', 'idol', 'murti', 'statue', 'rangoli',
        'bandhanwar', 'mala', 'decorative', 'showpiece', 'wall hanging', 'shagun',
        'string light', 'fairy light', 'rice light', 'led light'
      ]
    }
  ];

  // Compile regexes for each category
  CATEGORIES.forEach(cat => {
    cat.regexes = (cat.keywords || []).map(kw => new RegExp('\\b' + kw.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'i'));
  });

  const INITIAL_END_PAGE = 6;

  // --- State ---
  let state = {
    pincode: DEFAULT_PINCODE,
    city: 'Bengaluru',
    stateName: 'Karnataka',
    minDiscount: 60,
    selectedCategory: 'all',
    searchQuery: '',
    smartFilter: true,
    products: [],
    loading: false,
    loadingMore: false,
    errorMsg: '',
    fetchSeq: 0,
    currentPage: INITIAL_END_PAGE,
    currentDepartment: 'groceries',
    deliveryInfo: null
  };

  function escapeHtml(str) {
    if (str == null) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // --- Auto-Detect PIN code from JioMart DOM / Storage / Cookie ---
  function detectInitialPincode() {
    try {
      const stored = localStorage.getItem('__jm_deals_pin') ||
                     localStorage.getItem('pincode') ||
                     localStorage.getItem('user_pincode') ||
                     localStorage.getItem('delivery_pincode');
      if (stored && /^\d{6}$/.test(stored.trim())) {
        return stored.trim();
      }

      // Check app_location_details cookie
      const appLocCookie = document.cookie.split('; ').find(row => row.startsWith('app_location_details='));
      if (appLocCookie) {
        try {
          const val = decodeURIComponent(appLocCookie.split('=')[1]);
          const parsed = JSON.parse(val);
          const pin = String(parsed.pincode || parsed.pin || '').trim();
          if (/^\d{6}$/.test(pin)) {
            return pin;
          }
        } catch (err) {}
      }

      // Check cookies
      const match = document.cookie.match(/(?:^|;\s*)(?:pincode|nms_mgo_pincode)=(\d{6})/);
      if (match && match[1]) {
        return match[1];
      }

      // Check header DOM elements for 6-digit pin
      const headerText = document.querySelector('header')?.innerText || '';
      const docMatch = headerText.match(/\b([1-9][0-9]{5})\b/);
      if (docMatch && docMatch[1]) {
        return docMatch[1];
      }
    } catch (e) {
      console.warn('[JioMart Deals] Could not auto-detect PIN:', e);
    }
    return DEFAULT_PINCODE;
  }

  state.pincode = detectInitialPincode();

  // --- Styles ---
  const styleEl = document.createElement('style');
  styleEl.id = 'jm-deals-styles';
  styleEl.textContent = `
    #jm-deals-drawer {
      position: fixed;
      top: 0;
      right: 0;
      width: 460px;
      max-width: 100vw;
      height: 100vh;
      background: #0f172a;
      color: #f8fafc;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      z-index: 2147483647;
      box-shadow: -8px 0 32px rgba(0, 0, 0, 0.45);
      display: flex;
      flex-direction: column;
      border-left: 1px solid #1e293b;
      transition: transform 0.3s cubic-bezier(0.16, 1, 0.3, 1);
      box-sizing: border-box;
    }
    #jm-deals-drawer * {
      box-sizing: border-box;
    }
    .jm-header {
      padding: 16px 20px;
      background: #1e293b;
      border-bottom: 1px solid #334155;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .jm-title-wrap {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .jm-logo {
      font-size: 22px;
    }
    .jm-title {
      font-size: 17px;
      font-weight: 700;
      color: #f8fafc;
      letter-spacing: -0.3px;
    }
    .jm-subtitle {
      font-size: 11px;
      color: #94a3b8;
    }
    .jm-close-btn {
      background: #334155;
      border: none;
      color: #cbd5e1;
      width: 32px;
      height: 32px;
      border-radius: 8px;
      font-size: 18px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: background 0.15s, color 0.15s;
    }
    .jm-close-btn:hover {
      background: #ef4444;
      color: #fff;
    }
    .jm-location-bar {
      padding: 10px 20px;
      background: #1e293b;
      border-bottom: 1px solid #334155;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 13px;
    }
    .jm-location-info {
      display: flex;
      align-items: center;
      gap: 6px;
      color: #e2e8f0;
      font-weight: 500;
    }
    .jm-pin-input-wrap {
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .jm-pin-input {
      width: 80px;
      padding: 4px 8px;
      background: #0f172a;
      border: 1px solid #475569;
      border-radius: 6px;
      color: #f8fafc;
      font-size: 13px;
      font-weight: 600;
      text-align: center;
    }
    .jm-pin-btn {
      padding: 4px 10px;
      background: #2563eb;
      color: #fff;
      border: none;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }
    .jm-pin-btn:hover {
      background: #1d4ed8;
    }
    .jm-controls {
      padding: 12px 20px 8px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      border-bottom: 1px solid #1e293b;
    }
    .jm-filter-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .jm-discount-chips {
      display: flex;
      align-items: center;
      gap: 6px;
      overflow-x: auto;
      padding-bottom: 2px;
      scrollbar-width: none;
    }
    .jm-chip-label {
      font-size: 11px;
      font-weight: 600;
      color: #94a3b8;
      margin-right: 2px;
      white-space: nowrap;
    }
    .jm-chip {
      padding: 4px 10px;
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 16px;
      color: #cbd5e1;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.15s;
    }
    .jm-chip.active {
      background: #10b981;
      border-color: #10b981;
      color: #022c22;
      font-weight: 700;
    }
    .jm-smart-btn {
      padding: 4px 10px;
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 16px;
      color: #94a3b8;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.15s;
    }
    .jm-smart-btn.active {
      background: rgba(16, 185, 129, 0.2);
      border-color: #10b981;
      color: #10b981;
    }
    .jm-category-chips {
      display: flex;
      gap: 6px;
      overflow-x: auto;
      padding-bottom: 4px;
      scrollbar-width: thin;
    }
    .jm-cat-btn {
      padding: 6px 12px;
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 8px;
      color: #cbd5e1;
      font-size: 12px;
      font-weight: 500;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.15s;
    }
    .jm-cat-btn.active {
      background: #3b82f6;
      border-color: #3b82f6;
      color: #fff;
      font-weight: 600;
    }
    .jm-search-box {
      width: 100%;
      padding: 8px 12px;
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 8px;
      color: #f8fafc;
      font-size: 13px;
      outline: none;
    }
    .jm-search-box:focus {
      border-color: #3b82f6;
    }
    .jm-products-list {
      flex: 1;
      overflow-y: auto;
      padding: 16px 20px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .jm-product-card {
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 12px;
      padding: 12px;
      display: flex;
      gap: 14px;
      align-items: center;
      transition: transform 0.15s, border-color 0.15s;
      text-decoration: none;
      color: inherit;
    }
    .jm-product-card:hover {
      transform: translateY(-2px);
      border-color: #475569;
    }
    .jm-product-img {
      width: 76px;
      height: 76px;
      object-fit: contain;
      background: #fff;
      border-radius: 8px;
      padding: 4px;
      flex-shrink: 0;
    }
    .jm-product-details {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .jm-product-brand {
      font-size: 11px;
      font-weight: 600;
      color: #94a3b8;
      text-transform: uppercase;
      letter-spacing: 0.4px;
    }
    .jm-product-name {
      font-size: 13px;
      font-weight: 600;
      color: #f8fafc;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .jm-product-qty {
      font-size: 11px;
      color: #cbd5e1;
    }
    .jm-price-row {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-top: 4px;
    }
    .jm-price-eff {
      font-size: 16px;
      font-weight: 700;
      color: #10b981;
    }
    .jm-price-mrp {
      font-size: 12px;
      color: #94a3b8;
      text-decoration: line-through;
    }
    .jm-badge-disc {
      padding: 2px 7px;
      background: #dc2626;
      color: #fff;
      font-size: 11px;
      font-weight: 700;
      border-radius: 6px;
    }
    .jm-empty-state {
      text-align: center;
      padding: 40px 20px;
      color: #94a3b8;
    }
    .jm-empty-icon {
      font-size: 36px;
      margin-bottom: 8px;
    }
    .jm-spinner {
      width: 28px;
      height: 28px;
      border: 3px solid #334155;
      border-top-color: #10b981;
      border-radius: 50%;
      animation: jm-spin 0.8s linear infinite;
      margin: 40px auto;
    }
    @keyframes jm-spin {
      to { transform: rotate(360deg); }
    }
    .jm-load-more-btn {
      width: 100%;
      padding: 12px;
      margin-top: 6px;
      background: #1e293b;
      border: 1px solid #3b82f6;
      color: #38bdf8;
      border-radius: 8px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      transition: background 0.15s;
    }
    .jm-load-more-btn:hover {
      background: #2563eb;
      color: #ffffff;
    }
    .jm-footer {
      padding: 12px 20px;
      background: #1e293b;
      border-top: 1px solid #334155;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 11px;
      color: #94a3b8;
    }
    .jm-footer a {
      color: #38bdf8;
      text-decoration: none;
    }
  `;
  document.head.appendChild(styleEl);

  // --- Create Persistent Drawer Container ---
  const drawer = document.createElement('div');
  drawer.id = 'jm-deals-drawer';
  document.body.appendChild(drawer);

  // --- API Services ---
  async function resolveLogistics(pincode) {
    try {
      const res = await fetch(`https://www.jiomart.com/api/service/application/logistics/v1.0/pincode/${pincode}`, {
        headers: {
          'accept': 'application/json, text/plain, */*',
          'authorization': AUTH_BEARER,
          'x-currency-code': 'INR'
        }
      });
      const data = await res.json();
      if (data && data.data && data.data[0]) {
        const item = data.data[0];
        const coords = item.lat_long?.coordinates || [77.6226, 13.036];
        let city = 'Bengaluru', stateName = 'Karnataka';
        for (const p of item.parents || []) {
          if (p.sub_type === 'city') city = p.name;
          if (p.sub_type === 'state') stateName = p.name;
        }
        return {
          pincode,
          longitude: coords[0],
          latitude: coords[1],
          city,
          state: stateName
        };
      }
    } catch (e) {
      console.warn('[JioMart Deals] Logistics error:', e);
    }
    return { pincode, longitude: 77.6226, latitude: 13.036, city: 'Bengaluru', state: 'Karnataka' };
  }

  async function fetchDeliveryPromise(loc) {
    try {
      const res = await fetch('https://www.jiomart.com/api/service/application/logistics/v1.0/delivery-promise', {
        headers: {
          'accept': 'application/json, text/plain, */*',
          'authorization': AUTH_BEARER,
          'x-currency-code': 'INR',
          'x-geolocation': JSON.stringify({ latitude: String(loc.latitude), longitude: String(loc.longitude) }),
          'x-location-detail': JSON.stringify({
            country: 'INDIA', country_iso_code: 'IN',
            city: loc.city, pincode: loc.pincode, state: loc.state
          })
        }
      });
      const data = await res.json();
      const storeIds = data?.query_params?.store_ids || [];
      const polygonIds = [];
      for (const it of data?.items || []) {
        for (const jp of it.journey_wise_promise || []) {
          const poly = jp.meta?.polygon_id;
          if (poly && !polygonIds.includes(poly)) polygonIds.push(poly);
        }
      }
      return { storeIds, polygonIds };
    } catch (e) {
      console.warn('[JioMart Deals] Delivery promise error:', e);
      return { storeIds: [], polygonIds: [] };
    }
  }

  async function fetchDeals(startPage = 1, endPage = INITIAL_END_PAGE, append = false) {
    const seq = ++state.fetchSeq;
    if (append) {
      state.loadingMore = true;
    } else {
      state.loading = true;
      state.errorMsg = '';
      state.currentPage = endPage;
    }
    renderList();

    try {
      if (!state.deliveryInfo) {
        const loc = await resolveLogistics(state.pincode);
        if (seq !== state.fetchSeq) return;
        state.city = loc.city;
        state.stateName = loc.state;
        state.deliveryInfo = await fetchDeliveryPromise(loc);
        if (seq !== state.fetchSeq) return;
        state.locCoords = loc;
      }

      const loc = state.locCoords || { latitude: 13.036, longitude: 77.6226, city: state.city, state: state.stateName, pincode: state.pincode };
      const delivery = state.deliveryInfo;

      const storeFilter = (delivery.storeIds || []).slice(0, 10).join('||');
      const dept = state.selectedCategory === 'electronics' ? 'electronics' : 'groceries';
      state.currentDepartment = dept;

      const fParts = [`department:${dept}`];
      if (storeFilter && dept === 'groceries') {
        fParts.push('journey:quickcommerce');
        fParts.push(`store_ids:${storeFilter}`);
      }

      const newFetched = [];
      let lastError = '';
      for (let p = startPage; p <= endPage; p++) {
        // Note: JioMart Vertex API currently caps responses at ~12 items/page regardless of page_size.
        const params = new URLSearchParams({
          f: fParts.join(':::'),
          page_id: '*',
          page_size: '50',
          sort_on: 'discount_dsc',
          page_no: String(p),
          page_type: 'number'
        });

        const res = await fetch(`https://www.jiomart.com/ext/vertex/application/api/v1.0/products?${params.toString()}`, {
          headers: {
            'accept': 'application/json, text/plain, */*',
            'authorization': AUTH_BEARER,
            'x-currency-code': 'INR',
            'x-geolocation': JSON.stringify({
              latitude: String(loc.latitude),
              longitude: String(loc.longitude),
              polygon_ids: delivery.polygonIds || []
            }),
            'x-location-detail': JSON.stringify({
              country: 'INDIA', country_iso_code: 'IN',
              city: loc.city, pincode: loc.pincode, state: loc.state
            })
          }
        });

        if (seq !== state.fetchSeq) return;
        if (!res.ok) {
          lastError = `JioMart API returned HTTP ${res.status} on page ${p}.`;
          break;
        }
        const data = await res.json();
        if (seq !== state.fetchSeq) return;
        const items = data?.items || [];
        if (!items.length) break;

        for (const it of items) {
          const effectivePrice = it.price?.effective?.max ?? it.price?.marked?.max ?? 0;
          const markedPrice = it.price?.marked?.max ?? effectivePrice;
          const discountPct = (markedPrice > 0) ? Math.round(((markedPrice - effectivePrice) / markedPrice) * 100) : 0;
          const savings = Math.max(0, markedPrice - effectivePrice);

          const sellable = it.sellable ?? true;
          const instockSizes = it.instock_variants?.sizes;
          const inStock = sellable && Array.isArray(instockSizes) && instockSizes.length > 0;

          // Default stock filter: skip out of stock items
          if (!inStock) continue;

          const image = it.medias?.[0]?.url || 'https://www.jiomart.com/assets/version1717658742/smartweb/images/jiomart-default-product.svg';
          const brand = (typeof it.brand === 'object' ? it.brand?.name : it.brand_name) || 'JioMart';
          const name = it.name || 'Product';
          const slug = it.slug || '';
          const productUrl = slug ? `https://www.jiomart.com/product/${slug}` : '#';

          // Hierarchy slugs
          const hierarchy = it.hierarchy || {};
          const l1Slug = hierarchy.l1_category?.slug || '';
          const l2Slug = hierarchy.l2_category?.slug || '';
          const l3Slug = hierarchy.l3_category?.slug || '';
          const deptSlug = (hierarchy.department?.slug || it.department || dept || '').toLowerCase();

          // Quantity
          const qtyVal = it['net-quantity-value'] || it.net_quantity || '';
          const qtyUnit = it['net-quantity-unit'] || '';
          const quantity = qtyVal ? `${qtyVal} ${qtyUnit}`.trim() : '';

          newFetched.push({
            uid: String(it.uid || productUrl || name),
            name,
            brand,
            effectivePrice,
            markedPrice,
            discountPct,
            savings,
            inStock,
            quantity,
            image,
            url: productUrl,
            l1Slug,
            l2Slug,
            l3Slug,
            deptSlug,
            rawCategories: (it.categories || []).map(c => c.name || '')
          });
        }

        if (!data?.page?.has_next) break;
      }

      if (seq !== state.fetchSeq) return;
      state.errorMsg = lastError;

      if (append) {
        const seen = new Set(state.products.map(p => String(p.uid)));
        for (const item of newFetched) {
          const id = String(item.uid);
          if (!seen.has(id)) {
            seen.add(id);
            state.products.push(item);
          }
        }
        state.currentPage = endPage;
      } else {
        const seen = new Set();
        state.products = newFetched.filter(item => {
          const id = String(item.uid);
          if (seen.has(id)) return false;
          seen.add(id);
          return true;
        });
      }
    } catch (err) {
      if (seq !== state.fetchSeq) return;
      console.error('[JioMart Deals] Fetch error:', err);
      state.errorMsg = `Could not reach JioMart API (${err?.message || 'network error'}).`;
    } finally {
      if (seq === state.fetchSeq) {
        state.loading = false;
        state.loadingMore = false;
        renderList();
      }
    }
  }

  // --- Deterministic Category Classification (matches bot deal_differ.py) ---
  function classifyCategoryId(p) {
    const l1 = (p.l1Slug || '').toLowerCase();
    const l2 = (p.l2Slug || '').toLowerCase();
    const l3 = (p.l3Slug || '').toLowerCase();
    const dept = (p.deptSlug || '').toLowerCase();

    const poojaCat = CATEGORIES.find(c => c.id === 'pooja');
    if (
      l1 === 'school-office-stationery' ||
      (poojaCat.l2Slugs && poojaCat.l2Slugs.includes(l2)) ||
      (poojaCat.l3Slugs && poojaCat.l3Slugs.includes(l3))
    ) {
      return 'pooja';
    }
    if (['personal-care', 'beauty', 'mom-baby-care'].includes(l1)) {
      return 'personal';
    }
    if (l1 === 'cooking-essentials' && l2 !== 'dry-fruits-nuts') {
      return 'staples';
    }
    if (['biscuits-drinks-packaged-foods', 'fresh-l1'].includes(l1) || l2 === 'dry-fruits-nuts') {
      return 'snacks';
    }
    const kitchenL1 = new Set(['home', 'kitchenware-l1', 'tableware-l1', 'disposables']);
    const kitchenL2 = new Set([
      'dishwash', 'dining', 'food-wrapping-essentials', 'detergents-cleaners',
      'home-hygiene', 'cups-mugs-and-more-l2', 'gas-stove', 'fresheners-repellents',
      'plates-cutlery', 'pots-pans', 'cutlery', 'home-cleaning-tools',
      'containers-and-storage-l2', 'tissues-napkins', 'barware-l2',
      'flask-bottle-tiffin-boxes', 'basic-electricals', 'cutting-chopping',
      'kitchen-tools', 'home-needs', 'furnishing-personal-wear', 'furniture'
    ]);
    if (kitchenL1.has(l1) || kitchenL2.has(l2)) {
      return 'kitchen';
    }
    const elecCat = CATEGORIES.find(c => c.id === 'electronics');
    if (
      dept === 'electronics' ||
      (elecCat.l1Slugs && elecCat.l1Slugs.includes(l1)) ||
      (elecCat.l2Slugs && elecCat.l2Slugs.includes(l2))
    ) {
      return 'electronics';
    }

    // Fallback keyword regex check (Pooja first)
    const text = `${p.name} ${p.brand} ${(p.rawCategories || []).join(' ')} ${l1} ${l2} ${l3}`.toLowerCase();
    for (const catId of ['pooja', 'staples', 'snacks', 'kitchen', 'personal', 'electronics']) {
      const cat = CATEGORIES.find(c => c.id === catId);
      if (cat?.regexes?.some(rx => rx.test(text))) return catId;
    }
    return 'pooja';
  }

  // --- Filtering Logic ---
  function getFilteredProducts() {
    let list = state.products.filter(p => p.discountPct >= state.minDiscount);

    // Apply Smart Brand & Keyword Discount Cap Engine when enabled
    if (state.smartFilter) {
      list = list.filter(p => passesSmartCap(p, state.minDiscount));
    }

    // Filter by deterministic Category bucket
    if (state.selectedCategory !== 'all') {
      list = list.filter(p => classifyCategoryId(p) === state.selectedCategory);
    }

    // Filter by Search Query
    if (state.searchQuery.trim()) {
      const q = state.searchQuery.toLowerCase().trim();
      list = list.filter(p => `${p.name} ${p.brand}`.toLowerCase().includes(q));
    }

    // Sort by highest discount descending
    return list.sort((a, b) => b.discountPct - a.discountPct);
  }

  // --- Initial Static Shell Render ---
  function renderShell() {
    drawer.innerHTML = `
      <!-- Header -->
      <div class="jm-header">
        <div class="jm-title-wrap">
          <span class="jm-logo">⚡</span>
          <div>
            <div class="jm-title">JioMart Deals Hunter</div>
            <div class="jm-subtitle" id="jm-deal-count">Loading deals...</div>
          </div>
        </div>
        <button class="jm-close-btn" id="jm-close-btn" title="Close (Esc)">✕</button>
      </div>

      <!-- Location Bar -->
      <div class="jm-location-bar">
        <div class="jm-location-info">
          <span>📍</span>
          <span id="jm-loc-label">${escapeHtml(state.city)} (${escapeHtml(state.pincode)})</span>
        </div>
        <div class="jm-pin-input-wrap">
          <input type="text" id="jm-pin-input" class="jm-pin-input" value="${escapeHtml(state.pincode)}" maxlength="6" placeholder="PIN" />
          <button id="jm-pin-save" class="jm-pin-btn">Update</button>
        </div>
      </div>

      <!-- Controls Bar -->
      <div class="jm-controls">
        <div class="jm-filter-row">
          <!-- Discount Threshold Chips -->
          <div class="jm-discount-chips">
            <span class="jm-chip-label">Min Off:</span>
            ${[50, 60, 70, 75, 80, 85].map(d => `
              <button class="jm-chip ${state.minDiscount === d ? 'active' : ''}" data-disc="${d}">${d}%</button>
            `).join('')}
          </div>

          <!-- Smart Filter Toggle Button -->
          <button class="jm-smart-btn ${state.smartFilter ? 'active' : ''}" id="jm-smart-btn" title="Filter inflated festive, novelty & generic home items">
            ${state.smartFilter ? '🛡️ Smart Filter (Hide Inflated)' : '🛡️ Smart Filter (OFF)'}
          </button>
        </div>

        <!-- Category Selector -->
        <div class="jm-category-chips">
          ${CATEGORIES.map(c => `
            <button class="jm-cat-btn ${state.selectedCategory === c.id ? 'active' : ''}" data-cat="${c.id}">${c.name}</button>
          `).join('')}
        </div>

        <!-- Search Box (Persistent DOM, never destroyed) -->
        <input type="text" id="jm-search-input" class="jm-search-box" placeholder="🔍 Search deal title or brand..." value="${escapeHtml(state.searchQuery)}" />
      </div>

      <!-- Products Feed Container -->
      <div class="jm-products-list" id="jm-products-list"></div>

      <!-- Footer -->
      <div class="jm-footer">
        <span id="jm-footer-count">Showing 0 deals</span>
        <button id="jm-refresh-btn" style="background:transparent; border:none; color:#38bdf8; font-size:12px; cursor:pointer; font-weight:600;">🔄 Refresh Deals</button>
      </div>
    `;

    // --- Attach Shell Event Listeners ---
    document.getElementById('jm-close-btn').onclick = () => {
      drawer.style.display = 'none';
    };

    function savePin() {
      const input = document.getElementById('jm-pin-input').value.trim();
      if (/^\d{6}$/.test(input)) {
        state.pincode = input;
        localStorage.setItem('__jm_deals_pin', input);
        state.deliveryInfo = null;
        fetchDeals(1, INITIAL_END_PAGE);
      } else {
        alert('Please enter a valid 6-digit Indian PIN code.');
      }
    }

    document.getElementById('jm-pin-save').onclick = savePin;
    document.getElementById('jm-pin-input').onkeydown = (e) => {
      if (e.key === 'Enter') savePin();
    };

    // Discount Chips
    document.querySelectorAll('.jm-chip').forEach(btn => {
      btn.onclick = () => {
        document.querySelectorAll('.jm-chip').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        state.minDiscount = parseInt(btn.getAttribute('data-disc'), 10);
        renderList();
      };
    });

    // Smart Filter Toggle
    const smartBtn = document.getElementById('jm-smart-btn');
    smartBtn.onclick = () => {
      state.smartFilter = !state.smartFilter;
      smartBtn.classList.toggle('active', state.smartFilter);
      smartBtn.innerText = state.smartFilter ? '🛡️ Smart Filter (Hide Inflated)' : '🛡️ Smart Filter (OFF)';
      renderList();
    };

    // Category Buttons
    document.querySelectorAll('.jm-cat-btn').forEach(btn => {
      btn.onclick = () => {
        document.querySelectorAll('.jm-cat-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        state.selectedCategory = btn.getAttribute('data-cat');
        // If electronics is selected and wasn't fetched yet, trigger fresh fetch
        if (state.selectedCategory === 'electronics' && state.currentDepartment !== 'electronics') {
          fetchDeals(1, INITIAL_END_PAGE);
        } else if (state.selectedCategory !== 'electronics' && state.currentDepartment === 'electronics') {
          fetchDeals(1, INITIAL_END_PAGE);
        } else {
          renderList();
        }
      };
    });

    // Real-Time Search Input (Non-destructive, keeps focus)
    const searchInput = document.getElementById('jm-search-input');
    searchInput.oninput = (e) => {
      state.searchQuery = e.target.value;
      renderList();
    };

    // Refresh Button
    document.getElementById('jm-refresh-btn').onclick = () => {
      fetchDeals(1, INITIAL_END_PAGE);
    };
  }

  // --- Dynamic Products List Render ---
  function renderList() {
    const listEl = document.getElementById('jm-products-list');
    if (!listEl) return;

    // Update location label
    const locLabel = document.getElementById('jm-loc-label');
    if (locLabel) locLabel.innerText = `${state.city} (${state.pincode})`;

    if (state.loading) {
      listEl.innerHTML = `
        <div class="jm-spinner"></div>
        <div style="text-align:center; color:#94a3b8; font-size:13px;">Scanning JioMart deals for PIN ${escapeHtml(state.pincode)}...</div>
      `;
      return;
    }

    const filtered = getFilteredProducts();

    // Update counts
    const countEl = document.getElementById('jm-deal-count');
    if (countEl) countEl.innerText = `${state.products.length} items scanned (Pages 1–${state.currentPage})`;

    const footerCountEl = document.getElementById('jm-footer-count');
    if (footerCountEl) footerCountEl.innerText = `Showing ${filtered.length} deals`;

    const errorBannerHtml = state.errorMsg
      ? `<div style="background:rgba(239,68,68,0.15); border:1px solid #ef4444; color:#fca5a5; padding:10px 12px; border-radius:8px; font-size:12px;">⚠️ ${escapeHtml(state.errorMsg)}</div>`
      : '';

    if (filtered.length === 0) {
      if (state.errorMsg && state.products.length === 0) {
        listEl.innerHTML = `
          ${errorBannerHtml}
          <div class="jm-empty-state">
            <div class="jm-empty-icon">⚠️</div>
            <div style="font-weight:600; color:#f8fafc; margin-bottom:4px;">Failed to load deals</div>
            <div style="font-size:12px;">Please click <b>🔄 Refresh Deals</b> below to retry.</div>
          </div>
        `;
        return;
      }
      listEl.innerHTML = `
        ${errorBannerHtml}
        <div class="jm-empty-state">
          <div class="jm-empty-icon">🔍</div>
          <div style="font-weight:600; color:#f8fafc; margin-bottom:4px;">No matching deals found</div>
          <div style="font-size:12px;">Try selecting "🔥 All Deals", loading more pages, turning off "🛡️ Smart Filter", or lowering the discount threshold.</div>
        </div>
        <button id="jm-load-more-btn" class="jm-load-more-btn">
          ${state.loadingMore ? '⏳ Loading next 5 pages...' : '⏩ Load Next 5 Pages'}
        </button>
      `;
      const emptyMoreBtn = document.getElementById('jm-load-more-btn');
      if (emptyMoreBtn && !state.loadingMore) {
        emptyMoreBtn.onclick = () => {
          fetchDeals(state.currentPage + 1, state.currentPage + 5, true);
        };
      }
      return;
    }

    const cardsHtml = filtered.map(p => {
      const rawName = (p.name || 'Product').trim();
      const rawBrand = (p.brand || '').trim();
      let brandLine = '';
      if (rawBrand && rawBrand.toLowerCase() !== 'jiomart' && !rawName.toLowerCase().startsWith(rawBrand.toLowerCase())) {
        brandLine = `<span class="jm-product-brand">${escapeHtml(rawBrand)}</span>`;
      }
      const qtyLine = p.quantity ? `<span class="jm-product-qty">📦 ${escapeHtml(p.quantity)}</span>` : '';

      return `
        <a class="jm-product-card" href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer">
          <img class="jm-product-img" src="${escapeHtml(p.image)}" alt="${escapeHtml(p.name)}" loading="lazy" />
          <div class="jm-product-details">
            ${brandLine}
            <div class="jm-product-name" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</div>
            ${qtyLine}
            <div class="jm-price-row">
              <span class="jm-price-eff">₹${p.effectivePrice.toLocaleString('en-IN')}</span>
              <span class="jm-price-mrp">₹${p.markedPrice.toLocaleString('en-IN')}</span>
              <span class="jm-badge-disc">${p.discountPct}% OFF</span>
            </div>
          </div>
        </a>
      `;
    }).join('');

    const loadMoreHtml = `
      <button id="jm-load-more-btn" class="jm-load-more-btn">
        ${state.loadingMore ? '⏳ Loading next 5 pages...' : '⏩ Load Next 5 Pages'}
      </button>
    `;

    listEl.innerHTML = errorBannerHtml + cardsHtml + loadMoreHtml;

    // Attach Load More button
    const loadMoreBtn = document.getElementById('jm-load-more-btn');
    if (loadMoreBtn && !state.loadingMore) {
      loadMoreBtn.onclick = () => {
        const nextStart = state.currentPage + 1;
        const nextEnd = state.currentPage + 5;
        fetchDeals(nextStart, nextEnd, true);
      };
    }
  }

  // Keyboard shortcut: Esc to close
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && drawer.style.display !== 'none') {
      drawer.style.display = 'none';
    }
  });

  // Render initial static shell and fetch initial pages (Vertex caps ~12 items/page)
  renderShell();
  fetchDeals(1, INITIAL_END_PAGE);
})();
