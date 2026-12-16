# UC-HTTP · Request an application result

[Project scenarios](../README.md) · [bmforge-http](../../../.agents/skills/bmforge-http/references/specification.md) `0.5.1` · [Pin](../../../.agents/bmforge/lock.json)

**Project application** — [UC-LOOKUP](../lookup.md).

## Use case

A client submits a supported request and receives the agreed result. Malformed input receives a client error without interrupting later requests.

[Analysis](#analysis) · [Design](#design) · [Artifacts](#artifacts) · [Acceptance](#acceptance)

## Analysis

The request boundary validates external input. The activity decides the outcome. A response conveys the result to the client.

## Design

Map each route to an application handler on the HTTP server. Delegate domain work and expose on-demand health on the existing listener.

**Pinned references only** — [`BMGeoIPServer.py`](../../../.agents/skills/bmforge-http/references/source/bmgeoip/bmgeoip/server/BMGeoIPServer.py) · [`BMGeoIPHandler.py`](../../../.agents/skills/bmforge-http/references/source/bmgeoip/bmgeoip/server/BMGeoIPHandler.py)

## Acceptance

Exercise a valid request, malformed input and a second valid request. Check the response and important side effects for each.

## Artifacts

The [HTTP server](../../../bmconhub/server/catalog.py) serves the inventory UI and health on the same listener. [Catalog tests](../../../tests/test_catalog.py) cover accepted requests, failures and recovery.
