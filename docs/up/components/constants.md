# UC-CONSTANTS · Keep identifiers stable

[Project scenarios](../README.md) · [bmforge-constants](../../../.agents/skills/bmforge-constants/references/specification.md) `0.1.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-LOOKUP](../lookup.md).

## Use case

A maintainer changes a default in one place. Existing consumers continue to use the agreed field names even when display text changes.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The domain owns machine identifiers and defaults. Consumers share that vocabulary across their boundaries.

## Design

Group identifiers by responsibility in the application constants package. Keep the canonical project class and typed defaults separate from locale strings.

## Acceptance

Change a display label and compare serialized keys before and after. Check the release identifier and defaults against their consumers.

## Artifacts

The [listener and CMDB constants](../../../bmconhub/constants/DBMConHub.py) and [catalog identifiers](../../../bmconhub/constants/DCatalog.py) feed the HTTP server and deployer. Check literals with the [CMDB validator](../../../scripts/check-cmdb.py).
