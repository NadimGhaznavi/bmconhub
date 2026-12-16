# BMConHub

A LAN-only Bear & Moose container registry for K3s. Sally publishes to
`registry.lab.osoyalce.com` on Wintermute. Both K3s nodes pull using that same
image name, trying Wintermute first and Neuromancer second. Neither registry
depends on K3s or a shared disk.

[Quick guide: publish and pull container images](https://nadimghaznavi.github.io/bmconhub/)

The **[image catalog and operator runbook](docs/catalog-operations.md)** covers browsing repositories, resolving a K3s digest to the exact source and build instructions, publishing from Sally, and deploying the read-only dashboard to K3s. The registry remains authoritative; MariaDB stores optional metadata. On Sally, `scripts/install.sh catalog --help` lists credential provisioning and deployment options. Routine catalog upgrades use `scripts/upgrade.sh catalog` without DBA credentials. The primary/replica installation below is independent.

These DNS entries must already exist for IPv4 and IPv6 zones.

| Host | FreeIPA DNS names | Role |
| --- | --- | --- |
| Wintermute | `registry.lab.osoyalce.com`, `registry-primary.lab.osoyalce.com` | Publish and pull |
| Neuromancer | `registry-replica.lab.osoyalce.com` | Pull only, including when Wintermute is offline |

[Release and recovery on Sally](docs/container.md) · [Design and verification by operator goal](docs/up/README.md)

## Install the registry backend

On **each** server, mount its own disk at `/exports/disk1` and install Podman
with the rootful Quadlet system generator, systemd, Python 3.10+ and curl.
From a BMConHub checkout, run **one** role:

On both systems:

```sh
sudo apt update
sudo apt install podman systemd python3 curl
```

Then validate the environments and configure the machines:

```sh
# Wintermute
sudo scripts/install.sh --role primary --check
sudo scripts/install.sh --role primary

# Neuromancer
sudo scripts/install.sh --role replica --check
sudo scripts/install.sh --role replica
```

The installer creates `/exports/disk1/bmconhub-registry`, installs the
backend under `/opt/prod/bmconhub`, starts `bmconhub-registry.service`, and
checks the API. systemd starts it on boot only with the disk mounted.
Caddy connects to host loopback port **52000**; Distribution 3 listens on
**52000** inside the container. Neuromancer mounts its image store read-only
inside Podman; host-side rsync can still write it.

## Generate FreeIPA certificates

Use the lab's FreeIPA certificate enrollment process. Issue each Caddy host a
server certificate with **all DNS names for that host** in its SANs. Issue
three separate TLS **client** certificates: the publisher on Sally and one
reader per K3s node. Keep private keys on their respective machines.

## Install Caddy certificates

On each Caddy host put its server chain and key in
`/etc/caddy/bmconhub/server.crt` and `server.key` (key readable by Caddy,
not world-readable). Use the existing IPA trust bundle at `/etc/ipa/ca.crt`.
Copy [the access policy](deploy/caddy/access.caddy.example) to
`/etc/caddy/bmconhub/access.caddy`. Replace `LAB_CIDR` with your actual
LAN subnet(s) and the three fingerprint placeholders with the **lowercase
SHA-256 hex digest of each client certificate**, no colons. For example:

```sh
openssl x509 -in client.crt -outform DER | sha256sum
```

Use the first field. Only public fingerprints need to be shared. On client
certificate renewal, update the fingerprint on both Caddy hosts and reload.

Add **one** site import to the existing Caddyfile on each machine:
`import /opt/prod/bmconhub/deploy/caddy/primary.caddy` on Wintermute or
`import /opt/prod/bmconhub/deploy/caddy/replica.caddy` on Neuromancer.
Validate the whole Caddyfile, then reload the existing service:

```sh
sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl reload caddy
```

The policy uses the direct LAN peer address and a verified client certificate;
an unrelated IPA-issued certificate gets no access. Only Sally's certificate
can publish and only on Wintermute. The replica only forwards GET and HEAD
from node certificates. No registry passwords, token service, or live LDAP
lookup. Do not expose the backend port to the LAN.

## Publish from Sally

Put the IPA CA, publisher certificate and private key in the Podman user's
`~/.config/containers/certs.d/registry.lab.osoyalce.com/` as `ca.crt`,
`client.cert` and `client.key` respectively. Keep the key mode 0600.

Use the publishing project's tagged operator runbook and the [publish, verify and record procedure](docs/catalog-operations.md#publish-and-record-provenance). Never reuse a release tag for another build.

## Pull from K3s

On every schedulable node, put **that node's own** client certificate and key in
`/etc/rancher/k3s/bmconhub/client.crt` and `client.key` (key root-only). Merge
[the mirror and TLS entries](deploy/k3s/registries.yaml) into the existing
`/etc/rancher/k3s/registries.yaml`; don't replace unrelated registry entries.
Restart the local K3s service (`k3s-agent` on agents, `k3s` on servers) for the
change to take effect. A workload still uses the canonical name:

```yaml
containers:
  - name: bmdynip
    image: registry.lab.osoyalce.com/bmdynip:1.0.0
    imagePullPolicy: IfNotPresent
```

## Copy images to Neuromancer

Add [sync-registry](scripts/sync-registry) to your Wintermute directory-sync
job. Run it when no push or registry garbage collection is in progress. The cron
account needs local read access, a known SSH host key for Neuromancer, and
noninteractive SSH as an account with write access to the replica directory
(select the remote user/key via SSH config). Install rsync on both machines.
For example, in the account's crontab:

```cron
15 3 * * * /usr/bin/flock -n /tmp/bmconhub-registry-sync.lock /opt/prod/bmconhub/scripts/sync-registry
```

The script verifies the mount on **both** ends and copies one way. It does
not delete destination-only files; pruning old images on the replica is a
separate maintenance decision. No push failover: if Wintermute goes down,
new images since the last successful copy may be missing. For planned
maintenance, run the sync and check its exit status first.

## Prove fallback without a cached image

1. Publish a fresh test image/version from Sally that Neuromancer's containerd
   has never pulled. Run the sync on Wintermute. Check that the tag is absent
   from `sudo k3s crictl images` on Neuromancer.
2. During a planned Wintermute outage (or with its registry HTTPS endpoints
   temporarily unreachable from Neuromancer), run on Neuromancer:
   `sudo k3s crictl pull registry.lab.osoyalce.com/bmdynip:1.0.0`, substituting
   the fresh image you published. Use an image with a new layer to verify blob
   transfer as well as manifest resolution.
3. Confirm success by canonical name while the primary is unavailable; restore
   Wintermute. No DNS edit, role promotion, or manifest change is needed.

## Upgrade or remove

Run `sudo scripts/upgrade.sh` from the updated checkout on each registry host;
it keeps the installed role and disk data. To update the cached upstream
Distribution image within major version 3, pull `docker.io/library/registry:3`
with rootful Podman before the upgrade. For removal, first remove this site's
import from Caddy and validate/reload it. Remove its cron or client mirror
entries where appropriate, then run `sudo scripts/uninstall.sh`. Both commands
accept `--check`. Uninstall leaves certificates, shared service configurations
and the image disk alone.

## Local checks

For catalog tests, create a Python 3.13 virtual environment and install the [locked dependencies](deploy/catalog/requirements.txt) as shown in the [runbook](docs/container.md#prepare-the-recorder-once), then run `python -B -m unittest discover -s tests -v`. To include the live local
integration test, set `BMCONHUB_TEST_REGISTRY` to an absolute Distribution 3
executable path and have Caddy, OpenSSL and rsync on PATH. It publishes a small
OCI manifest and blob over mTLS, syncs disposable stores, stops the primary,
and reads both objects through the replica. It does not modify system services
or substitute for the K3s fallback test above.

Upstream references: [Distribution configuration](https://distribution.github.io/distribution/about/configuration/),
[Podman Quadlet](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html),
[Caddy client TLS](https://caddyserver.com/docs/caddyfile/directives/tls),
[K3s private registries](https://docs.k3s.io/installation/private-registry).
