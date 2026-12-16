---
name: bmforge-containerization
description: Prepare a release image for BMConHub using Podman, standard scripts, dedicated MariaDB and filesystem provisioning, and explicit resource removal that retains credentials.
---

# Containerization

Read `references/specification.md` (bmforge.containerization 0.2.0),
`references/engineering-contract.md` and the project's own instructions.
Treat the bundled assets as the pinned implementation. Skill installation
never authorizes publication, provisioning, removal or application edits.

## Adopting the skill

1. Inspect the project, existing release tags, test command, runtime inputs,
   data and credential ownership. Confirm the project, repository, platform
   and any dedicated database. Resolve conflicting paths before writing.
2. When authorized, copy all three files from `assets/scripts/` to `scripts/`
   verbatim. Set the two shell entry points executable (0755). Keep the
   Python helper beside them. Copy `assets/container.json` to the project
   root and `assets/docs/container.md` to `docs/container.md`. Customize only
   the recipe, runbook and application build inputs. Use the existing
   installation wrappers with `CONTAINER_RESOURCES = True` and declare the
   exact login in `credentials.json`. Adopt the installation and credentials
   skills explicitly for resource management in an existing application.
   Keep credentials out of files, tests, source control and build context.
3. Write the application's root `Containerfile` and `.containerignore`.
   Pin the base image by digest and dependencies by version and hash.
   Copy only required runtime files. Run as a non-root user. Match the
   recipe's offline smoke arguments to the image entry point. Ensure the
   project test command can run in an isolated copy of a clean checkout.
4. Inspect the project diff and compare script bytes to the bundle. Run the
   specification's acceptance checks in temporary fixtures. Document
   prerequisites and failure diagnosis for this application. Report what
   still requires a lab test. Never run live operations simply to test the skill.

## Keeping the standard

On an approved skill upgrade, compare installed scripts against the previous
pin first. Report drift and resolve it deliberately. Replace the three files
together from the new pin. Keep project settings and rerun the same checks.
If a requirement exceeds this contract, bring it back to BMForge rather than
adding per-project switches or a second publishing path.

Use the existing BMConHub recorder CLI only. Do not edit BMConHub or copy
its database client. Keep provisioning and destructive cleanup separate
from publishing. Only `scripts/uninstall.sh` removes owned resources. Keep
credentials unless the operator confirms `--decommission`. Runtime deployment, migration,
start/stop, health monitoring and rollback belong to a separate process.
