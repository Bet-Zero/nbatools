"""The agreement is committed in Git. Never import code or trust terms from a website."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREDECESSOR = "e1aee1a1f03a52a462ee367bae4a2e8894854862"
CONTRACT = "contracts/website-updater.json"


def revision(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Expected a full lowercase commit SHA")
    return value


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def blob(commit, path):
    entry = git("ls-tree", revision(commit), "--", path)
    if not entry.startswith(b"100644 blob "):
        raise ValueError(f"Missing or unsafe release file {path}")
    return git("show", f"{commit}:{path}")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate release key")
    return result


def document(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


@dataclass(frozen=True)
class Contract:
    format: int
    website_accepts: tuple[int, ...]

    @classmethod
    def parse(cls, raw):
        data = document(raw)
        if not isinstance(data, dict) or set(data) != {"format", "website_accepts"}:
            raise ValueError("Unexpected website and updater contract")
        version, accepted = data["format"], data["website_accepts"]
        if (
            not isinstance(accepted, list)
            or any(type(v) is not int or v < 1 for v in (version, *accepted))
            or len(set(accepted)) != len(accepted)
            or version not in accepted
        ):
            raise ValueError("Invalid website and updater versions")
        return cls(version, tuple(accepted))


def contract(sha):
    return Contract.parse(blob(sha, CONTRACT))


def history(main, *releases):
    """Bound *both* releases to the first-parent line at the authenticated event."""
    for sha in releases:
        revision(sha)
    line = git("rev-list", "--first-parent", revision(main)).decode().splitlines()
    if PREDECESSOR not in line:
        raise ValueError("Missing release baseline or incomplete main history")
    eligible = line[: line.index(PREDECESSOR) + 1]
    if any(sha not in eligible for sha in releases):
        raise ValueError("Release outside eligible main history")
    return eligible


def accepted(website):
    # The exception is for exactly one deployed reader. A legacy updater has
    # no contract and cannot authorize a website deployment.
    return (1,) if website == PREDECESSOR else contract(website).website_accepts


def compatible(website, updater):
    if contract(updater).format not in accepted(website):
        raise ValueError("Incompatible website and updater")
