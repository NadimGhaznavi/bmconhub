# Container troubleshooting

Publish a release on Sally with `scripts/publish-container.sh TAG`. Use
the exact GitHub tag. Set `BMCONHUB_RECORDER` to the absolute executable
path of BMConHub's `scripts/record-publication` with its Python environment
active. Keep the existing publisher certificate, key, CA and writer
credential in their private stores. Use the default recorder credential
file unless the site provides a configured recorder command.

## Diagnose a failed release

| Last completed stage | Evidence and recovery |
| --- | --- |
| Checkout | Compare the remote tag's commit with the expected release. Inspect that commit's container.json, Containerfile and this document. |
| Tests or build | Check the released test command, pinned inputs and target platform. The test copy is separate from the image context. |
| Smoke test | Check the image entry point with the configured arguments, no network and a read-only root. |
| Push | Inspect the release receipt and the registry manifest. Never overwrite an existing tag or invent a lost digest. |
| Pull or record | Restore access to the registry or catalog and repeat the publication command. A matching receipt skips the build and push. |

Receipts live on Sally in
`~/.local/state/bmconhub/publications/REPOSITORY/TAG/`. Match the commit,
platform and timestamp in `build-inputs`, the Podman version and the digest
against the catalog. A missing or conflicting receipt requires reconciliation
with the original publication evidence. Report failures without secrets.

## Resource troubleshooting

Run `scripts/install.sh --check` or `scripts/uninstall.sh --check` as the
resource owner. For a database, supply `--dba-file` with the private MariaDB
client options file. Check the target, account host, ownership markers,
mounts and effective permissions before retrying. Preserve credentials
outside the resource tree. Uninstall permanently destroys the entire owned
database and resource directory. Quiesce the application separately first.

Plain uninstall preserves credentials. Verify the original manifest and
preview `scripts/uninstall.sh --decommission --check` before permanent
retirement. The same command without `--check` requires project-name
confirmation and revokes owned credentials last. Keep external issuers,
the operator login and shared infrastructure outside this operation.
