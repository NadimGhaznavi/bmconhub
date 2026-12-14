# Changelog

## [Unreleased]

### Summary

BMConHub provisions a Distribution 3 primary and a pull-only replica for the lab, with a read-only K3s catalog for tracing published image digests back to their GitHub releases and build instructions.

Created IPv4 and IPv6 DNS entries:

| Host | FreeIPA DNS names | Role |
| --- | --- | --- |
| Wintermute | `registry.lab.osoyalce.com`, `registry-primary.lab.osoyalce.com` | Publish and pull |
| Neuromancer | `registry-replica.lab.osoyalce.com` | Pull only, including when Wintermute is offline |

### Added

- Catalog-specific install, upgrade and uninstall operations. Provision scoped MariaDB credentials once using a Kerberos DBA login or private option file; reuse IPA socket groups and optionally IPA Vault on Sally. Verify the deployed reader without resetting credentials on retries.

- Searchable image catalog, MariaDB release metadata and Sally publication recorder; version-pinned dashboard build and K3s operator runbook.
- Local metadata-only registry access via existing Caddy without mounting node keys in workloads.

- Added a single-page registry guide for Podman publishers and K3s readers, with a GitHub Pages publishing workflow.
- Added a Bear & Moose container logo for the BMConHub documentation site.
- Rootful Podman Quadlet, certificate-based Caddy policies, K3s pull fallback, and one-way registry sync.
- Add install, upgrade and uninstall instructions, a local mTLS publication/replication test, and a K3s outage drill.
- Use the main BMConHub checkout as the default project workspace.
