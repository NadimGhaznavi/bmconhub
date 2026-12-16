# BMConHub scenarios

| Actor and trigger | Expected outcome | Implementation trace |
| --- | --- | --- |
| Sally's operator has a released GitHub tag | Publish the tested image once and record a digest that another operator can trace | [UC-PUBLISH](publish.md) |
| An operator has a repository name or a digest from K3s | See live images and follow available metadata to the exact build without writing to the registry | [UC-LOOKUP](lookup.md) |
| A lab operator installs, verifies, upgrades or removes one role | Change only that role's resources; preserve other publishers' images, records and identities | [UC-OPERATE](operate.md) |

These goals come from the operator requirements for this catalog. Each links to the design, implementation and checks; start there rather than treating a pinned specification as proof of runtime behavior. The [project lock](../../.agents/bmforge/lock.json) identifies the common BMForge source. The [component pages](components/) below each scenario link back to the goals they support.

## Verification of the BMForge v0.27.0 adoption

Working tree based on `dc3f717`, 2026-12-16. All ten pins passed the local manager’s integrity and currency checks against upstream commit `0be982c71a3c7ed1f6cf58a1fb60beaba41d0dcc`.

| Goal | Observed in a disposable environment |
| --- | --- |
| Publish | The BMConHub release script produced matching branch tips, changelog, version and annotated tag on a local bare remote. The unchanged BMForge publisher passed its fixture checks, including recorder outage/retry and failed smoke/no push. A local Podman build of the dashboard passed its unprivileged, read-only, no-network smoke check. |
| Look up | A fixture publication went through the recorder to a TLS MariaDB instance; the UI resolved its digest to the expected versioned runbook. The registry fixture demonstrated replica reads after primary shutdown. |
| Operate | All 24 project tests passed with disposable registry, Caddy and MariaDB services. These included an actual database login using projected-file contents, retained credentials on retry, custom Secret selection on upgrade, uninstall ownership checks and cancelled/delayed resource decommission. K3s and IPA command paths used fixtures, not a live cluster or realm. |

No release, registry publication, production credential change or cluster rollout was performed.
