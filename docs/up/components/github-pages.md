# UC-GITHUB-PAGES · Find a published guide

[Project scenarios](../README.md) · [bmforge-github-pages](../../../.agents/skills/bmforge-github-pages/references/specification.md) `0.1.0` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-LOOKUP](../lookup.md).

## Use case

A reader follows a project link to a guide and can return to the home page. Missing assets or dead navigation block acceptance.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The project supplies its content and identity. The site connects guides and provides consistent navigation.

## Design

Use the shared Jekyll theme, a project logo, front matter and base URL aware links. Separate source review from authorized publication.

**Pinned references only** — [`_config.yml`](../../../.agents/skills/bmforge-github-pages/assets/_config.yml) · [`jekyll-gh-pages.yml`](../../../.agents/skills/bmforge-github-pages/assets/jekyll-gh-pages.yml)

## Acceptance

Follow the guide and return links, inspect the title and logo, and record live publication checks separately.

## Artifacts

The [public guide](../../../index.md) and [theme configuration](../../../_config.yml) point operators to Sally’s versioned procedure. No Pages deployment was run in this iteration.
