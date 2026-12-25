"""Canonical publication identifiers; GitHub links never point to a moving branch."""
from dataclasses import dataclass
from pathlib import PurePosixPath
import re
from urllib.parse import quote

DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
NAME_PART = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
REPOSITORY = re.compile(rf"{NAME_PART}(?:/{NAME_PART})*")


@dataclass(frozen=True)
class Publication:
    repository: str
    tag: str
    digest: str
    github_project: str
    git_commit: str
    runbook_path: str

    def __post_init__(self):
        path = PurePosixPath(self.runbook_path)
        if not (REPOSITORY.fullmatch(self.repository) and TAG.fullmatch(self.tag)
                and DIGEST.fullmatch(self.digest)
                and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", self.git_commit)
                and re.fullmatch(r"[\w-]+/[\w.-]+", self.github_project, re.ASCII)
                and self.github_project.split("/")[1] not in {".", ".."}
                and path.parts and not path.is_absolute() and ".." not in path.parts
                and path.as_posix() == self.runbook_path):
            raise ValueError("Invalid publication identifiers or runbook path")

    @property
    def project_url(self):
        return "https://github.com/" + self.github_project

    @property
    def runbook_url(self):
        return f"{self.project_url}/blob/{self.git_commit}/{quote(self.runbook_path)}"
