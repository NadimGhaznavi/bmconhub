# UC-PROJECT · Review an application change

[Project scenarios](../README.md) · [bmforge-project](../../../.agents/skills/bmforge-project/SKILL.md) `0.1.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-PUBLISH](../publish.md).

## Use case

A maintainer requests a change and reviews its scope and outcome before deciding whether to release it. An unapproved dependency stays an open decision.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The architect defines the outcome. The developer identifies the activity, interfaces and entities affected and checks the contract with the maintainer.

## Design

Separate orchestration from data access. Record the change in the project changelog. Keep releases under operator control.

## Acceptance

Review an authorized change against its requirement and inspect the changelog. Confirm that a design discussion alone leaves the worktree unchanged.

## Artifacts

[Changelog](../../../CHANGELOG.md), [release tooling](../../../scripts/new-release.sh), [activity](../../../bmconhub/activity/catalog.py) and [publication entity](../../../bmconhub/entity/publication.py). A source release and a registry push are separate operations.
