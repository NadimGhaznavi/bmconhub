# Changelog

## [Unreleased]

## [0.1.2] - 2026-12-25 @ 02:22

### Summary

The catalog can retain complete 40- and 64-character Git commit IDs and link each image to its exact runbook. The dashboard is directly accessible on the lab LAN over HTTP on K3s NodePort 30080; no SSH tunnel is required.

The operator runbook now records the build-directory permissions used to publish the non-root v0.1.1 dashboard on Sally. The catalog runbook also records how both workers preserve socket permissions without changing Caddy’s service-wide umask.

### Fixed

- Accept full Git IDs in either repository format. Widen the publication column with an explicit operator migration and exercise both lengths, invalid IDs, lookup and retry.

## [0.1.1] - 2026-12-16 @ 17:14

### Summary

Release builds now check failed upgrades against the installed release version instead of assuming the original development version.

### Fixed

- Corrected the lifecycle test that stopped Sally’s first tagged build before image publication. A failed upgrade must still leave the last successful version marker unchanged.

## [0.1.0] - 2026-12-16 @ 06:11

### Summary

BMConHub provisions a Distribution 3 primary and a pull-only replica for the lab, with a read-only K3s catalog for tracing published image digests back to their GitHub releases and build instructions. Sally can now publish a tagged release with one command and resume recording its digest without pushing the image again.

Created IPv4 and IPv6 DNS entries:

| Host | FreeIPA DNS names | Role |
| --- | --- | --- |
| Wintermute | `registry.lab.osoyalce.com`, `registry-primary.lab.osoyalce.com` | Publish and pull |
| Neuromancer | `registry-replica.lab.osoyalce.com` | Pull only, including when Wintermute is offline |

### Changed

- Upgraded the project-local BMForge manager and ten skill pins to v0.27.0. Linked publication, lookup and installation scenarios to their implementation and checks.
- Replaced the manual build/push sequence with the pinned Podman publisher, a release-specific test recipe and a recovery runbook. The recorder can select Sally’s existing private file or FreeIPA vault without passing credentials through the build.
- Added the BMForge Git release command, separate from image publication, and read-only catalog credential status and verification. K3s delivers the existing reader Secret through a read-only volume instead of password environment variables.
- Added the standard credential and container resource entry points. The explicit container resource profile is separate from K3s workload removal and native registry installation.

### Added

- Catalog-specific install, upgrade and uninstall operations. Provision scoped MariaDB credentials once using a Kerberos DBA login or private option file; reuse IPA socket groups and optionally IPA Vault on Sally. Verify the deployed reader without resetting credentials on retries.

- Searchable image catalog, MariaDB release metadata and Sally publication recorder; version-pinned dashboard build and K3s operator runbook.
- Local metadata-only registry access via existing Caddy without mounting node keys in workloads.

- Added a single-page registry guide for Podman publishers and K3s readers, with a GitHub Pages publishing workflow.
- Added a Bear & Moose container logo for the BMConHub documentation site.
- Rootful Podman Quadlet, certificate-based Caddy policies, K3s pull fallback, and one-way registry sync.
- Add install, upgrade and uninstall instructions, a local mTLS publication/replication test, and a K3s outage drill.
- Use the main BMConHub checkout as the default project workspace.
