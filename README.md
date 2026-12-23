# ⚡ JioMart Fast Ad-Free Deals & Interactive Telegram Bot

A high-performance, ad-free JioMart deal engine and interactive Telegram Bot. It queries JioMart's internal Vertex APIs directly, automatically resolves Quick Commerce delivery routing in real-time, supports **dynamic per-user location onboarding**, **clean compact deal formatting**, **live search**, and a **Smart Brand & Keyword Discount Cap Engine**.

---

## 🌟 Key Features

1. **📱 Interactive Multi-User Bot**:
   - Any user can start the bot (`/start`) and enter their 6-digit PIN code (e.g. `560045` or `/pincode 560045`).
   - All deals are personalized to their local store delivery routing.

2. **🧠 Smart Brand & Keyword Discount Cap Engine**:
   - Replaces crude category hiding with intelligent discount thresholds:
     - **Rule A (90% OFF or price &le; ₹15)**: Caps inflated festive, pooja, torans, Rakhis, LED string lights, toys, dolls, bedding, doormats, backpacks, and novelty gadget brands (*Pan Aroma, Shubhkart, Safari, Hammer, Nu Republic, itoys, etc.*). Staple keywords (`haldi`, `chawal`, `thali`) are excluded and priority home brands are exempt from Rule A keyword caps.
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

