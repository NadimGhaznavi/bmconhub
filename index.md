---
title: "Publish and pull container images"
layout: single
classes: wide
author_profile: true
lang: en
locale: en-US
language_name: English
translation_key: bmconhub-home
permalink: /
---

![{{ site.title }} logo]({{ site.logo | relative_url }}){: width="144" height="144"}

Use `registry.lab.osoyalce.com` in both your Podman commands and your K3s
manifests. The registry is reachable only on the lab LAN. It authenticates
clients by certificate, so there is no username, password, or login command.

## Publish from Sally with Podman

**One-time setup:** As the user who runs Podman, place the IPA CA certificate
(`ca.crt`), Sally's authorized publisher certificate (`client.cert`), and its
private key (`client.key`, mode `0600`) in
`~/.config/containers/certs.d/registry.lab.osoyalce.com/`.

Build from the publishing project's clean GitHub **release tag** and use that exact tag for the image. Follow the project's versioned operator runbook, then [verify the push digest and record the release, source commit and runbook](https://github.com/NadimGhaznavi/bmconhub/blob/main/docs/catalog-operations.md#publish-and-record-provenance). Only Sally publishes, and only Wintermute accepts writes. Never overwrite a published release tag.

## Pull on a K3s node

**One-time setup on each schedulable node:** Install that node's authorized
reader certificate and private key as `/etc/rancher/k3s/bmconhub/client.crt` and
`/etc/rancher/k3s/bmconhub/client.key` (key readable only by root). Ensure the
IPA CA is at `/etc/ipa/ca.crt`. Merge the [registry mirror and TLS entries](https://github.com/NadimGhaznavi/bmconhub/blob/main/deploy/k3s/registries.yaml)
into `/etc/rancher/k3s/registries.yaml`, keeping any other registry entries.
Restart the local service: `sudo systemctl restart k3s` on a server or
`sudo systemctl restart k3s-agent` on an agent.

To verify the pull, run this on a configured node with the exact tag you pushed:

```sh
sudo k3s crictl pull registry.lab.osoyalce.com/bmdynip:1.0.0
```

Use the same reference in the workload's container list:

```yaml
containers:
  - name: bmdynip
    image: registry.lab.osoyalce.com/bmdynip:1.0.0
    imagePullPolicy: IfNotPresent
```

K3s tries Wintermute first, then the read-only replica on Neuromancer. No
manifest change is needed during a primary outage, but a new image is available
on the replica only after the registry sync has copied it.
