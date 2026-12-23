# ⚡ JioMart Fast Ad-Free Deals & Interactive Telegram Bot

A high-performance, ad-free JioMart deal engine and interactive Telegram Bot. It queries JioMart's internal Vertex APIs directly, automatically resolves Quick Commerce delivery routing in real-time, supports **dynamic per-user location onboarding**, **clean compact deal formatting**, **live search**, and a **Smart Brand & Keyword Discount Cap Engine**.

---

## 🌟 Key Features

1. **📱 Interactive Multi-User Bot**:
   - Any user can start the bot (`/start`) and enter their 6-digit PIN code (e.g. `560045` or `/pincode 560045`).
   - All deals are personalized to their local store delivery routing.

2. **🧠 Smart Brand & Keyword Discount Cap Engine**:
   - Replaces crude category hiding with intelligent discount thresholds:
     - **Rule A (90% OFF or price &le; ₹15)**: Caps inflated festive, pooja, torans, Rakhis, LED string lights, toys, dolls, bedding, doormats, backpacks, and novelty gadget brands (*Pan Aroma, Shubhkart, Safari, Hammer, Nu Republic, itoys, etc.*).
     - **Rule B (85% OFF or price &le; ₹15)**: Caps private-label & generic plasticware/home items (*Home One, Joyo, Polyset, Ratan, Jayco, Scrubz, etc.*), while allowing high-quality priority home brands (*Prestige, Milton, Pigeon, Hawkins, Cello, Scotch-Brite, Borosil, Philips, etc.*) at the normal discount threshold.
     - **Rule C (80% OFF)**: Caps olive oil & pomace to prevent high-MRP inflated listings from cluttering deals.
     - **Default Rule**: Requires `discount_pct >= user_min_discount` (default 60%).
   - All categories flow seamlessly into main deals once they pass the smart caps!

3. **🧼 Clean, Compact Deal Formatting**:
   - Clean, uncluttered layout with direct **"Click here"** links.
   - Deduplicated brand titles (no `Pantene - Pantene Pro-V` or `Leonardo - Leonardo Olive Oil`).
   - Never splits product titles and price lines across messages.
   - Shows **only the `⏩ Next 10 Pages (/more)` button** below deals to keep messages tidy.

4. **📂 Instant Category Browsing (`/categories`)**:
   - Tap `/categories` to browse by dedicated categories:
     - 🌾 **Atta, Rice, Dal & Oil** *(Cooking oils, flours, grains, dals, spices, sugar, salt)*
     - 🥨 **Dry Fruits, Snacks & Dairy** *(Almonds, cashews, dates, biscuits, chocolates, tea/coffee)*
     - 🧼 **Kitchen, Cookware & Cleaning** *(Choppers, cookware, utensils, cleaners, storage)*
     - 🧴 **Personal Care, Bath & Beauty** *(Soaps, shampoos, face wash, oral care, skincare)*
     - 🎧 **Electronics & Gadgets** *(Headphones, watches, small appliances, cables)*
     - 🎁 **Pooja, Seasonal & General** *(Festive specials, Rakhis, pooja essentials)*

