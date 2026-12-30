# KirraDeploy — Build SOP Checklist

Rasel standard (30 Dec 2026): follow the SOP by default on every
build, without him pointing it out each time. Audit every tab
before reporting ready. Screenshot each main tab into
`docs/screenshots/` (headless Chromium, local service).

- [x] Top first row = main menu, sticky, active tab highlighted
- [x] Left column = submenu of selected page only (starred main
      first, relevant sections, click scrolls), sticky with
      independent scroll — page scroll never moves it
- [x] Floating dock: Menu / Action (error count) / Top
- [x] Bottom task bar with live job progress bar %/stage
- [x] Visual everywhere like KirraNAS Storage: cards, gauges,
      donut + partition bars, badges/chips — no plain lists
- [x] Favicon + title + small header icon/version → Help→About
      (version, repo/org, releases, changelog, issues, credit
      Rasel Mahmud founder, Ashi + Arizrah developers, MIT,
      KirraSyncAU@gmail.com, copy system info no secrets)
- [x] Log Viewer graphics: gauges, recent-event chart, action
      chips, healthy bar, plain-English journal, filter
- [x] Beginner guide box on every tab; Advanced mode toggle
- [x] Drag-drop where it helps (disks, files, ISOs, images)
- [x] Mobile: top menu + submenu swipeable chips, no drag layout
- [x] Loading skeleton/progress instant, API timeout 12s, Retry
      card — never infinite Loading
- [x] Agent token panel standard: Agent URL filled, use-existing
      warning, Generate NEW warning, copy/hide auto-hide 60s,
      each app mints its own token
- [x] Progress %/speed/ETA/log on every long job
- [x] Destructive actions: typed ERASE + serial, refusals for
      system/pool/mounted/source=destination
- [x] Screenshots in docs/screenshots/, small icon/header in
      docs (no big logo hero), standard install pattern
      (native/Docker/LXC/ISO/Windows EXE-MSI, wizard, token,
      update/uninstall keep/remove data)
- [x] Tests: SOP markers + page JS syntax in test suite

## Screenshots
- [x] 24 screenshots: every tab + Pre-Install/OEM sections + mobile in `docs/screenshots/` (headless Chromium, local temp-data instance, no secrets), each embedded in [HELP.md](HELP.md)
![Dashboard](screenshots/01-dashboard.png)

## 0.5.0 additions
- [x] Windows customisation left-submenu sections in Pre-Install AND OEM
      Builder (click scrolls): 🧹 Debloat · 🔒 Privacy/AI · ⚡ Optimize
      (Performance/Power/Update) · 🎨 Customize (Theme/Taskbar/Start/
      Explorer/Wallpaper-Lock-Logon) · 🌏 Region/Locale · 👤 Accounts/OOBE ·
      📦 Apps/WinGet · 🧩 Drivers · 🏷 Branding
- [x] Each section visual toggle cards, ★ Recommended pre-ticked,
      risk/reversible chips, sticky summary count bar, guide box
- [x] ISO source picker cards (server/NAS browse, This computer
      picker/upload drag-drop, network share, rclone/cloud, official
      download) + export destination picker (server browse, This computer
      save/download, network, rclone/cloud) with plan + progress + SHA-256
- [x] Tool cards honest ✅/❌ with purpose + install steps (7-Zip,
      xorriso/oscdimg-ADK, wimlib, DISM, rclone); never bundle ISO/ADK
- [x] Portable zip: tray + local service 127.0.0.1, config/data beside
      folder, no install, admin only when needed; Build-All EXE/MSI/
      portable auto tools + SHA256SUMS + no-ISO audit
- [x] Screenshots of new Debloat/Customize sections captured headless
      (see docs/HELP.md); dashboard/main refreshed from same capture

- [x] Login/setup SOP: password eye show/hide every field, confirm + strength, Essential Eight card, favicon, theme + fixed status colours, guide, Help→About, recovery/2FA (31 Dec 2026 audit)
- [x] Card/list view toggle in header — ▦ Cards default
      (Deploy Customize style), ☰ List compact, persisted
      per browser; every card section follows it
