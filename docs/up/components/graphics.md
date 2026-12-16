# UC-GRAPHICS · Review a system diagram

[Project scenarios](../README.md) · [bmforge-graphics](../../../.agents/skills/bmforge-graphics/references/specification.md) `0.1.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-LOOKUP](../lookup.md).

## Use case

A reviewer follows the relationships in an illustration and checks them against the source. An uncertain relationship stays out of the approved view.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The author selects the question and boundary. The reviewer checks direction, names and ownership against the design or observed system.

## Design

Keep the editable drawing in the project and compose the finished SVG with the agreed Bear & Moose assets and project logo.

**Pinned references only** — [`compose.py`](../../../.agents/skills/bmforge-graphics/scripts/compose.py) · [`sequence.svg`](../../../.agents/skills/bmforge-graphics/assets/bear-and-moose/templates/sequence.svg)

## Acceptance

Trace each arrow back to evidence and inspect the rendered result for legibility, clipping and unintended external references.

## Artifacts

The existing [project logo](../../../pages/images/bmconhub-logo.png) is used by the catalog and public guide. The application scenarios use editable Mermaid for interactions. No new branded illustration or source SVG was commissioned in this iteration.