5. **⏩ 10-Page `/more` Pagination & Keyword Search**:
   - Scans 10 catalog pages per batch (note: JioMart's Vertex API currently caps responses at ~12 items/page, so each batch evaluates ~120 items).
   - Tap **"⏩ Next 10 Pages"** or type `/more` to advance across pages 11–20, 21–30, etc.
   - Search any keyword in real-time: `/search ghee`, `/search almond`, `/search chopper`.

6. **⏰ Two-Tier Scheduled Broadcasts**:
   - **12:02 AM IST (Daily Master Digest)**: Resets daily memory and broadcasts the full top categorized deals of the day.
   - **Hourly Radar (:02 past every hour IST)**: Runs 24 times daily to detect fresh price drops, restocks, or new deals (completely silent if no deals changed).

---

## 📱 Bot Commands & Shortcuts

| Command | Action |
| :--- | :--- |
| `/deals` | Top deals for your saved location (with `/more` button) |
| `/more` | Browse next 10 pages (Pages 11–20, 21–30...) |
| `/categories` | Show interactive category buttons |
| `/atta`, `/rice`, `/oil` | Filter for Atta, Rice, Dal & Oil deals |
| `/snacks`, `/dryfruits` | Filter for Dry Fruits, Snacks & Dairy deals |
| `/kitchen`, `/home` | Filter for Kitchen, Cookware & Cleaning deals |
| `/beauty`, `/personal` | Filter for Personal Care & Beauty deals |
| `/electronics` | Filter for Electronics & Gadgets |
| `/search <keyword>` | Search any product keyword (e.g. `/search almond`) |
| `/pincode <pin>` | Change delivery location (e.g. `/pincode 560045`) |
| `/mindiscount <pct>` | Filter by minimum discount (e.g. `/mindiscount 70`) |
| `/block <keyword>` | Block a custom keyword (e.g. `/block clock`) |
| `/unblock <keyword>` | Remove a keyword from your blocklist |
| `/blocked` | View your active blocked keywords |
| `/status` | View bot uptime, cron pings, next alert time & status |
| `/settings` | View current location, discount filter, and alert status |
| `/pause` / `/resume` | Mute or unmute scheduled alert notifications |

---

## ⚡ Browser Bookmarklet (One-Click Deals on JioMart)

A lightweight browser bookmarklet that runs directly on [jiomart.com](https://www.jiomart.com) and displays deals in an interactive slide-over drawer with instant category and search filters.

### Key Bookmarklet Features
- **Smart Brand & Keyword Cap Engine**: Built-in 90% / 85% / 80% discount cap logic matching the bot.
- **🛡️ Smart Filter Toggle**: One-click chip in controls to toggle raw vs. smart-filtered results.
- **Discount Threshold Chips**: Configurable `[50%, 60%, 70%, 75%, 80%, 85%]` chips (default 60%).
- **Non-Destructive Live Search**: Search input never loses focus or selection during keystrokes.
- **⏩ Load Next 5 Pages**: Seamless in-drawer pagination beyond page 6 (with UID deduplication and API error reporting).
- **Auto-Location Detection**: Reads location from JioMart's `app_location_details` cookie, localStorage, or header DOM.

### Desktop Installation (Chrome / Edge / Firefox / Safari / Brave)
1. Open [`index.html`](index.html) or visit the hosted landing page.
2. Drag and drop the **⚡ JioMart 60%+ Deals** button into your browser's Bookmarks Bar (`Ctrl + Shift + B` / `Cmd + Shift + B`).
3. Go to [jiomart.com](https://www.jiomart.com) and click the bookmark anytime!

### Mobile Installation (iOS Safari & Android Chrome)
1. Create a bookmark of any page in your mobile browser.
2. Edit the bookmark, rename it to `⚡ JioMart Deals`, and replace the URL with the loader code:
```javascript
javascript:(function(){var d=document,s=d.createElement('script');s.src='https://cdn.jsdelivr.net/gh/jairaj26/Jiomart-Quick@main/bookmarklet/jiomart_deals.js?t='+Date.now();d.body.appendChild(s);})();
```
3. Open [jiomart.com](https://www.jiomart.com), type `⚡ JioMart` in your browser address bar, and tap the bookmark!

---

## 🖥️ Recommended: Scheduled Laptop Run (India IP)

JioMart sits behind Akamai and returns `HTTP 403 Access Denied` to non-India cloud datacenter IPs (such as Render Free). Running `telegram_notifier.py` from your laptop in India avoids Akamai blocks with zero hosting cost:

```powershell
python telegram_notifier.py --dedup --log-file notifier.log
```

Set `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and `JIOMART_PINCODE` in `.env`, then schedule it via **Windows Task Scheduler** (use `pythonw.exe` for silent background runs).

## 🚀 Cloud Deployment (Render + cron-job.org — Note: Akamai 403)

> Note: Render Free's non-India datacenter IPs are blocked (`HTTP 403 Access Denied`) by JioMart's Akamai WAF. Use a laptop schedule or an India-allowed IP instead.

1. **Deploy on Render**:
   - Connect your GitHub repository as a **Free Web Service** (or use the included `render.yaml` Blueprint).
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `python bot.py`
   - Health Check Path: `/health`
   - Environment Variables:
     - `TELEGRAM_BOT_TOKEN = <your_token>`
     - `SEED_USER_ID = <your_telegram_user_id>` *(recommended on Render Free so restarts never lose your subscription)*
     - `SEED_PINCODE = <your_6_digit_pincode>` *(e.g. `560045`)*
     - Optional: `SEED_MIN_DISCOUNT = 60`, `SEED_CITY`, `SEED_STATE`

2. **Keep-Alive with cron-job.org**:
   - Create a free job on [cron-job.org](https://cron-job.org) that pings `https://your-app.onrender.com/health` every **10 minutes** (30s timeout).
   - Using `/health` sends a lean 2-byte `OK` response instead of the full HTML landing page, ensuring **zero cold starts** so hourly radar broadcasts run reliably 24/7.

---

## 📄 License
MIT License. Free for personal and non-commercial use.
