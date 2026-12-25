# BMConHub catalog: build, publish and operate

The catalog is a K3s workload, not another host install. Sally publishes; the nodes pull with their existing FreeIPA identities. The UI can read registry inventory and MariaDB metadata, but cannot change either. It needs no publisher secret, node key, container engine socket, registry volume or Kubernetes API token.

## Provision catalog credentials on Sally

Run the existing installer **as the publisher on Sally**, without sudo. Catalog mode targets the remote MariaDB and K3s cluster; the normal registry host install/upgrade commands never provision credentials. Use the same K3s context and namespace throughout.

Required on Sally: Python 3.10+, `kubectl` with access to the target namespace (and permission to create it if absent), the MariaDB CLI, and the public CA for `db.lab.osoyalce.com`. Deployment also uses non-interactive SSH to run `getent group` on Wintermute and Neuromancer. Neither root SSH nor node keys in the pod are needed.

Choose the MariaDB **account host** that actually matches each connection: a subnet/netmask or specific host for pod egress, and Sally's address or DNS name as seen by MariaDB for the recorder. These are **not** the database server name. Do not assume the pod IP survives NAT. The installer checks the effective account with `CURRENT_USER()`.

In Bash, set the site-specific inputs once:

```bash
ns=bmconhub
context=$(kubectl config current-context)
read -rp 'MariaDB account host for pod egress: ' reader_host
read -rp 'MariaDB account host for Sally: ' writer_host
target=(--context "$context" --namespace "$ns")
db=(--reader-host "$reader_host" --writer-host "$writer_host")
# For a MariaDB GSSAPI login mapped to your existing FreeIPA ticket:
read -rp 'MariaDB GSSAPI provisioning login: ' dba_user
admin=(--dba-user "$dba_user")
# Alternatively, for a cluster without that mapping, use your private existing
# [client] option file instead: admin=(--dba-file "$dba_options")
writer=()   # Default: publisher-owned, mode-0600 ~/.config/bmconhub/publisher.json
```

Kerberos mode checks the ticket and login; it does not configure authentication plugins or grant DBA rights to a FreeIPA principal. With either method, the provisioning login needs authority to apply the [schema](../deploy/catalog/schema.sql), inspect the managed accounts and grants, create those logins, and grant the listed table privileges. The option file must be owned by the operator with no group/other access. It is read only by the MariaDB CLI, never copied to K3s or retained by BMConHub. Use `--ca /path/to/db-ca.pem` if the database does not use the IPA CA.

**If the lab uses FreeIPA Vault:** select an existing dedicated, private **standard user vault** belonging to Sally's publisher principal: `writer=(--writer-vault bmconhub-publisher)`. A newly created empty vault can be initialized on install. An inaccessible or malformed vault is an error, not permission to overwrite it or fall back to a file. Use the same principal and option at publication time. No host keytab or vault access is granted to the dashboard.

Before the first image is published, provision the schema and credentials (no release or running pod required):

```bash
scripts/install.sh catalog "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}" --provision-only --check
scripts/install.sh catalog "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}" --provision-only
```

| Identity | Provisioning result |
| --- | --- |
| Dashboard reader | TLS-required login; `SELECT` on both catalog tables. Its generated credential goes directly into the namespace’s `bmconhub-metadata-reader` Secret. K3s projects only its username and password as read-only files for the catalog; neither value is injected into the pod environment. |
| Sally's recorder | Separate TLS-required login; `INSERT, SELECT` on `catalog_release` only. Its credential stays in the selected publisher file or IPA vault, never in the reader Secret. |
| Metadata maintainer | Optionally append `--maintainer 'login@account-host'` to the install command (repeatable). Grants `SELECT, INSERT, UPDATE` only on `catalog_image` to an **existing** named MariaDB login without changing its authentication. |

No generated password is printed, supplied in command arguments, or copied by the operator. Existing manual accounts can be selected with `--reader-user`, `--reader-secret`, `--writer-user` and `--writer-file`. Adoption requires the matching retained credential and scoped TLS-required native login; the publisher JSON contains the string fields `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_CA`. If the old writer used only environment variables, keep using it for old publications or provision a new dedicated recorder account; the installer will not reset an unknown password.

