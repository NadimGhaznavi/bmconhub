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
| Dashboard reader | TLS-required login; `SELECT` on both catalog tables. Its generated credential goes directly into the namespace's `bmconhub-metadata-reader` Secret. |
| Sally's recorder | Separate TLS-required login; `INSERT, SELECT` on `catalog_release` only. Its credential stays in the selected publisher file or IPA vault, never in the reader Secret. |
| Metadata maintainer | Optionally append `--maintainer 'login@account-host'` to the install command (repeatable). Grants `SELECT, INSERT, UPDATE` only on `catalog_image` to an **existing** named MariaDB login without changing its authentication. |

No generated password is printed, supplied in command arguments, or copied by the operator. Existing manual accounts can be selected with `--reader-user`, `--reader-secret`, `--writer-user` and `--writer-file`. Adoption requires the matching retained credential and scoped TLS-required native login; the publisher JSON contains the string fields `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_CA`. If the old writer used only environment variables, keep using it for old publications or provision a new dedicated recorder account; the installer will not reset an unknown password.

Descriptions are independent of publications. For example, as a metadata maintainer:

```sql
INSERT INTO bmconhub.catalog_image (repository, description, owner, notes)
VALUES ('bmconhub', 'Read-only lab image catalog', 'Registry operators', '')
ON DUPLICATE KEY UPDATE description=VALUES(description), owner=VALUES(owner), notes=VALUES(notes);
```

## Build from a GitHub release on Sally

Use Bash, Git, Podman (validated with 5.4.2), curl, flock, and Python 3.13 with venv. Use the **exact existing GitHub release tag**, including a leading `v` if present; do not derive it from the current branch. It must also be a valid container tag. If no such release exists, a local build is fine, but do not publish it as a release.

In one shell, starting outside the development checkout:

```bash
set -euo pipefail
read -rp 'BMConHub GitHub release tag: ' tag
[[ $tag =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]]
work=$(mktemp -d)
project=NadimGhaznavi/bmconhub
git clone --branch "$tag" --depth 1 "https://github.com/$project.git" "$work/src"
cd "$work/src"
commit=$(git rev-parse --verify "refs/tags/$tag^{commit}")
test "$(git rev-parse HEAD)" = "$commit"
test -z "$(git status --porcelain)"
registry=registry.lab.osoyalce.com
repository=bmconhub
image="$registry/$repository:$tag"
epoch=$(git show -s --format=%ct "$commit")

python3.13 -m venv "$work/venv"
py="$work/venv/bin/python"
"$py" -m pip install --only-binary=:all: --require-hashes -r deploy/catalog/requirements.txt
"$py" -B -m unittest discover -s tests -v
```

For the build below, verify the target with `kubectl get nodes -L kubernetes.io/arch` from your cluster administration shell. The command targets **linux/amd64**; for arm64-only nodes use `linux/arm64`. For mixed architectures publish a multi-platform index instead of promising either node can run a single-platform build. The [Containerfile](../Containerfile) pins the Python base by digest; the [wheel lock](../deploy/catalog/requirements.txt) pins versions and hashes for both architectures.

```bash
platform=linux/amd64
podman build --format oci --platform "$platform" --timestamp "$epoch" \
  --label "org.opencontainers.image.source=https://github.com/$project" \
  --label "org.opencontainers.image.version=$tag" \
  --label "org.opencontainers.image.revision=$commit" -t "$image" .
podman run --rm --read-only --network none "$image" --help
podman version > "$work/podman-version.txt"
```

