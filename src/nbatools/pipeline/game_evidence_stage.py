"""One optional object in the *existing* candidate. No publication or pointer writer."""

import tempfile
from dataclasses import dataclass
from pathlib import Path

from nbatools.data.game_evidence import MAX_INDEX_BYTES, ROOT, GameIndex, decode, index_path, inputs
from nbatools.data.generation_manifest import GenerationFile
from nbatools.data.qualified_slices import directory
from nbatools.pipeline.game_renewal import digest


def _destination(stage, path):
    file = stage / path
    if any(p.is_symlink() for p in (stage, stage / "metadata", stage / ROOT, file)):
        raise ValueError("Refusing linked evidence paths")
    return file


def predecessor(stage, before, season, kind, *, restore=None):
    """Read the authenticated parent copy before replacing it in a disposable stage."""
    name = index_path(season, kind)
    entry = before.get(name)
    path = _destination(stage, name)
    if entry is None:
        if restore is None and path.exists():
            raise ValueError("Unexpected parent evidence")
        return None
    if entry.size_bytes > MAX_INDEX_BYTES:
        raise ValueError("Oversized parent evidence")
    if restore is None:
        if path.stat().st_size != entry.size_bytes:
            raise ValueError("Unexpected parent evidence")
        raw = path.read_bytes()
    else:
        # A restored active ZIP contains the successor. Read its one retained
        # predecessor from the private cache using the trusted base manifest.
        raw = restore({"sha256": entry.sha256, "bytes": entry.size_bytes})
    if len(raw) != entry.size_bytes or digest(raw) != entry.sha256:
        raise ValueError("Parent evidence differs from the approved manifest")
    value = decode(raw)
    if (value.season, value.season_type) != (season, kind):
        raise ValueError("Wrong parent competition")
    if any(before[path].sha256 != sha for path, sha in _dependencies(value).items()):
        raise ValueError("Parent evidence does not match its own competition")
    return value


def _dependencies(index):
    scope = index.season, index.season_type
    return {
        (directory(*scope) / path).as_posix(): sha
        for path, sha in zip(
            inputs(*scope), (index.team_sha256, index.schedule_sha256), strict=True
        )
    }


@dataclass(frozen=True)
class Change:
    """A content-bound delta, usable both for preparation and independent replay."""

    name: str
    prior: str | None
    raw: bytes

    @classmethod
    def plan(cls, index: GameIndex, before):
        raw = index.encode()
        decode(raw)
        name = index_path(index.season, index.season_type)
        parent = before.get(name)
        return cls(name, parent.sha256 if parent else None, raw)

    @property
    def changed(self):
        return self.prior != digest(self.raw)

    @property
    def hashes(self):
        return {self.name: digest(self.raw)}

    def _bound_inputs(self):
        value = decode(self.raw)
        scope = value.season, value.season_type
        if self.name != index_path(*scope):
            raise ValueError("Wrong evidence destination")
        return _dependencies(value)

    def install(self, stage):
        """Single-writer private scratch only. Re-entry after atomic replacement is safe."""
        if stage.absolute() != stage.resolve() or stage.parent.name == "generations":
            raise ValueError("Install only in a disposable stage outside retained generations")
        for name, expected in self._bound_inputs().items():
            if digest((stage / name).read_bytes()) != expected:
                raise ValueError("Candidate inputs changed before evidence installation")
        path = _destination(stage, self.name)
        if path.exists() and path.stat().st_size > MAX_INDEX_BYTES:
            raise ValueError("Unexpected evidence size in stage")
        observed = digest(path.read_bytes()) if path.exists() else None
        if observed == digest(self.raw):
            return
        if observed != self.prior:
            raise ValueError("Evidence predecessor changed in stage")
        path.parent.mkdir(parents=True, exist_ok=True)
        # A stopped writer leaves no extra files inside the manifest inventory.
        with tempfile.TemporaryDirectory(dir=stage.parent, prefix=".game-evidence-") as tmp:
            complete = Path(tmp) / "candidate"
            complete.write_bytes(self.raw)
            complete.replace(path)

    def verify(self, before, after, *, base):
        """Check the planned reuse manifest. Caller must still verify every core change."""
        parent = before.get(self.name)
        if self.prior != (parent.sha256 if parent else None) or any(
            p not in after or after[p].sha256 != h for p, h in self._bound_inputs().items()
        ):
            raise ValueError("Unexpected evidence inventory or generation inputs")
        return _verify(before, after, base, self.name, len(self.raw), digest(self.raw))


def verify_recorded(before, after, *, base, receipt, observation):
    """Check the pins in an independently authenticated monitor or chain receipt.

    The handoff keeps every receipt but only the active ZIP. Workers must
    additionally replay new candidates and restored active evidence offline.
    """
    scope = receipt["season"], receipt["season_type"]
    name = index_path(*scope)
    proof = observation["research"]
    parent = before.get(name)
    pin = {"bytes": parent.size_bytes, "sha256": parent.sha256} if parent else None
    if (
        proof["parent"] != pin
        or proof["revision"] != observation["source_revision"]
        or proof["through"] != receipt["through"]
        or proof["schedule"] != receipt["source_schedule_sha256"]
        or any(
            after[(directory(*scope) / path).as_posix()].sha256 != proof[key]
            for path, key in zip(inputs(*scope), ("team_sha256", "schedule_sha256"), strict=True)
        )
    ):
        raise ValueError("Archived research evidence disagrees with its source receipt")
    return _verify(before, after, base, name, proof["bytes"], proof["sha256"])


def _verify(before, after, base, name, size, sha):
    if after.keys() != before.keys() | {name} or not 0 < size <= MAX_INDEX_BYTES:
        raise ValueError("Unexpected research inventory or size")
    parent = before.get(name)
    origin = None
    if parent and (size, sha) == (parent.size_bytes, parent.sha256):
        origin = parent.storage_generation or base
    if after[name] != GenerationFile(size, sha, origin):
        raise ValueError("Research object differs from expected content or origin")
    changed = set()
    for path, old in before.items():
        if path == name:
            continue
        new = after[path]
        if (old.sha256, old.size_bytes) == (new.sha256, new.size_bytes):
            if new.storage_generation != (old.storage_generation or base):
                raise ValueError("Unchanged file borrowed from the wrong generation")
        elif new.storage_generation is not None:
            raise ValueError("Changed file may not be borrowed")
        else:
            changed.add(path)
    return changed