For a read-only credential inventory on Sally, run `scripts/credentials.sh catalog status "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}"`. Replace `status` with `verify` to require the retained reader and publisher credentials, exact SQL grants, matching CA delivery and a successful writer login. Neither command creates missing resources or requests deployment rights. Only rollout can verify the reader from its actual pod egress. `scripts/credentials.sh catalog provision` with those same arguments delegates to the existing provision-only installer; add `--check` for a preview. The plain `scripts/credentials.sh` commands operate on the separate native/container resource declaration, not these catalog accounts.

Descriptions are independent of publications. For example, as a metadata maintainer:

```sql
INSERT INTO bmconhub.catalog_image (repository, description, owner, notes)
VALUES ('bmconhub', 'Read-only lab image catalog', 'Registry operators', '')
ON DUPLICATE KEY UPDATE description=VALUES(description), owner=VALUES(owner), notes=VALUES(notes);
```

## Build from a GitHub release on Sally

Use the [container runbook](container.md) for prerequisites, release tests and build inputs. The release tag must exist on GitHub and match the image tag exactly. A local test build does not constitute a publication.

## Publish and record provenance

From a BMConHub checkout on Sally, use the [standard publisher](../scripts/publish-container.sh). For other repositories, run **their** publisher from **their** checkout. Each supplies its own tagged recipe, tests and runbook; Sally supplies the existing shared recorder and publisher identity.

```bash
scripts/publish-container.sh "$tag"
digest=$(cat "$HOME/.local/state/bmconhub/publications/bmconhub/$tag/digest")
```

Use the digest for deployment **only after the publisher succeeds**. On a recorder outage, rerun with the same tag; do not rebuild or manually push over an existing tag. Old receipts can be reused only when the build inputs match. Publications already recorded against a different runbook (including this file) remain immutable; do not rewrite their history.

## Enable inventory reads on both existing registry hosts

The container runtime's reader certificate is **not** inherited by a workload. Instead the [Caddy inventory listener](../deploy/caddy/catalog-socket.caddy) exposes only catalog, tag-list and manifest GET/HEAD on a local Unix socket. It proxies to the already-local Distribution backend. No additional TCP port is opened, and Caddy's existing FreeIPA policy for network clients stays unchanged.

Use the **same named FreeIPA POSIX group on both hosts**, by default `bmconhub-catalog-readers`. Reuse an existing dedicated group with `--group NAME`, or have your IPA administrator create that group once. Do not create independent host groups with matching numbers. Do not add human users or the node service accounts to the group just to run the pod.

From the checkout on each registry host, configure its socket directory. This host-only operation writes the persistent tmpfiles rule and applies the group to an existing socket. It does not install the dashboard or edit the shared Caddyfile:

```bash
sudo scripts/install.sh catalog-socket --check
sudo scripts/install.sh catalog-socket
```

Install the snippet alongside the host's existing Caddy imports (the existing registry upgrade packages it; alternatively copy just the snippet). Import the snippet at **top level**, not inside an HTTPS site block. For the packaged location add `import /opt/prod/bmconhub/deploy/caddy/catalog-socket.caddy` to the Caddyfile. Validate and reload, then verify as the **pod UID/GID**, not as root:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
gid=$(getent group bmconhub-catalog-readers | cut -d: -f3)
sock=/run/bmconhub-catalog/registry.sock
sudo stat -c '%F %a %u:%g' "$sock"
sudo setpriv --reuid=65532 --regid=65532 --groups="$gid" curl --fail --unix-socket "$sock" 'http://localhost/v2/_catalog?n=1'
sudo setpriv --reuid=65532 --regid=65532 --groups="$gid" curl --unix-socket "$sock" -s -o /dev/null -w '%{http_code}\n' http://localhost/
```

Expect JSON and then **403**. The setgid directory makes the socket inherit the reader GID. Mount the **directory**, not the socket inode, so a Caddy reload can replace it.

**Wintermute and Neuromancer (Caddy 2.6.2):** the deployed Caddyfile imports `/etc/caddy/bmconhub-catalog-socket.caddy` at top level. This version treats a `|0660` address suffix as part of the filename. Keep the plain address in the supplied snippet. The deployed systemd drop-in, `/etc/systemd/system/caddy.service.d/bmconhub-catalog-socket.conf`, sets the mode on this socket only, after Caddy starts or reloads:

```ini
[Service]
ExecStartPost=/bin/sh -ec 'if test -S /run/bmconhub-catalog/registry.sock; then chmod 0660 /run/bmconhub-catalog/registry.sock; fi'
ExecReload=/bin/sh -ec 'if test -S /run/bmconhub-catalog/registry.sock; then chmod 0660 /run/bmconhub-catalog/registry.sock; fi'
```

Keep the distribution’s existing Caddy reload command; the drop-in **appends** the permission step. Run `sudo systemctl daemon-reload` after installing the drop-in, validate the Caddyfile, reload with systemd and run the probes above. Expect mode **0660** and the FreeIPA group’s GID. No change to Caddy’s service-wide umask is needed.

## Deploy, verify, upgrade, remove

On Sally, use the exact GitHub release tag and digest from the verified push receipt. Reuse the Bash arrays from provisioning:

```bash
release=(--tag "$tag" --digest "$digest")
scripts/install.sh catalog "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}" "${release[@]}" --check
scripts/install.sh catalog "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}" "${release[@]}"
kubectl --context "$context" -n "$ns" get svc bmconhub-catalog
```

The installer resolves the group on both schedulable hosts and refuses conflicting GIDs. It renders the GID into the pod's **supplemental groups** without changing its UID or primary GID. It pins the release by digest, waits for rollout, then uses the running pod to verify its TLS reader login, actual account host, both metadata reads, and registry health. A TCP-ready pod alone does not count as an installation success. For custom groups pass the same `--group` to the host step and catalog install.

From the lab LAN, open [Wintermute](http://wintermute.lab.osoyalce.com:30080/) or [Neuromancer](http://neuromancer.lab.osoyalce.com:30080/) in a browser. No tunnel is required. From Sally, `curl -fsS http://wintermute.lab.osoyalce.com:30080/health` should report HTTP, registry and database as OK. Check an unannotated repository, then paste the digest from the publish receipt. Confirm the result links to the exact release, commit and runbook. For incident lookup you can also paste the pullable `registry/name@sha256:…` reference; multi-platform child manifest and config digests are checked against live tags.

