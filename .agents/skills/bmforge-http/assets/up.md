# UC-HTTP · Request an application result

[Project scenarios](../README.md) · [bmforge-http](../../../.agents/skills/bmforge-http/references/specification.md) `__SPEC_VERSION__` · [Pin](../../../.agents/bmforge/lock.json)

**Starter · unverified.** Confirm the project goal and record the decision before treating it as approved.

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

**Evidence** — Not run. Link tests and record the revision and observed results.

## Artifacts

Link the route, handler, activity and request tests.
