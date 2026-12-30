#!/usr/bin/env python3
"""KirraDeploy Windows customisation catalogue (Pre-Install + OEM Builder).

Left-submenu sections (Rasel 30 Dec 2026), each a visual card list of
toggles with recommended pre-ticked and a live summary count:
  Debloat · Privacy/AI            -> debloat.py
  Optimize (Performance/Power/Update) · Customize (Theme/Taskbar/Start/
  Explorer/Wallpaper-Lock-Logon)  -> this module
  Region/Locale · Accounts/OOBE · Apps/WinGet · Drivers · Branding
                                     -> profile/checklist fields in the UI
Applied at first logon/first boot and baked into a custom OEM ISO.
Builder mode never changes the current PC.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""

# The SOP left-submenu sections, in order, for Pre-Install and OEM tabs.
SECTIONS = [
    ("debloat", "🧹 Debloat"),
    ("privacy", "🔒 Privacy / AI"),
    ("optimize", "⚡ Optimize"),
    ("customize", "🎨 Customize"),
    ("region", "🌏 Region / Locale"),
    ("accounts", "👤 Accounts / OOBE"),
    ("apps", "📦 Apps / WinGet"),
    ("drivers", "🧩 Drivers"),
    ("branding", "🏷 Branding"),
]

# id -> (label, effect, section, recommended, risk, reversible, ps_lines)
_C = [
    # ---- Optimize: Performance -----------------------------------------
    ("perf-visual-effects", "Performance visual effects (less animation)",
     "Turns off window animations/transparency for a snappier feel on older PCs.",
     "optimize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' -Name VisualFXSetting -Value 2 -Type DWord -ErrorAction SilentlyContinue"]),
    ("perf-startup-delay", "No startup-app delay",
     "Removes the 10-second delay before startup apps launch at logon.",
     "optimize", True, "low", True,
     [r"New-Item -Force 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize' | Out-Null; Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize' -Name StartupDelayInMSec -Value 0 -Type DWord"]),
    ("perf-background-apps", "Turn off background apps",
     "Stops Store apps running in the background when not open.",
     "optimize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications' -Name GlobalUserDisabled -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("perf-game-mode", "Game Mode on",
     "Enables Windows Game Mode (fewer interruptions while gaming).",
     "optimize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\GameBar' -Name AutoGameModeEnabled -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("perf-hags", "Hardware-accelerated GPU scheduling",
     "Lets the GPU manage its own VRAM scheduling (supported GPUs only; needs reboot).",
     "optimize", False, "medium", True,
     [r"Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers' -Name HwSchMode -Value 2 -Type DWord -ErrorAction SilentlyContinue"]),
    ("perf-long-paths", "Enable long file paths (>260 chars)",
     "Allows deep folder paths — helpful for dev/IT work.",
     "optimize", True, "low", True,
     [r"Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    # ---- Optimize: Power -------------------------------------------------
    ("power-high-performance", "Power plan: High performance",
     "Sets the High performance power plan (desktops; more power use).",
     "optimize", False, "low", True,
     ["powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c | Out-Null"]),
    ("power-balanced", "Power plan: Balanced (recommended laptops)",
     "Sets the Balanced power plan — best battery/performance mix.",
     "optimize", True, "low", True,
     ["powercfg /setactive 381b4222-f694-41f0-9685-ff5bb260df2e | Out-Null"]),
    ("power-no-hibernate", "Turn hibernation off (frees disk space)",
     "Disables hibernate and removes hiberfil.sys. Fast Startup also turns off.",
     "optimize", False, "medium", True,
     ["powercfg /hibernate off | Out-Null"]),
    ("power-usb-no-suspend", "USB selective suspend off",
     "Stops Windows powering down USB devices (fixes some docks/printers dropping).",
     "optimize", False, "low", True,
     ["powercfg /SETACVALUEINDEX SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0 | Out-Null; powercfg /SETACTIVE SCHEME_CURRENT | Out-Null"]),
    ("power-no-sleep-ac", "Never sleep on AC power",
     "Plugged-in PCs stay awake (kiosks, desktops, remote access).",
     "optimize", False, "low", True,
     ["powercfg /change standby-timeout-ac 0 | Out-Null"]),
    # ---- Optimize: Update --------------------------------------------------
    ("update-notify", "Windows Update: notify before download",
     "Updates wait for your go-ahead instead of downloading automatically.",
     "optimize", False, "medium", True,
     [r"New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' | Out-Null; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' -Name AUOptions -Value 2 -Type DWord"]),
    ("update-no-auto-restart", "No automatic restart while signed in",
     "Windows will not force-restart for updates while a user is logged on.",
     "optimize", True, "low", True,
     [r"New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' | Out-Null; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' -Name NoAutoRebootWithLoggedOnUsers -Value 1 -Type DWord"]),
    ("update-defer-feature", "Defer feature updates 90 days",
     "Big Windows version upgrades arrive 90 days late; security updates stay on time.",
     "optimize", False, "medium", True,
     [r"New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate' | Out-Null; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate' -Name DeferFeatureUpdatesPeriodInDays -Value 90 -Type DWord; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate' -Name DeferFeatureUpdates -Value 1 -Type DWord"]),
    ("update-delivery-off", "Delivery Optimization peer sharing off",
     "Stops your PC uploading updates to other PCs on the internet.",
     "optimize", True, "low", True,
     [r"New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization' | Out-Null; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization' -Name DODownloadMode -Value 0 -Type DWord"]),
    ("update-drivers-off", "Do not let Windows Update replace drivers",
     "Keeps the vendor driver pack you installed; update drivers manually.",
     "optimize", False, "medium", True,
     [r"New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate' | Out-Null; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate' -Name ExcludeWUDriversInQualityUpdate -Value 1 -Type DWord"]),
    # ---- Customize: Theme / Taskbar / Start / Explorer ---------------------
    ("theme-dark", "Dark theme",
     "Windows + apps use dark mode.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name AppsUseLightTheme -Value 0 -Type DWord; Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name SystemUsesLightTheme -Value 0 -Type DWord"]),
    ("theme-light", "Light theme",
     "Windows + apps use light mode. (Tick dark OR light, not both.)",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name AppsUseLightTheme -Value 1 -Type DWord; Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name SystemUsesLightTheme -Value 1 -Type DWord"]),
    ("taskbar-align-left", "Taskbar icons aligned left",
     "Windows 10 style left-aligned taskbar.",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name TaskbarAl -Value 0 -Type DWord -ErrorAction SilentlyContinue"]),
    ("taskbar-search-icon", "Taskbar Search as icon only",
     "Shrinks the Search box to a magnifying-glass icon.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Search' -Name SearchboxTaskbarMode -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("taskbar-no-widgets", "Hide Widgets button",
     "Removes the weather/news Widgets button from the taskbar.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name TaskbarDa -Value 0 -Type DWord -ErrorAction SilentlyContinue"]),
    ("taskbar-no-taskview", "Hide Task View button",
     "Removes the Task View button (Win+Tab still works).",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name ShowTaskViewButton -Value 0 -Type DWord -ErrorAction SilentlyContinue"]),
    ("start-more-pins", "Start menu: more pins, fewer recommendations",
     "Start shows more pinned apps and fewer recommended files.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name Start_Layout -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("start-no-recent", "Start/Explorer: do not show recent files",
     "Recent documents are not listed in Start or Explorer home.",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name Start_TrackDocs -Value 0 -Type DWord -ErrorAction SilentlyContinue"]),
    ("explorer-this-pc", "Explorer opens to This PC",
     "File Explorer opens This PC instead of Home/Quick access.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name LaunchTo -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("explorer-show-hidden", "Explorer: show hidden files",
     "Hidden files/folders are visible (IT/admin convenience).",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name Hidden -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("explorer-compact", "Explorer: compact view",
     "Tighter file-list spacing, more files on screen.",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name UseCompactMode -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("lockscreen-no-ads", "Lock screen: no tips/ads (Wallpaper-Lock-Logon)",
     "Lock screen shows your picture only — no fun facts, tips or ads. "
     "Your wallpaper/lock/logon images are picked in this section.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager' -Name RotatingLockScreenOverlayEnabled -Value 0 -Type DWord -ErrorAction SilentlyContinue; Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager' -Name SubscribedContent-338387Enabled -Value 0 -Type DWord -ErrorAction SilentlyContinue"]),
    ("logon-verbose", "Verbose logon messages",
     "Shows detailed 'Applying…' status during sign-in — handy for IT.",
     "customize", False, "low", True,
     [r"Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' -Name VerboseStatus -Value 1 -Type DWord -ErrorAction SilentlyContinue"]),
    ("numlock-on", "NumLock on at logon",
     "Numeric keypad is on when the logon screen appears.",
     "customize", True, "low", True,
     [r"Set-ItemProperty 'HKCU:\Control Panel\Keyboard' -Name InitialKeyboardIndicators -Value '2' -ErrorAction SilentlyContinue"]),
]

CUSTOMIZE = {}
for _row in _C:
    CUSTOMIZE[_row[0]] = {
        "id": _row[0], "label": _row[1], "effect": _row[2],
        "section": _row[3], "recommended": _row[4], "risk": _row[5],
        "reversible": _row[6], "ps": list(_row[7]),
    }


def recommended():
    return [i["id"] for i in CUSTOMIZE.values() if i["recommended"]]


def catalogue():
    sections = {}
    for item in CUSTOMIZE.values():
        sections.setdefault(item["section"], []).append(
            {k: item[k] for k in ("id", "label", "effect", "section",
                                  "recommended", "risk", "reversible")})
    return {"ok": True, "sections": sections,
            "section_order": [s for s, _ in SECTIONS],
            "section_labels": dict(SECTIONS),
            "total": len(CUSTOMIZE), "recommended": recommended(),
            "recommended_count": len(recommended()),
            "guide": [
                "Optimize = Performance / Power / Update toggles. "
                "Customize = Theme / Taskbar / Start / Explorer / "
                "Wallpaper-Lock-Logon toggles.",
                "★ Recommended items are pre-ticked — untick anything you "
                "do not want. Applied at first logon/first boot and baked "
                "into a custom OEM ISO; this PC is not changed now."]}


def validate(selected):
    if selected is None:
        return recommended(), None
    if not isinstance(selected, (list, tuple)):
        return None, "Customise selection must be a list of ticked items."
    clean = []
    for key in selected:
        if key not in CUSTOMIZE:
            return None, f"Unknown customise option: {key}"
        if key not in clean:
            clean.append(key)
    if "theme-dark" in clean and "theme-light" in clean:
        return None, "Tick Dark theme OR Light theme, not both."
    if "power-high-performance" in clean and "power-balanced" in clean:
        return None, "Tick one power plan only (High performance or Balanced)."
    return clean, None


def summary(selected):
    clean, err = validate(selected)
    if err:
        return {"ok": False, "error": err}
    by_section = {}
    for key in clean:
        by_section.setdefault(CUSTOMIZE[key]["section"], []).append(
            CUSTOMIZE[key]["label"])
    labels = dict(SECTIONS)
    return {"ok": True, "selected": clean, "count": len(clean),
            "total": len(CUSTOMIZE), "by_section": by_section,
            "labels": [CUSTOMIZE[k]["label"] for k in clean],
            "warnings": [f"{CUSTOMIZE[k]['label']} — {CUSTOMIZE[k]['risk']} risk"
                         for k in clean if CUSTOMIZE[k]["risk"] == "high"],
            "line": (f"Customise: {len(clean)} of {len(CUSTOMIZE)} ticked"
                     + (f" ({', '.join(f'{labels.get(s, s)} {len(v)}' for s, v in by_section.items())})"
                        if by_section else " — defaults kept"))}


def first_boot_lines(selected):
    clean, err = validate(selected)
    if err:
        raise ValueError(err)
    s = summary(clean)
    lines = [f"# --- KirraDeploy Optimize/Customize: {s['count']} ticked item(s) ---",
             f"Write-Host '{s['line']}'"]
    for key in clean:
        item = CUSTOMIZE[key]
        lines.append(f"# [{item['section']}] {item['label']}")
        lines.append(f"Write-Host 'Customise: {item['label']}'")
        lines += item["ps"]
    lines.append(f"# --- End KirraDeploy Optimize/Customize ({s['count']} item(s)) ---")
    return lines