The NodePort exposes plain HTTP on TCP 30080 on reachable K3s nodes, not just the node hosting the pod. The Service still routes to the pod on port 8080. This does not add browser authentication, change registry mTLS, or configure HTTPS ingress.

Wintermute is preferred; on Neuromancer the page explicitly labels the replica view, which can lag until the next sync. No disk checks or disk mounts are involved. An unavailable registry produces an incomplete/unavailable response, not an empty catalog. A MariaDB outage degrades only the metadata: browsing continues and `/health` returns 503. K3s therefore checks the listener for routing rather than evicting the only endpoint on a metadata outage.

### Routine upgrades, retries and rotation

For the next release use `scripts/upgrade.sh catalog "${target[@]}" --tag "$tag" --digest "$digest"` (also accepts `--check`). Upgrades reuse the Deployment's recorded database endpoint, group, Secret reference and reader account host. They do not require a DBA ticket, read secret values, or touch grants. The file-backed pod requires a dashboard image built with file-delivery support. The new image still accepts the previous environment-based manifest. To roll back to a pre-file-delivery image, restore its matching manifest/revision as well, not just the image field. For a legacy manually applied Deployment, use catalog **install** first to validate and record those settings. Roll back a workload change with `kubectl --context "$context" -n "$ns" rollout undo deployment/bmconhub-catalog` and verify health.

If provisioning stops halfway, retry **install with the same inputs**. Credentials are durably retained before their SQL accounts are created. Missing grants can be reapplied; an existing account with an unknown/mismatched password, unexpected privileges, or different TLS policy is reported rather than reset. A failed rollout does not erase the credentials or metadata. Correct the reported prerequisite and retry.

Rotation is explicit. For example, to rotate the reader without interrupting the old pod, install the same release with **both** `--reader-user bmconhub_reader_b` and `--reader-secret bmconhub-metadata-reader-b`; keep the writer inputs unchanged. To rotate the publisher, choose a new `--writer-user` and new `--writer-file` or empty dedicated `--writer-vault`; use that same store for the next publication. Verify the new login from its actual consumer before retiring the previous SQL login and secret through the DBA/cluster administrator. Upgrades never perform rotation. Change a CA bundle explicitly with the database/cluster administrator rather than letting an ordinary install replace an existing trust anchor.

To remove the UI use `scripts/uninstall.sh catalog "${target[@]}"` (preview with `--check`). This removes the catalog Deployment and Service only. It retains the namespace, Secret, CA, publisher store, database and publication history for recovery or reinstall. Remove the optional host socket import and tmpfiles rule only when no longer used. No registry reinstall or certificate change is needed.