The help smoke check exercises the packaged entry point without production credentials. For a full pre-release integration test, run the test suite with `BMCONHUB_TEST_REGISTRY` pointing to a disposable Distribution 3 executable (Caddy, OpenSSL and rsync on PATH). Set `BMCONHUB_TEST_CATALOG_DB=1` **only** with a disposable TLS MariaDB schema and fixture credentials in `DB_HOST`, `DB_PORT`, `DB_CA`, `DB_USER` and `DB_PASSWORD`; that test inserts and removes its own fixture. For the account-provisioning test, additionally set `BMCONHUB_TEST_PROVISION_DBA` to a private DBA option file for that same disposable fixture; it creates and removes dedicated test logins. Never point these integration-test settings at the lab. The ordinary test suite requires neither a lab database nor a live registry.

## Publish and record provenance

Sally already has the [publisher credentials](../README.md#publish-from-sally). All publishers on Sally should use the same lock for a repository/tag. Distribution's tag API is not a compare-and-set operation; the lock coordinates this procedure, not arbitrary other clients. Never overwrite a published release tag.

```bash
receipts="$HOME/.local/state/bmconhub/publications/$repository/$tag"
mkdir -p -m 0700 "$receipts"
exec 9>"$receipts/publish.lock"
flock -x 9
certs="$HOME/.config/containers/certs.d/$registry"
manifest="https://$registry/v2/$repository/manifests/$tag"
accept='application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json'
status=$(curl --silent --show-error --cacert "$certs/ca.crt" --cert "$certs/client.cert" \
  --key "$certs/client.key" -H "Accept: $accept" -o /dev/null -w '%{http_code}' -I "$manifest")
printf '%s\n' "$project" "$commit" "$platform" "$epoch" > "$work/build-inputs"
if test -e "$receipts/build-inputs"; then
  cmp "$work/build-inputs" "$receipts/build-inputs"
fi
case "$status" in
  404) test ! -e "$receipts/digest"
       cp "$work/build-inputs" "$work/podman-version.txt" "$receipts/"
       podman push --digestfile "$receipts/digest" "$image" ;;
  200) echo 'Tag already exists: verify the saved push receipt; do not push again.'
       cmp "$work/build-inputs" "$receipts/build-inputs"
       test -s "$receipts/digest" ;;
  *) echo "Registry check failed: HTTP $status" >&2; exit 1 ;;
esac
digest=$(cat "$receipts/digest")
[[ $digest =~ ^sha256:[0-9a-f]{64}$ ]]
podman pull "$registry/$repository@$digest"
```

From the same clean release checkout on Sally, use the provisioned publisher credential. Pass the same `writer` option array as above (empty for the default file). Explicit file/vault selection takes precedence; the recorder still supports an existing `DB_USER`/`DB_PASSWORD` environment for older setups. Leave those variables unset when using the default file.

```bash
"$py" scripts/record-publication "${writer[@]}" --checkout "$PWD" --repository "$repository" \
  --tag "$tag" --digest "$digest" --github-project "$project" --runbook docs/catalog-operations.md
flock -u 9
```

The recorder verifies the checkout, Git tag, GitHub origin, runbook at that commit, and the *live tag digest* over Sally's existing mTLS connection. Identical retries succeed; conflicting provenance is not overwritten. If MariaDB was down after a successful push, rerun the recording step with the saved receipt—**do not rebuild or repush**. If a tag already exists without a receipt, reconcile it with the original publication evidence instead of claiming it was this build. Preserve the receipt, tool versions and inputs with the release. The manifest digest identifies the exact artifact; rebuilding with different tools is not proof of byte-for-byte identity.

For other projects, follow **their own release's build and test runbook**, use their release tag as the image tag, and use this same push/verify/record procedure. Invoke the recorder from the BMConHub tools checkout with `--checkout` pointing at the publishing project's clean checkout and `--runbook` relative to **that project's** root. No changes to older images are necessary; missing records are labeled rather than inferred.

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

Expect JSON and then **403**. The setgid directory makes the socket inherit the reader GID. Ensure the socket grants that group write permission (needed to connect) after reload and restart. On Caddy versions supporting explicit socket modes, append `|0660` to the Unix bind address; older versions such as 2.6.2 treat the suffix as a filename, so use the provided plain address and a group-write-permitting Caddy service umask. Do not make the directory world-accessible. Mount the **directory**, not the socket inode, so recreation on Caddy reload works.

## Deploy, verify, upgrade, remove

On Sally, use the exact GitHub release tag and digest from the verified push receipt. Reuse the Bash arrays from provisioning:

```bash
release=(--tag "$tag" --digest "$digest")
scripts/install.sh catalog "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}" "${release[@]}" --check
scripts/install.sh catalog "${target[@]}" "${db[@]}" "${admin[@]}" "${writer[@]}" "${release[@]}"
kubectl --context "$context" -n "$ns" port-forward svc/bmconhub-catalog 8080:80
```

The installer resolves the group on both schedulable hosts and refuses conflicting GIDs. It renders the GID into the pod's **supplemental groups** without changing its UID or primary GID. It pins the release by digest, waits for rollout, then uses the running pod to verify its TLS reader login, actual account host, both metadata reads, and registry health. A TCP-ready pod alone does not count as an installation success. For custom groups pass the same `--group` to the host step and catalog install.

Open `http://localhost:8080/` in the browser. In another terminal, `curl -fsS http://localhost:8080/health` should report HTTP, registry and database as OK. Check an unannotated repository, then paste the digest from the publish receipt. Confirm the result links to the exact release, commit and runbook. For incident lookup you can also paste the pullable `registry/name@sha256:…` reference; multi-platform child manifest and config digests are checked against live tags.

The Service is cluster-internal. Port-forward works without issuing a certificate or changing LAN access. For a shared URL, route the Service through the lab's existing authenticated HTTPS ingress using its existing certificate and access policy. Do **not** relax the registry's mTLS policy to publish the dashboard.

Wintermute is preferred; on Neuromancer the page explicitly labels the replica view, which can lag until the next sync. No disk checks or disk mounts are involved. An unavailable registry produces an incomplete/unavailable response, not an empty catalog. A MariaDB outage degrades only the metadata: browsing continues and `/health` returns 503. K3s therefore checks the listener for routing rather than evicting the only endpoint on a metadata outage.

### Routine upgrades, retries and rotation

For the next release use `scripts/upgrade.sh catalog "${target[@]}" --tag "$tag" --digest "$digest"` (also accepts `--check`). Upgrades reuse the Deployment's recorded database endpoint, group, Secret reference and reader account host. They do not require a DBA ticket, read secret values, or touch grants. For a legacy manually applied Deployment, use catalog **install** first to validate and record those settings. Roll back a workload change with `kubectl --context "$context" -n "$ns" rollout undo deployment/bmconhub-catalog` and verify health.

If provisioning stops halfway, retry **install with the same inputs**. Credentials are durably retained before their SQL accounts are created. Missing grants can be reapplied; an existing account with an unknown/mismatched password, unexpected privileges, or different TLS policy is reported rather than reset. A failed rollout does not erase the credentials or metadata. Correct the reported prerequisite and retry.

Rotation is explicit. For example, to rotate the reader without interrupting the old pod, install the same release with **both** `--reader-user bmconhub_reader_b` and `--reader-secret bmconhub-metadata-reader-b`; keep the writer inputs unchanged. To rotate the publisher, choose a new `--writer-user` and new `--writer-file` or empty dedicated `--writer-vault`; use that same store for the next publication. Verify the new login from its actual consumer before retiring the previous SQL login and secret through the DBA/cluster administrator. Upgrades never perform rotation. Change a CA bundle explicitly with the database/cluster administrator rather than letting an ordinary install replace an existing trust anchor.

To remove the UI use `scripts/uninstall.sh catalog "${target[@]}"` (preview with `--check`). This removes the catalog Deployment and Service only. It retains the namespace, Secret, CA, publisher store, database and publication history for recovery or reinstall. Remove the optional host socket import and tmpfiles rule only when no longer used. No registry reinstall or certificate change is needed.
