# UC-CREDENTIALS · Reuse a credential after reinstall

[Project scenarios](../README.md) · [bmforge-credentials](../../../.agents/skills/bmforge-credentials/references/specification.md) `0.1.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-OPERATE](../operate.md).

## Use case

An operator provisions access for a role. Reinstallation reuses the owned credential. A wrong target must stop delivery.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The issuer owns authority, the provisioner verifies identity and destination, and the application consumes only its delivered credential.

## Design

Declare names and targets in the manifest. Provision through the project scripts. Keep values out of source, diagrams and evidence. An empty declaration needs no provisioning service.

## Acceptance

With disposable inputs, provision twice and compare identity without exposing values. Verify refusal for a different target and retention after uninstall.

## Artifacts

[Profile declaration](../../../credentials.json), [credential entry point](../../../scripts/credentials.sh), [catalog credentials](../../../scripts/catalog_install.py) and [retry and grant checks](../../../tests/test_catalog_install.py). Only catalog provisioning manages the reader/publisher pair.
