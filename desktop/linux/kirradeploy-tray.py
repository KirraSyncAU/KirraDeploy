#!/usr/bin/env python3
"""KirraDeploy tray (Linux): opens the Deploy dashboard in the browser."""
import os, subprocess, webbrowser
URL = os.environ.get("KIRRADEPLOY_URL", "http://127.0.0.1:8773")
try:
    import gi; gi.require_version("Gtk", "3.0"); gi.require_version("AppIndicator3", "0.1")
    from gi.repository import Gtk, AppIndicator3
    ind = AppIndicator3.Indicator.new("kirradeploy", "network-server",
          AppIndicator3.IndicatorCategory.APPLICATION_STATUS)
    ind.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
    menu = Gtk.Menu()
    for label, fn in [("Open KirraDeploy", lambda *_: webbrowser.open(URL)),
                      ("Help → About", lambda *_: webbrowser.open(URL + "/#help")),
                      ("Exit tray", lambda *_: Gtk.main_quit())]:
        item = Gtk.MenuItem(label=label); item.connect("activate", fn); menu.append(item)
    menu.show_all(); ind.set_menu(menu); Gtk.main()
except Exception:
    webbrowser.open(URL)
