#!/usr/bin/env python3
"""KirraDeploy Debloat catalogue — shared by Pre-Install and OEM Builder.

Prominent tick-list (Rasel 30 Dec 2026): remove built-in apps/capabilities,
privacy/AI, services. Recommended items are pre-ticked in the UI; the user
can untick anything. Applied at first logon/first boot (SetupComplete /
first-boot script) and baked into a custom OEM ISO build. Builder mode never
changes the current PC. Every item says plainly what it does, its risk and
whether it is reversible. Clean-room.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""

# id -> (label, effect, category, recommended, risk, reversible,
#        appx_patterns, registry "PATH|Name|Value", services, capabilities)
_C = [
    # ---- Built-in apps -------------------------------------------------
    ("remove-xbox", "Remove Xbox / gaming apps",
     "Removes Xbox app and gaming overlays. Game Bar recording will not work.",
     "Built-in apps", True, "low", True,
     ["Microsoft.Xbox*", "Microsoft.GamingApp*"], [], [], []),
    ("remove-teams-chat", "Remove consumer Teams / Chat",
     "Removes the consumer Teams chat app from the taskbar (work Teams is separate).",
     "Built-in apps", True, "low", True,
     ["MicrosoftTeams*", "Microsoft.Team*"], [], [], []),
    ("remove-copilot", "Remove Copilot app",
     "Removes the Copilot app and taskbar button.",
     "Built-in apps", True, "low", True,
     ["Microsoft.Copilot*"],
     [r"HKCU\Software\Policies\Microsoft\Windows\WindowsCopilot|TurnOffWindowsCopilot|1"],
     [], []),
    ("remove-news", "Remove News / Widgets feed",
     "Turns off the Widgets news feed on the taskbar.",
     "Built-in apps", True, "low", True,
     ["Microsoft.BingNews*", "Microsoft.WindowsWebExperiencePack*"],
     [r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced|TaskbarDa|0"],
     [], []),
    ("remove-solitaire", "Remove games / Solitaire",
     "Removes pre-installed casual games.",
     "Built-in apps", True, "low", True,
     ["Microsoft.MicrosoftSolitaireCollection*"], [], [], []),
    ("remove-onedrive", "Remove OneDrive",
     "Uninstalls OneDrive. Files in OneDrive folders will not sync.",
     "Built-in apps", False, "medium", True, [], [], [], []),  # special-cased
    ("remove-clipchamp", "Remove Clipchamp",
     "Removes the Clipchamp video editor stub.",
     "Built-in apps", True, "low", True,
     ["Clipchamp.Clipchamp*"], [], [], []),
    ("remove-spotify-stub", "Remove sponsored app stubs (Spotify/TikTok/Disney+ etc.)",
     "Removes pre-pinned sponsored third-party app stubs if present.",
     "Built-in apps", True, "low", True,
     ["SpotifyAB.SpotifyMusic*", "BytedancePte.Ltd.TikTok*",
      "Disney.37853FC22B2CE*", "AmazonVideo.PrimeVideo*"], [], [], []),
    ("remove-3d-viewer", "Remove 3D Viewer / Paint 3D",
     "Removes legacy 3D apps most people never open.",
     "Built-in apps", False, "low", True,
     ["Microsoft.Microsoft3DViewer*", "Microsoft.MSPaint*"], [], [], []),
    ("remove-maps", "Remove Windows Maps",
     "Removes the Maps app (use a browser instead).",
     "Built-in apps", False, "low", True,
     ["Microsoft.WindowsMaps*"], [], [], []),
    ("remove-people-mail-calendar", "Remove old Mail / Calendar / People",
     "Removes legacy Mail, Calendar and People apps (new Outlook is separate).",
     "Built-in apps", False, "low", True,
     ["microsoft.windowscommunicationsapps*", "Microsoft.People*"], [], [], []),
    ("remove-edge", "Remove Microsoft Edge (not recommended)",
     "Attempts Edge removal. Some Windows features and updates expect Edge; "
     "this can break web views and is hard to undo cleanly.",
     "Built-in apps", False, "high", False, [], [], [], []),  # special-cased, warn
    # ---- Capabilities (optional Windows features) -----------------------
    ("cap-xps", "Remove XPS Viewer capability",
     "Removes the XPS document viewer optional feature.",
     "Capabilities", False, "low", True, [], [], [], ["XPS.Viewer"]),
    ("cap-wordpad", "Remove WordPad capability",
     "Removes WordPad (already deprecated by Microsoft).",
     "Capabilities", False, "low", True, [], [], [], ["Microsoft.Windows.WordPad"]),
    ("cap-ie-mode", "Remove Internet Explorer mode capability",
     "Removes IE mode. Only tick if no legacy site needs it.",
     "Capabilities", False, "medium", True, [], [], [],
     ["Browser.InternetExplorer"]),
    ("cap-fax-scan", "Remove Fax and Scan capability",
     "Removes Windows Fax and Scan optional feature.",
     "Capabilities", False, "low", True, [], [], [], ["Print.Fax.Scan"]),
    ("cap-media-player", "Remove legacy Windows Media Player capability",
     "Removes the legacy media player (new Media Player app stays).",
     "Capabilities", False, "low", True, [], [], [], ["Media.WindowsMediaPlayer"]),
    # ---- Privacy / AI ---------------------------------------------------
    ("privacy-telemetry", "Reduce telemetry / advertising ID",
     "Sets diagnostic data to the minimum the edition allows and turns off "
     "advertising ID and tailored experiences.",
     "Privacy / AI", True, "low", True, [],
     [r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection|AllowTelemetry|1",
      r"HKCU\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo|Enabled|0",
      r"HKCU\Software\Microsoft\Windows\CurrentVersion\Privacy|TailoredExperiencesWithDiagnosticDataEnabled|0"],
     [], []),
    ("disable-recall", "Disable Recall (AI snapshots)",
     "Turns off Windows Recall screen-history snapshots where present.",
     "Privacy / AI", True, "low", True, [],
     [r"HKCU\Software\Policies\Microsoft\Windows\WindowsAI|DisableAIDataAnalysis|1",
      r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsAI|DisableAIDataAnalysis|1"],
     [], []),
    ("disable-cortana", "Disable Cortana",
     "Turns off Cortana assistant.",
     "Privacy / AI", True, "low", True,
     ["Microsoft.549981C3F5F10*"],
     [r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search|AllowCortana|0"],
     [], []),
    ("disable-activity-history", "Disable activity history / timeline upload",
     "Stops Windows publishing activity history to the cloud.",
     "Privacy / AI", True, "low", True, [],
     [r"HKLM\SOFTWARE\Policies\Microsoft\Windows\System|PublishUserActivities|0",
      r"HKLM\SOFTWARE\Policies\Microsoft\Windows\System|UploadUserActivities|0"],
     [], []),
    ("disable-location-tracking", "Turn off location tracking (apps ask first)",
     "Disables the location sensor platform-wide; weather/maps location stops.",
     "Privacy / AI", False, "medium", True, [],
     [r"HKLM\SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors|SensorPermissionState|0"],
     [], []),
    ("disable-web-search", "Disable web results in Start search",
     "Start-menu search shows local apps/files only, no Bing web results.",
     "Privacy / AI", True, "low", True, [],
     [r"HKCU\Software\Policies\Microsoft\Windows\Explorer|DisableSearchBoxSuggestions|1"],
     [], []),
    ("disable-suggestions", "Disable suggested apps / tips / ads in Windows",
     "Turns off Start/Settings suggestions, tips and lock-screen ads.",
     "Privacy / AI", True, "low", True, [],
     [r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager|SubscribedContent-338387Enabled|0",
      r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager|SubscribedContent-338388Enabled|0",
      r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager|SilentInstalledAppsEnabled|0",
      r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager|SystemPaneSuggestionsEnabled|0"],
     [], []),
    # ---- Services --------------------------------------------------------
    ("svc-diagtrack", "Disable DiagTrack telemetry service",
     "Stops the Connected User Experiences and Telemetry service.",
     "Services", True, "low", True, [], [], ["DiagTrack"], []),
    ("svc-dmwappush", "Disable dmwappushservice (WAP push telemetry)",
     "Stops the WAP push message routing service used by telemetry.",
     "Services", False, "low", True, [], [], ["dmwappushservice"], []),
    ("svc-sysmain", "Disable SysMain (Superfetch)",
     "Can help on SSDs with high disk use; may slow app launches on HDDs.",
     "Services", False, "medium", True, [], [], ["SysMain"], []),
    ("svc-xbox-services", "Disable Xbox services",
     "Stops Xbox accessory/game-save services (pairs with Xbox app removal).",
     "Services", True, "low", True, [],
     [], ["XblAuthManager", "XblGameSave", "XboxGipSvc", "XboxNetApiSvc"], []),
    ("svc-remote-registry", "Disable Remote Registry service",
     "Blocks remote registry editing — a sensible security default.",
     "Services", True, "low", True, [], [], ["RemoteRegistry"], []),
    ("svc-fax", "Disable Fax service",
     "Stops the Fax service if no fax modem is used.",
     "Services", False, "low", True, [], [], ["Fax"], []),
    ("svc-print-spooler-off", "Disable Print Spooler (no printing)",
     "Only tick on machines that never print. Printing stops completely.",
     "Services", False, "high", True, [], [], ["Spooler"], []),
    # ---- Explorer / taskbar niceties ------------------------------------
    ("show-file-extensions", "Show file extensions",
     "Explorer shows .docx, .exe etc. so files are easier to identify safely.",
     "Explorer / taskbar", True, "low", True, [],
     [r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced|HideFileExt|0"],
     [], []),
    ("classic-context", "Classic right-click menu (Windows 11)",
     "Restores the full Windows 10 style right-click menu.",
     "Explorer / taskbar", False, "low", True, [],
     [r"HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32||"],
     [], []),
    ("taskbar-clean", "Clean taskbar (no Task View / Search box clutter)",
     "Hides Task View button and shrinks Search to an icon.",
     "Explorer / taskbar", False, "low", True, [],
     [r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced|ShowTaskViewButton|0",
      r"HKCU\Software\Microsoft\Windows\CurrentVersion\Search|SearchboxTaskbarMode|1"],
     [], []),
]

DEBLOAT = {}
for _row in _C:
    DEBLOAT[_row[0]] = {
        "id": _row[0], "label": _row[1], "effect": _row[2],
        "category": _row[3], "recommended": _row[4], "risk": _row[5],
        "reversible": _row[6], "appx": list(_row[7]), "registry": list(_row[8]),
        "services": list(_row[9]), "capabilities": list(_row[10]),
    }
CATEGORIES = []
for _item in DEBLOAT.values():
    if _item["category"] not in CATEGORIES:
        CATEGORIES.append(_item["category"])


def recommended():
    return [i["id"] for i in DEBLOAT.values() if i["recommended"]]


def catalogue():
    """UI-ready grouped catalogue with counts (visual cards/chips)."""
    cats = {}
    for item in DEBLOAT.values():
        cats.setdefault(item["category"], []).append(
            {k: item[k] for k in ("id", "label", "effect", "category",
                                  "recommended", "risk", "reversible")})
    return {"ok": True, "categories": cats, "category_order": CATEGORIES,
            "total": len(DEBLOAT), "recommended": recommended(),
            "recommended_count": len(recommended()),
            "guide": [
                "Tick what to remove/turn off. ★ Recommended items are "
                "pre-ticked — untick anything you want to keep.",
                "Applied at first logon/first boot after Windows installs "
                "(and baked into a custom OEM ISO). This PC is not changed "
                "by building or by filling in Pre-Install.",
                "High-risk / not-reversible items warn in the summary. "
                "Nothing is removed silently: the first-boot log lists "
                "every item actioned."]}


def validate(selected):
    """Return (clean_list, error). None -> recommended defaults."""
    if selected is None:
        return recommended(), None
    if not isinstance(selected, (list, tuple)):
        return None, "Debloat selection must be a list of ticked items."
    clean = []
    for key in selected:
        if key not in DEBLOAT:
            return None, f"Unknown debloat option: {key}"
        if key not in clean:
            clean.append(key)
    return clean, None


def summary(selected):
    clean, err = validate(selected)
    if err:
        return {"ok": False, "error": err}
    by_cat = {}
    for key in clean:
        by_cat.setdefault(DEBLOAT[key]["category"], []).append(DEBLOAT[key]["label"])
    warnings = [f"{DEBLOAT[k]['label']} — high risk" for k in clean
                if DEBLOAT[k]["risk"] == "high"]
    warnings += [f"{DEBLOAT[k]['label']} — not easily reversible" for k in clean
                 if not DEBLOAT[k]["reversible"]]
    return {"ok": True, "selected": clean, "count": len(clean),
            "total": len(DEBLOAT), "by_category": by_cat,
            "labels": [DEBLOAT[k]["label"] for k in clean],
            "warnings": warnings,
            "line": (f"Debloat: {len(clean)} of {len(DEBLOAT)} ticked"
                     + (f" ({', '.join(f'{c} {len(v)}' for c, v in by_cat.items())})"
                        if by_cat else " — nothing will be removed"))}


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def first_boot_lines(selected):
    """PowerShell lines applying the ticked debloat at first logon/boot.

    Runs as SYSTEM/admin via SetupComplete or the Pre-Install first-boot
    script. Every item logs what it actioned; failures continue, never
    block setup.
    """
    clean, err = validate(selected)
    if err:
        raise ValueError(err)
    s = summary(clean)
    lines = [f"# --- KirraDeploy Debloat: {s['count']} ticked item(s) ---",
             f"Write-Host {_ps_quote(s['line'])}"]
    for key in clean:
        item = DEBLOAT[key]
        lines.append(f"# Debloat [{item['category']}] {item['label']}")
        lines.append(f"Write-Host {_ps_quote('Debloat: ' + item['label'])}")
        for pat in item["appx"]:
            lines.append(
                f"Get-AppxPackage -AllUsers {_ps_quote(pat)} | "
                "Remove-AppxPackage -AllUsers -ErrorAction SilentlyContinue; "
                f"Get-AppxProvisionedPackage -Online | Where-Object DisplayName -like "
                f"{_ps_quote(pat)} | Remove-AppxProvisionedPackage -Online "
                "-ErrorAction SilentlyContinue")
        for cap in item["capabilities"]:
            lines.append(
                f"Get-WindowsCapability -Online -Name '{cap}*' -ErrorAction SilentlyContinue | "
                "Where-Object State -eq 'Installed' | "
                "Remove-WindowsCapability -Online -ErrorAction SilentlyContinue | Out-Null")
        for svc in item["services"]:
            lines.append(
                f"Stop-Service -Name {_ps_quote(svc)} -Force -ErrorAction SilentlyContinue; "
                f"Set-Service -Name {_ps_quote(svc)} -StartupType Disabled "
                "-ErrorAction SilentlyContinue")
        if key == "remove-onedrive":
            lines.append(
                r"if (Test-Path '$env:SystemRoot\SysWOW64\OneDriveSetup.exe') { "
                r"Start-Process '$env:SystemRoot\SysWOW64\OneDriveSetup.exe' "
                "'/uninstall' -Wait -ErrorAction SilentlyContinue }")
        if key == "remove-edge":
            lines.append(
                "# Edge removal is best-effort and not recommended: use the "
                "official uninstaller if present, log and continue either way.")
            lines.append(
                r"$edge = Get-ChildItem '$env:ProgramFiles (x86)\Microsoft\Edge\Application' "
                r"-Recurse -Filter setup.exe -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "if ($edge) { Start-Process $edge.FullName "
                "'--uninstall --system-level --force-uninstall' -Wait "
                "-ErrorAction SilentlyContinue } else { Write-Host "
                "'Edge uninstaller not found — Edge left installed.' }")
        for reg in item["registry"]:
            path, name, value = reg.split("|")
            hive = "HKLM:" if path.startswith("HKLM") else "HKCU:"
            sub = path[5:]
            if name:
                lines.append(
                    f"New-Item -Force '{hive}\\{sub}' | Out-Null; "
                    f"Set-ItemProperty '{hive}\\{sub}' -Name {_ps_quote(name)} "
                    f"-Value {value} -Type DWord -ErrorAction SilentlyContinue")
            else:
                lines.append(
                    f"New-Item -Force '{hive}\\{sub}' | Out-Null; "
                    f"Set-ItemProperty '{hive}\\{sub}' -Name '(default)' -Value '' "
                    "-ErrorAction SilentlyContinue")
    lines.append(f"# --- End KirraDeploy Debloat ({s['count']} item(s)) ---")
    return lines
