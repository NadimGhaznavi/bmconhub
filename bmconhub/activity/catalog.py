"""Join live registry entries with optional, digest-verified publication records."""
import logging

from pymysql import MySQLError

from bmconhub.constants.DCatalog import DCatalog
from bmconhub.entity.publication import DIGEST
from bmconhub.interface.registry import RegistryError


def matches_digest(registry, name, manifest, wanted, seen):
    digest, body = manifest
    if digest == wanted or body.get("config", {}).get("digest") == wanted:
        return True
    if digest in seen:
        return False
    seen.add(digest)
    for descriptor in body.get("manifests", []):
        child = descriptor.get("digest", "")
        if child == wanted:
            return True
        nested = registry.manifest(name, child)
        if nested and matches_digest(registry, name, nested, wanted, seen):
            return True
    return False


class Catalog:
    def __init__(self, registry, metadata):
        self.registry = registry
        self.metadata = metadata

    def health(self):
        states = {"http": "ok"}
        for name, probe, errors in (
            ("registry", self.registry.health, (RegistryError,)),
            ("db-server", self.metadata.health, (MySQLError, OSError, ValueError, KeyError)),
        ):
            try:
                probe()
                states[name] = "ok"
            except errors:
                logging.warning("%s health check failed", name)
                states[name] = "error"
        return {"status": "error" if "error" in states.values() else "ok", "components": states}

    def browse(self, query, selected):
        view = dict(images=[], tags=[], archived=[], registry_error=False, db_error=False, missing=False)
        # Accept either a raw incident digest or the pullable registry/name@digest form.
        reference = query.removeprefix("docker-pullable://").removeprefix("containerd://")
        image_ref, separator, candidate = reference.rpartition("@")
        digest = candidate if DIGEST.fullmatch(candidate) else None
        scoped = image_ref.removeprefix(DCatalog.REGISTRY + "/") if separator and digest else None
        try:
            images, releases = self.metadata.read(repository=selected or scoped, lookup_digest=bool(digest))
        except (MySQLError, OSError, ValueError, KeyError):
            logging.warning("Catalog metadata unavailable or invalid")
            images, releases = {}, {}
            view["db_error"] = True

        live = set()
        try:
            names = self.registry.repositories()
            if selected and selected not in names:
                view["missing"] = True
            for name in names:
                if (selected and name != selected) or (scoped and name != scoped):
                    continue
                description, owner, notes = images.get(name, ("", "", ""))
                if not selected and not digest and query.casefold() not in f"{name} {description} {owner}".casefold():
                    continue
                if not digest:
                    view["images"].append(dict(name=name, description=description, owner=owner, notes=notes))
                if not selected and not digest:
                    continue
                for tag in self.registry.tags(name):
                    manifest = self.registry.manifest(name, tag)
                    if manifest is None:  # A tag was removed during enumeration.
                        continue
                    top = manifest[0]
                    if digest and not matches_digest(self.registry, name, manifest, digest, set()):
                        continue
                    release = releases.get((name, tag))
                    mismatch = release is not None and release.digest != top
                    view["tags"].append(dict(name=name, tag=tag, digest=top, mismatch=mismatch,
                                             release=None if mismatch else release))
                    live.add((name, tag, top))
        except RegistryError:
            logging.exception("Registry inventory incomplete")
            view["registry_error"] = True
        if digest:
            view["archived"] = [
                r for r in releases.values() if r.digest == digest and (not scoped or r.repository == scoped)
                and (not selected or r.repository == selected) and (r.repository, r.tag, r.digest) not in live
            ]
        return view