6. **⏰ Two-Tier Scheduled Broadcasts (`bot.py`)**:
   - **12:02 AM IST (Daily Master Digest)**: Sends top eligible deals for each user's threshold and stamps only delivered deals.
   - **Hourly Radar (:02 past every hour IST)**: Runs 24 times daily to detect fresh price drops, restocks, or new deals (silent if no deals changed; 7-day anti-repeat cooldown).
   - *(When using the standalone laptop notifier `telegram_notifier.py --dedup`, it runs the same 7-day cooldown and silently skips unchanged deals; pass `--daily-digest` when you want a full digest.)*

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
- **Smart Brand & Keyword Cap Engine**: Built-in 90% / 85% / 80% discount cap logic matching the bot (with `haldi`/`chawal`/`thali` removed from Rule A and priority home brands exempt from Rule A keywords).
- **Deterministic Category Tabs**: Matches `deal_differ.py` precedence — Pooja/Festive items stay under `Pooja & Festive`, dry fruits route to `Snacks & Dry Fruits` (no duplication in `Atta, Rice & Oil`), and live Electronics slugs (`wearables-smart-tech-l1`, `tv-home-entertainment`, `audio-smart-home-l1`, `smart-watches`) classify properly under `Electronics`.
- **🛡️ Smart Filter Toggle**: One-click chip in controls to toggle raw vs. smart-filtered results.
- **Discount Threshold Chips**: Configurable `[50%, 60%, 70%, 75%, 80%, 85%]` chips (default 60%).
- **Non-Destructive Live Search**: Search input never loses focus or selection during keystrokes.
- **⏩ Load Next 5 Pages**: Scans 6 pages initially (~72 items due to JioMart's ~12 items/page API cap) and loads 5 more pages per click — even when the current filter shows 0 results. Includes UID deduplication, stale-request cancellation, and a visible API error banner.
- **Auto-Location Detection**: Reads location from JioMart's `app_location_details` cookie, localStorage, or header DOM.

> Note: Keep [`bookmarklet/jiomart_deals.js`](bookmarklet/jiomart_deals.js) and [`jiomart_deals.js`](jiomart_deals.js) in sync — jsDelivr serves `bookmarklet/jiomart_deals.js` from `@main` (edge cache can take up to 12 hours to refresh after a push).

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

JioMart runs behind **Akamai** and returns `HTTP 403 Access Denied` to non-India cloud datacenter IPs (including Render Free), while responding `HTTP 200` from an Indian home IP. Running [`telegram_notifier.py`](telegram_notifier.py) on your laptop avoids Akamai blocks at zero cost.

### 1. Configure `.env`
Copy [`.env.example`](.env.example) to `.env` and fill in:

```env
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_CHAT_ID=your_telegram_user_id
JIOMART_PINCODE=560045
```

### 2. Test Locally
```powershell
# Preview formatted deals without sending or modifying jiomart_bot.db
python telegram_notifier.py --dedup --max-pages 6 --dry-run

# Send real deduplicated deals and append output to notifier.log
python telegram_notifier.py --dedup --log-file notifier.log
```

Useful flags:
- `--dedup` — Skips unchanged deals already alerted in the last 7 days (stored in `jiomart_bot.db` next to the script); exits silently if nothing new matches. Stamps deals only after Telegram accepts them.
- `--daily-digest` — Sends top deals regardless of the 7-day cooldown.
- `--min-discount 60` / `--limit 20` / `--max-pages 15` / `--dept groceries`
- `--log-file <path>` — Appends timestamped logs (recommended with `pythonw.exe`).

### 3. Schedule Hourly on Windows (Task Scheduler)
Run in PowerShell (adjust paths if your repo folder or Python path differs):

```powershell
$repo = "d:\Projects\Jiomart"
$pyw  = Join-Path (Split-Path (Get-Command python).Source) "pythonw.exe"
$action   = New-ScheduledTaskAction -Execute $pyw -Argument "$repo\telegram_notifier.py --dedup --log-file $repo\notifier.log" -WorkingDirectory $repo
$now      = Get-Date
$startAt  = Get-Date -Hour $now.Hour -Minute 2 -Second 0
if ($startAt -le $now) { $startAt = $startAt.AddHours(1) }
$trigger  = New-ScheduledTaskTrigger -Once -At $startAt -RepetitionInterval (New-TimeSpan -Hours 1)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "JioMartDealsNotifier" -Action $action -Trigger $trigger -Settings $settings -Description "Hourly JioMart deals Telegram notifier (India IP, deduplicated via SQLite)" -Force
```

Manage the task:
```powershell
Get-ScheduledTaskInfo -TaskName "JioMartDealsNotifier"   # Next / last run time
Start-ScheduledTask -TaskName "JioMartDealsNotifier"     # Trigger immediately
Get-Content d:\Projects\Jiomart\notifier.log -Tail 40    # View recent logs
Unregister-ScheduledTask -TaskName "JioMartDealsNotifier" -Confirm:$false
```

- Runs silently in the background via `pythonw.exe` (no console popup).
- Only fires when your laptop is awake (`StartWhenAvailable` catches up after wake/boot).
- To use the **interactive Telegram commands** (`/deals`, `/search`, `/categories`) locally instead, run `python bot.py` — **suspend any cloud Render instance first** to avoid Telegram `409 Conflict` errors between two pollers.

---

## 🚀 Cloud Deployment (Render — Blocked by Akamai 403)

> **Important:** Render Free's non-India datacenter IPs receive `HTTP 403 Access Denied` from JioMart's Akamai WAF on `/api/service/application/logistics/v1.0/pincode/...`. Suspend your Render service and disable `cron-job.org` unless you host from an IP that JioMart allows.

For reference (if deploying to an allowed host or using [`render.yaml`](render.yaml)):
- Build Command: `pip install -r requirements.txt`
- Start Command: `python bot.py` *(stdout is line-buffered in `bot.py`; `render.yaml` also sets `PYTHONUNBUFFERED=1`)*
- Health Check Path: `/health` *(returns a lean 2-byte `OK` and increments `/status` keep-alive pings)*
- Environment Variables: `TELEGRAM_BOT_TOKEN`, plus `SEED_USER_ID`, `SEED_PINCODE`, and optional `SEED_MIN_DISCOUNT` / `SEED_CITY` / `SEED_STATE` / `SEED_FIRST_NAME` so ephemeral restarts re-seed your subscription automatically.
- Keep-Alive (`cron-job.org`): `https://your-app.onrender.com/health` with schedule `*/10 * * * *` (or `2,12,22,32,42,52 * * * *` to align with `:02` hourly radar), 30s timeout.

*(Note: `telegram_notifier.py` only calls `sendMessage` and never polls `getUpdates`, though suspending Render is still recommended to avoid wasting free-tier hours.)*

---

## 📄 License
MIT License. Free for personal and non-commercial use.
