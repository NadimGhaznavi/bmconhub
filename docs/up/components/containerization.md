# UC-CONTAINERIZATION · Publish a tested release image

[Project scenarios](../README.md) · [bmforge-containerization](../../../.agents/skills/bmforge-containerization/references/specification.md) `0.2.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-PUBLISH](../publish.md).

## Use case

An operator selects a released tag and obtains a verified image digest. A publication that lacks a catalog record remains incomplete.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The builder identifies the release and tests it. The registry stores the image. The recorder associates its digest with the source.

## Design

Use the project recipe and publisher. Verify the digest and receipt before recording success. Provision resources separately from publication.

**Pinned references only** — [`container_tool.py`](../../../.agents/skills/bmforge-containerization/assets/scripts/container_tool.py) · [`container.md`](../../../.agents/skills/bmforge-containerization/assets/docs/container.md)

## Acceptance

Exercise publication with fixtures. Simulate recorder failure and confirm a repeat verifies the receipt without rebuilding.

## Artifacts

[Publisher](../../../scripts/publish-container.sh), [recipe](../../../container.json), [runbook](../../container.md) and [profile regression checks](../../../tests/test_bmforge_profiles.py). The runbook is resolved at the release commit, not at main.
