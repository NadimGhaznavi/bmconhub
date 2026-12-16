---
title: Containerization
lang: en
locale: en-US
language_name: English
component_id: "bmforge.containerization"
spec_version: "0.2.0"
spec_status: "draft"
translation_key: bmforge-component-containerization
---

**Component ID** `{{ page.component_id }}` · **Specification** `{{ page.spec_version }}` ({{ page.spec_status }})

Select `bmforge-containerization` independently. Sally builds an image from
an existing GitHub release tag, publishes it to BMConHub and records its
provenance. Publication never provisions or uninstalls resources.
This skill has no K3s client, workload lifecycle or deployment step.

## Project files

The pinned bundle contains the files in `components/templates/containerization/`.
Copy the three container scripts unchanged. Make the shell scripts executable. The
project owns the following inputs and supplies its own Containerfile.

| Project file | Purpose |
| --- | --- |
| `container.json` | One GitHub `owner/project`, lowercase image repository, platform, test command, smoke arguments, initial non-secret configuration and optional database |
| `Containerfile` and `.containerignore` | Digest-pinned base, locked dependencies, explicit runtime payload, unprivileged entry point and no credentials or developer files |
| `docs/container.md` | Diagnostic runbook linked to the exact source commit in the catalog |
| `scripts/container_tool.py` | Standard implementation and literal component marker |
| `scripts/publish-container.sh`, `scripts/provision.sh` | Publish a release or provision resources for an existing login |
| Project lifecycle wrappers | Install, check upgrades and uninstall through `bmforge-installation` |

The release recipe supplies `test` as a complete argument array and `smoke` as
arguments to the image entry point. Neither undergoes shell expansion. Use
`linux/amd64` or `linux/arm64` for a single target architecture. Provide any
test setup in the project's ordinary test command. Keep the runbook for
diagnosis. An operator should never have to replay its internal steps.

For upgrades, compare the project's scripts with the prior pinned files,
resolve any drift, then replace all three from the approved pin and test.
Project-owned inputs stay separate. No dependency on an installed BMForge
package, per-project forks or automatic upgrades.

## Publish on Sally

Use the existing BMConHub publisher identity and protected mTLS files under
`~/.config/containers/certs.d/registry.lab.osoyalce.com/`. Set
`BMCONHUB_RECORDER` once to the absolute executable path of the existing
`scripts/record-publication` CLI with its dependencies on the publisher's
interpreter path. Use its provisioned writer credential. The default file
is `~/.config/bmconhub/publisher.json`. Keep DBA credentials out of builds.
Use trusted releases only. Run from the project with one command.

```sh
scripts/publish-container.sh v1.2.3
```

1. Lock the repository and exact tag in Sally's BMConHub receipt directory.
   Clone the GitHub release tag into temporary build space. Verify the tag's
   commit, clean checkout, project, image repository and required files. The
   release script publishes Git tags. No separate GitHub release object is required.
2. Check the registry over mTLS. Only HTTP 404 permits a new build. Run the
   released tests in a separate copy. Build the clean tree with Podman, OCI
   source, version and revision labels and the commit timestamp. Smoke-test
   the resulting image ID read-only, with networking disabled.
3. Save build inputs and Podman version. Recheck tag absence and push that
   tested ID with a digest receipt. Every publisher on Sally must share the
   same lock. Registry checks cannot exclude an unrelated writer.
4. Pull by digest and call the existing BMConHub recorder with checkout,
   repository, tag, digest, GitHub project and runbook. The recorder verifies
   the live tag digest and provenance before writing. Report the immutable
   reference only after success. Never edit the registry or catalog directly.

A failed command exits nonzero. Repeating the command after a catalog outage
uses the matching receipt in
`~/.local/state/bmconhub/publications/REPOSITORY/TAG/`, skips building and
pushing and repeats verification and recording. Reconcile unknown existing
tags, missing evidence or changed inputs manually. Never overwrite a tag.

## Install and uninstall

Run independently on the Linux host as the resource owner. The resource
directory is `~/.local/share/bmcontainers/REPOSITORY/`. It holds a private
`data/` directory, initial `conf/REPOSITORY.json` and an ownership marker.
Provisioning preserves existing settings and data. External credentials
remain in their original private stores. Never place credentials in this
tree or the recipe.

```sh
scripts/install.sh --check
scripts/install.sh
scripts/upgrade.sh --check
scripts/uninstall.sh --check
scripts/uninstall.sh --decommission --check
```

Set `database` to `null` for a filesystem-only project. For a dedicated
MariaDB schema, replace that value with an object like this one.

```json
{
  "name": "example",
  "host": "db.lab.osoyalce.com",
  "account_host": "192.0.2.4"
}
```

Use the [installation lifecycle]({{ site.baseurl }}{% link pages/component-installation.md %})
with `CONTAINER_RESOURCES = True`. Match the repository to the credential
project. For a database, declare the same three fields in one `mariadb`
entry in [credentials.json]({{ site.baseurl }}{% link pages/component-credentials.md %}).
Supply `--dba-file /absolute/path/to/private.cnf` on install, provisioning
and uninstall, including previews. Use operator-owned mode 0600 options
with the CA and DBA login outside the resource tree. Require schema,
grant and login visibility and only the necessary management privileges.

Install provisions or verifies the login first. The resource helper creates
the dedicated schema with `utf8mb4` and `utf8mb4_unicode_ci`, records ownership
and grants SELECT, INSERT, UPDATE and DELETE. Use a lowercase alphanumeric
schema name beginning with a letter to avoid grant wildcards. Table definitions
and migrations belong to the application. `scripts/provision.sh` runs only
the resource step with an existing login. Upgrade checks the existing
resource identity and credential delivery without provisioning or changing
the workload.

**Uninstall destroys the dedicated database and all owned files.** Stop
writers and unmount separately. Check the inventory, then run
`scripts/uninstall.sh`. It validates ownership, revokes the schema grants,
drops the database and deletes the private tree. It preserves credentials
for reuse. Only `scripts/uninstall.sh --decommission` also retires the login
and other owned credentials after confirmation, including after prior removal.
Never remove shared schemas or unowned paths. Investigate mismatched markers
or partial failures before retrying. No publication or workload command
may trigger removal.

## Approved runtime modules

The scripts use Python 3.10+ on Linux with `argparse`, `fcntl`, `json`,
`os`, `pathlib`, `re`, `shutil`, `subprocess`, `sys` and `tempfile`.
External commands are POSIX sh and dirname, Git, curl, Podman, the project's
test command, BMConHub's existing recorder CLI, and the MariaDB client only
when a database is selected. No runtime imports from BMForge or BMConHub.
Ask before extending the inventory.

## Acceptance checks

1. Attach the skill alone, verify every pinned file offline and detect
   template drift. Preserve project code and leave release tooling unchanged.
2. Test a tagged checkout, the actual entry points, smoke failure and
   rejection of missing tags, unknown registry state or mismatched receipts.
3. Simulate a recorder outage. A repeat must record the original digest
   without a second build or push. Confirm that publication never provisions.
4. Prove both checks are read-only. Provision twice, retain edited settings,
   uninstall twice, verify the entire owned database and tree are gone, then
   reprovision using the retained login. Refuse unowned paths and schemas. Verify delayed decommission and cancellation.
5. In a separately authorized disposable environment, verify the pinned image,
   live registry digest, catalog links, MariaDB grants, deletion and credential
   reuse. Report simulated checks separately from live verification.
