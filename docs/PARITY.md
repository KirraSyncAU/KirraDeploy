# KirraDeploy parity checklist
Done v0.2.0: OEM Builder core (inspect/profile/drivers/build/Linux preseed),
Done v0.1.0: image library, hosts, PXE config/menu, discovery, jobs/progress,
profiles, token/ACL/SSO pattern, Log Viewer, tray, slim ISO variant.
Deferred: multicast many-machine, driver injection apply, unattended answer
file generation (OEM Builder), signed Secure Boot shim, hardware PXE proof.

- [x] Pre-Install Checklist (name/agent/Intune hash/apps) v0.4.0 — guide docs/PREINSTALL.md; Windows hardware proof pending Rasel test.

Architecture focus (Rasel, 30 Dec 2026): **64-bit only** for KirraRescue/KirraDeploy/KirraCloud/OEM/Windows apps; KirraNAS 32-bit i386 is the sole exception for now. No i386 Rescue/Deploy ISO work; Rescue ISO future amd64 build on hub5 when Rasel says.
