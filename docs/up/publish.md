# UC-PUBLISH · Publish a traceable image

[Scenarios](README.md) · [Containerization](components/containerization.md) · [Project](components/project.md) · [Documentation](components/up-docs.md)

**Intent:** the project operator requires the GitHub version as the image tag and enough evidence to reproduce a build when diagnosing a bug.

## Use case and analysis

Sally's operator supplies an existing source tag. The publishing project owns the recipe, dependencies and runbook; the registry owns the manifest digest. The release is not fully recorded until the digest is verified against the live registry. If recording fails after push, retry recording the same artifact, not building a replacement.

## Design and artifacts

```mermaid
sequenceDiagram
    actor Operator
    participant Sally
    participant Registry
    participant Recorder
    participant MariaDB
    Operator->>Sally: Publish exact GitHub tag
    Sally->>Registry: Check tag
    opt Absent tag and no previous push receipt
        Sally->>Sally: Test clean tag, build and smoke-test image ID
        Sally->>Registry: Push tested ID and save digest
    end
    Sally->>Registry: Pull saved digest
    Sally->>Recorder: Tag, commit, digest and versioned runbook
    Recorder->>Registry: Verify current tag digest over mTLS
    Recorder->>MariaDB: Insert release or verify identical record
```

[Source release](../../scripts/new-release.sh) is separate from [image publication](../../scripts/publish-container.sh). The [recipe](../../container.json) refers to [release tests](../../scripts/test-release.sh); [build inputs](../../Containerfile) exclude unrelated files via the [context allowlist](../../.containerignore). The [publisher](../../scripts/container_tool.py) owns receipts; the [recorder](../../scripts/record-publication) verifies the [publication identity](../../bmconhub/entity/publication.py) and the [metadata schema](../../deploy/catalog/schema.sql) prevents duplicate tag records.

## Acceptance

Use the [operator runbook](../container.md) to check tag, commit, tool version and digest. The [database integration test](../../tests/test_catalog_db.py) checks retries and rejects conflicting provenance. The [profile tests](../../tests/test_bmforge_profiles.py) check the publishing script against the pinned source. A fixture build is not evidence of a publication on Sally.

## Full Git IDs · RecCity and BMOps

A publisher using a 64-character Git object ID could push an image but
could not record it. Preserve the full lowercase hexadecimal commit in
both the runbook and [catalog lookup](lookup.md). Accept exactly 40 or 64
characters. Keep digest and tag conflict handling unchanged.
[Validation tests](../../tests/test_catalog.py) reject abbreviated and
malformed IDs. [Database tests](../../tests/test_catalog_db.py) read
both lengths after an identical retry.

Before recording longer IDs, back up the release table, inspect its shape,
apply the [widening migration](../../deploy/catalog/upgrade-git-ids.sql)
once and compare every existing row. Upgrade the catalog reader and
publisher together. An older reader can reject an entire lookup if a row
has a longer ID. Never shorten a commit. Do not narrow the column if any
long IDs have been written. Reconcile existing receipts without repushing.

### 2026-12-25 verification

The release suite ran 26 tests, with 21 passes and five opt-in skips.
Both database cases then passed on a disposable TLS 1.3 MariaDB instance
using the new schema. A separate private restore of the six lab releases
passed the migration, row comparison and a synthetic 64-character insert.
On the lab, the widened column retained ascii_bin and all six records
compared equal. The connected Galera node reported Synced and three
members. No synthetic row was inserted in the lab. Verify the upgraded
reader separately before recording the first long ID.
