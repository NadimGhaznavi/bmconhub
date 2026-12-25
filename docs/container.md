# Publish BMConHub from Sally

Sally builds the read-only dashboard for K3s. Use the exact GitHub tag from the publishing project. The [recipe](../container.json) selects `NadimGhaznavi/bmconhub`, repository `bmconhub`, and `linux/amd64`. Verify the target on both nodes with `kubectl get nodes -L kubernetes.io/arch`. A different architecture requires a new reviewed recipe and release, not a local override.

## Prepare the recorder once

Use Sally's existing Podman, Git, curl, Python 3.13 with venv, and registry mTLS files. No new certificate is needed. Use an operator-managed BMConHub tools checkout on Sally. From its root, prepare an interpreter for the [publication recorder](../scripts/record-publication) and export its absolute executable path:

```bash
python3.13 -m venv "$HOME/.local/share/bmconhub-recorder-venv"
source "$HOME/.local/share/bmconhub-recorder-venv/bin/activate"
python -m pip install --only-binary=:all: --require-hashes -r deploy/catalog/requirements.txt
python -m pip check
export BMCONHUB_RECORDER="$PWD/scripts/record-publication"
```

Keep this environment active when invoking the publisher. On subsequent sessions reactivate it and set the recorder path again. The [catalog installer](catalog-operations.md#provision-catalog-credentials-on-sally) provisions a separate metadata writer; it does not change Sally's registry identity. The recorder defaults to the publisher's private credential file. If provisioned in a private IPA user vault, set `BMCONHUB_WRITER_VAULT` to that vault name and use the same Kerberos principal; for an alternate file, set `BMCONHUB_WRITER_FILE` to its path **instead**. Leave legacy `DB_USER` and `DB_PASSWORD` unset for default file selection.

## Publish, reproduce and diagnose

From the publishing project's checkout, run:

```bash
read -rp 'Existing GitHub release tag: ' tag
(
  set -e
  build_tmp=$(mktemp -d)
  trap 'rmdir -- "$build_tmp"' EXIT
  setfacl -d -m u::rwx,g::rx,o::rx "$build_tmp"
  TMPDIR="$build_tmp" scripts/publish-container.sh "$tag"
)
```

On Sally, use a filesystem with POSIX ACL support for this temporary directory. Its **access** mode stays 0700; the **default** ACL makes the cloned source readable inside the image. Without it the publisher’s private umask can leave copied modules at 0600 under root-owned 0700 directories: tests pass on the host, but the unprivileged image fails its import smoke test. Do not change permissions on Sally’s home, certificates, credential stores or receipts.

The publisher clones the tag and verifies its commit, then runs [the tagged tests](../scripts/test-release.sh) in a separate copy. The [Containerfile](../Containerfile) pins the base by digest and the [wheel lock](../deploy/catalog/requirements.txt) pins application dependencies by hash. Podman builds with the commit timestamp and OCI source, version and revision labels. It smoke-tests the built image ID on a read-only filesystem without networking, pushes that ID, pulls by digest, then records the live tag digest, commit and this runbook. Success ends with a pullable immutable reference.

| Failure or question | What to inspect |
| --- | --- |
| No tag / wrong checkout | Check the exact tag on GitHub. Do not substitute a branch, local version or `latest`. |
| Test, build or smoke failure | In a clean checkout of that tag run `sh scripts/test-release.sh`; match the target architecture, base digest and wheel lock. For strict offline tests supply the locked wheels through pip's local wheelhouse configuration. |
| Registry rejects lookup or push | Check Sally's existing publisher cert, key and CA and the primary endpoint. Only a confirmed 404 permits a new build. |
| Recorder down after push | Restore database/recorder access and rerun the same command. A matching receipt verifies, pulls and records the original digest without rebuilding. |
| Tag exists with no receipt or disagrees with the record | Stop. Compare the original publication evidence; do not overwrite the tag, invent a digest or replace a provenance row. |
| Reproducing an incident | Start with the digest shown by K3s. Follow the catalog to the exact commit and its version of this runbook. Compare the commit, platform, timestamp, Podman version and digest with Sally's receipt. A rebuild alone is not evidence of byte-identical output. |

Receipts are under `~/.local/state/bmconhub/publications/bmconhub/TAG/`. All Sally publishers for the same repository/tag must use the same receipt directory and lock. The local lock cannot serialize unrelated external writers.

## Resource ownership

The running K3s catalog has **no private data directory or dedicated schema**. Its metadata reader and Sally's writer use a service shared by all publishing projects. This is why the [recipe](../container.json) has `database: null`: granting the generic database profile access to that schema would broaden privileges and make its history a deletion target. Deploy, upgrade or remove the UI via the [catalog lifecycle](catalog-operations.md#deploy-verify-upgrade-remove), not the generic resource helper.

If an operator has used `scripts/provision.sh` for a local container resource tree, use the same unprivileged owner and `scripts/{install,upgrade,uninstall}.sh container-resources --check` to preview the corresponding operation. Install and provision both preserve edited settings. Plain uninstall removes only the marked local tree and preserves credentials. Adding `--decommission` to uninstall requires typing the project name, and covers only credentials in the [resource profile declaration](../credentials.json), currently none. It does not retire the catalog SQL accounts, shared registry, IPA identities or release receipts. Neither Sally nor either K3s node needs to provision this tree to publish or run the catalog.

## Preparing a new Git tag

Image publication consumes a tag; it does not create or move one. For an authorized **source release**, [the release script](../scripts/new-release.sh) uses BMForge's `feat/maint-*` → `dev` → `main` branch sequence. See the [pinned branch setup](../.agents/skills/bmforge-project/references/release-setup.md) before the first release. Run `scripts/new-release.sh --help` for arguments; a real invocation updates the version, changelog, branches and remote tag. Only after that tag exists should Sally run the publisher.
