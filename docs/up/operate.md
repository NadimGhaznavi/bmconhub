# UC-OPERATE · Change one deployment role

[Scenarios](README.md) · [Installation](components/installation.md) · [Credentials](components/credentials.md)

**Intent:** reuse FreeIPA, MariaDB and K3s. Do not install a second dashboard on the bare-metal nodes or issue another registry certificate.

## Use case and analysis

A registry operator manages the native backend; Sally provisions the shared metadata service and deploys the K3s UI. Removing a consumer must not destroy the history or credentials of other consumers. Separately, the optional BMForge filesystem resource profile owns only a marked private tree.

## Design and artifacts

| Role | Implementation and ownership | Failure boundary |
| --- | --- | --- |
| Primary / replica | [Native installer](../../scripts/install.py) manages its manifest, Quadlet and verified version; shared Caddy configuration and image disk remain operator-owned. | An unowned Quadlet or missing mount blocks install; failed activation cannot advance the version. |
| K3s catalog | [Catalog installer](../../scripts/catalog_install.py) checks matching FreeIPA GIDs on both nodes and deploys a [digest-pinned workload](../../deploy/catalog/k3s.yaml.in). | Refuse mismatched GIDs, trust or grants. Upgrade does not need a DBA. Workload uninstall deliberately keeps shared metadata. |
| Reader and recorder | [Database provisioning](../../scripts/catalog_database.py) gives the pod SELECT and Sally a separate constrained writer. The [metadata adapter](../../bmconhub/interface/metadata.py) reads the projected Secret files on each connection; an explicitly configured but incomplete mount cannot fall back to ambient credentials. The [publisher store](../../bmconhub/interface/publisher_credentials.py) reuses its private file or existing IPA vault. | Verify credential delivery before claiming success. Do not reset unknown logins, rotate during upgrade or revoke adopted accounts. |
| Optional container resource owner | The [container helper](../../scripts/container_tool.py) owns a private tree. The [generic manifest](../../credentials.json) is empty: neither this profile nor the native backend owns a secret. | Preview makes no changes; uninstall rejects an unowned tree. Confirmed decommission operates on the generic declaration only. |

## Acceptance

[Native lifecycle tests](../../tests/test_install.py) cover activation, repeat removal and preservation of published data. [Catalog lifecycle tests](../../tests/test_catalog_install.py) cover retries, scoped grants, read-only credential checks and the publisher store. [Profile tests](../../tests/test_bmforge_profiles.py) exercise the actual wrappers in a temporary home. The [operator procedure](../catalog-operations.md) distinguishes these checks from a real K3s rollout, IPA authentication and post-rollout login probe.
