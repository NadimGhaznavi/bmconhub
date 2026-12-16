# UC-LOOKUP · Trace a running image

[Scenarios](README.md) · [HTTP](components/http.md) · [Localization](components/localization.md) · [Constants](components/constants.md) · [Public guide](components/github-pages.md) · [Graphics](components/graphics.md)

**Intent:** the operator must be able to browse repository contents read-only and trace a bug from an image digest to source. No publication record is required for an image to appear.

## Use case and analysis

The operator searches by repository, tag or digest. Live registry inventory determines which images are present; publisher-supplied provenance and human annotations add context. A replica can lag. An unavailable registry cannot be presented as an empty successful inventory, and unavailable SQL metadata must not hide live images.

## Design and artifacts

The [HTTP handler](../../bmconhub/server/catalog.py) delegates to the [catalog activity](../../bmconhub/activity/catalog.py). The [registry adapter](../../bmconhub/interface/registry.py) reads through a [restricted Unix socket](../../deploy/caddy/catalog-socket.caddy); the [metadata adapter](../../bmconhub/interface/metadata.py) uses separate read-only SQL credentials. The [template](../../bmconhub/server/templates/catalog.html) renders the result. See [role provisioning](operate.md) for the trust boundary and [publication](publish.md) for the origin of each record.

## Acceptance

[Catalog tests](../../tests/test_catalog.py) exercise historical digests, moved tags, missing metadata, outages, escaping and HTTP methods. The [registry fixture](../../tests/test_registry.py) exercises mTLS publication, replica copying and read restrictions independently of the lab. A production ingress or a live K3s failover is not implied by these tests.
