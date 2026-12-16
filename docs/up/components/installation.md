# UC-INSTALLATION · Install and retire an application

[Project scenarios](../README.md) · [bmforge-installation](../../../.agents/skills/bmforge-installation/references/specification.md) `0.2.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-OPERATE](../operate.md).

## Use case

An operator installs a release, upgrades it and eventually removes owned state. A failed upgrade must not record the attempted version as successful.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The operator selects a role. Installation checks prerequisites, applies owned resources and records success last. Credential retirement is a separate decision.

## Design

Use the project lifecycle scripts and installation manifest. Preserve credentials on ordinary removal and require confirmation for decommissioning.

## Acceptance

In a disposable installation, verify the recorded version, force an upgrade failure and verify the previous record. Check removal and credential retention separately.

## Artifacts

[Lifecycle dispatcher](../../../scripts/install.py), [catalog lifecycle](../../../scripts/catalog_install.py), [native fixture](../../../tests/test_install.py) and [resource lifecycle fixture](../../../tests/test_bmforge_profiles.py). The host and K3s deployment are separate roles.
