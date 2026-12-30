#!/bin/bash
# KirraDeploy standalone install (KirraNAS App Store install is preferred).
# Auto-installs OEM tools: xorriso (bootable ISO rebuild), p7zip-full
# (extract Windows ISO), wimlib (edition inspect), rclone (cloud fetch/export).
set -e
if command -v apt-get >/dev/null 2>&1; then
  apt-get update -qq || true
  apt-get install -y -qq xorriso p7zip-full wimlib rclone || \
    echo "WARNING: some OEM tools could not be installed - OEM Builder tool cards show what is missing."
fi
mkdir -p /opt/kirradeploy/assets /srv/kirra-apps/kirradeploy
cp app.py oem.py preinstall.py debloat.py customize.py kirra_sources.py postinstall.py preinstall_images.py preinstall_essential8.py preinstall_kirrasecure.py preinstall_kirraapps.py preinstall_drivers.py account_recovery.py VERSION README.md LICENSE /opt/kirradeploy/
cp assets/icon.png /opt/kirradeploy/assets/
cat > /etc/systemd/system/kirradeploy.service <<'UNIT'
[Unit]
Description=KirraDeploy OS deployment server
After=network-online.target
[Service]
Environment=KIRRADEPLOY_DATA=/srv/kirra-apps/kirradeploy
ExecStart=/usr/bin/python3 /opt/kirradeploy/app.py --port 8773
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload; systemctl enable --now kirradeploy
echo "KirraDeploy: http://$(hostname -I | awk '{print $1}'):8773 — create admin on first open."
