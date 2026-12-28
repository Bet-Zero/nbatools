"""Adversarial main history and Actions evidence. No credentials or network."""

import subprocess
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tools import release_contract as model
from tools import release_eligibility as gate
from tools import schedule_release as schedule

ROOT = model.ROOT
RAW = (ROOT / model.CONTRACT).read_bytes()
V1 = model.Contract((1,), 1, 1, 1, model.LEGACY_STORAGE_SHA256)


def test_current_tree_honors_reviewed_storage_and_ci():
    assert model.validate(RAW, lambda path: (ROOT / path).read_bytes()).writes == 1
    assert model.Contract.parse(RAW).reads == (1,)
    assert gate.hashlib.sha256((ROOT / gate.CI).read_bytes()).hexdigest() == gate.CI_DIGEST
    assert model.document((ROOT / "vercel.json").read_bytes())["git"]["deploymentEnabled"] is False


@pytest.mark.parametrize(
    "before,after",
    [
        (b'"schema": 1', b'"schema": true'),
        (b'"schema": 1', b'"schema": 2'),
        (b'"schema": 1', b'"schema": 1, "schema": 1'),
        (b'"schema": 1', b'"extra": 1, "schema": 1'),
        (b'"website"', b'"other"'),
        (b"[1]", b"[]"),
        (b"[1]", b"[1,1]"),
        (b"[1]", b"[true]"),
        (b"[1]", b"[[1]]"),
        (b"[1]", b"1"),
        (b'"writes": 1', b'"writes": 1.0'),
        (b'"writes": 1', b'"writes": -1'),
        (b'"requires_probe": 1', b'"requires_probe": null'),
        (b'"serves_probe": 1', b'"serves_probe": "1"'),
        (b'"updater"', b'"updater": {}, "updater"'),
        (b'"writes": 1', b'"writes": 1, "override": true'),
        (b'"schema"', b"broken"),
    ],
)
def test_malformed_contract(before, after):
    assert before in RAW
    with pytest.raises(ValueError):
        model.Contract.parse(RAW.replace(before, after))


def test_compatibility_is_directional():
    dual = replace(V1, reads=(1, 2))
    successor = replace(V1, writes=2)
    model.compatible(dual, V1)
    model.compatible(dual, successor)
    with pytest.raises(ValueError):
        model.compatible(V1, successor)
    with pytest.raises(ValueError):
        model.compatible(dual, replace(V1, requires_probe=2))


@pytest.mark.parametrize(
    "file,old,new",
    [
        (
            "data_source.py",
            b"entry.object_key(generation.id, rel_path.as_posix())",
            b"str(rel_path)",
        ),
        ("daily_update.py", b"previous_generation_id=parent.name", b"previous=parent.name"),
        ("daily_publication.py", b"pending_publication=", b"pending="),
        ("validation_control.py", b'"datasets"', b'"tables"'),
        ("validation_control.py", b'"key_columns"', b'"keys"'),
        ("validation_control.py", b'"home_team_id"', b'"host_team"'),
        ("schemas.py", b'"starter_position_raw"', b'"role"'),
        ("generation_manifest.py", b"REUSE_SCHEMA = 2", b"REUSE_SCHEMA = 3"),
        ("generation_manifest.py", b'"storage_generation"', b'"parent"'),
        ("data_source.py", b'"generation_id"', b'"revision"'),
        ("data_source.py", b'"metadata/active_generation.json"', b'"metadata/current.json"'),
        ("qualified_slices.py", b'"receipt.json"', b'"current.json"'),
        (
            "daily_store.py",
            b'"receipt_sha256": sha(encode(receipt))',
            b'"receipt": sha(encode(receipt))',
        ),
    ],
)
def test_format_guard_detects_real_storage_drift(file, old, new):
    def read(path):
        raw = (ROOT / path).read_bytes()
        if path.endswith("/" + file):
            assert old in raw
            return raw.replace(old, new)
        return raw

    assert model.fingerprint(read) != model.Contract.parse(RAW).storage_sha256


def test_reader_optimization_and_comments_do_not_require_worker_migration():
    def read(path):
        source = (ROOT / path).read_bytes()
        if path.endswith("/data_source.py"):
            source += b"\n\ndef warm_cache():\n    import pandas\n    return pandas\n"
        if path.endswith("/schemas.py"):
            source = source.replace(
                b"_COVERAGE_DETAIL_KEY_LIMIT = 25", b"_COVERAGE_DETAIL_KEY_LIMIT = 26"
            )
        if path.endswith("/generation_manifest.py"):
            source = source.replace(b"planned_candidate_puts", b"estimated_puts")
        return b"# revised docs\n" + source

    assert model.fingerprint(read) == model.Contract.parse(RAW).storage_sha256


@pytest.fixture
def evidence(monkeypatch):
    rules = dict(
        id=30681507,
        target="branch",
        source_type="Repository",
        source="Bet-Zero/nbatools",
        conditions={"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
        enforcement="active",
        bypass_actors=[],
        current_user_can_bypass="never",
        rules=[
            dict(type="deletion"),
            dict(type="non_fast_forward"),
            dict(type="pull_request", parameters=dict(required_approving_review_count=0)),
            dict(
                type="required_status_checks",
                parameters=dict(
                    strict_required_status_checks_policy=True,
                    do_not_enforce_on_create=False,
                    required_status_checks=[dict(context="checks", integration_id=15368)],
                ),
            ),
        ],
    )
    repo = dict(full_name="Bet-Zero/nbatools", id=1206758648)
    run = dict(
        name="Foundation",
        path=".github/workflows/ci.yml",
        workflow_id=258895111,
        status="completed",
        conclusion="success",
        event="push",
        head_branch="main",
        id=123,
        run_attempt=1,
        repository=repo,
        head_repository=repo,
    )
    job = dict(
        name="checks",
        run_id=123,
        run_attempt=1,
        status="completed",
        conclusion="success",
        steps=[
            dict(name=name, status="completed", conclusion="success")
            for name in (
                "Run make setup",
                "Run make check",
                "Run make test",
                "Run make test-web",
                "Run make build",
                "Check shipped dependencies",
            )
        ],
    )
    state = SimpleNamespace(
        rules=rules, run=run, job=job, main=None, checked=[], count=1, second=None
    )

    def api(path):
        if path.startswith("commits/"):
            return [
                dict(
                    merged_at="2026-12-28T00:00:00Z",
                    merge_commit_sha=path.split("/")[1],
                    base=dict(repo=repo, ref="main"),
                )
            ]
        if path == "rulesets/30681507":
            return rules
        if path == "git/ref/heads/main":
            tip = state.second if state.checked and state.second else state.main
            return {"ref": "refs/heads/main", "object": {"type": "commit", "sha": tip}}
        if path.startswith("actions/workflows/258895111/runs?event=push&branch=main&head_sha="):
            sha = path.split("head_sha=")[1].split("&")[0]
            state.checked.append(sha)
            return dict(
                total_count=state.count,
                workflow_runs=[dict(head_sha=sha, head_commit=dict(id=sha)) | run],
            )
        assert path == "actions/runs/123/attempts/1/jobs"
        return dict(total_count=1, jobs=[dict(head_sha=state.checked[-1]) | job])

    monkeypatch.setattr(gate, "api", api)
    return state


@pytest.mark.parametrize(
    "change",
    [
        "bypass",
        "hidden",
        "unknown",
        "wrong app",
        "any app",
        "wrong job",
        "loose",
        "create",
        "no PR",
        "no deletion",
        "force",
        "wrong branch",
        "exception",
        "disabled",
        "foreign",
        "reviewers",
    ],
)
def test_protection_is_effective_not_just_named(evidence, change):
    gate.protection()
    rules = evidence.rules
    checks = rules["rules"][-1]["parameters"]
    required = checks["required_status_checks"][0]
    actions = {
        "bypass": lambda: rules.update(bypass_actors=[dict(actor_id=1)]),
        "hidden": lambda: rules.pop("bypass_actors"),
        "unknown": lambda: rules.pop("current_user_can_bypass"),
        "wrong app": lambda: required.update(integration_id=1),
        "any app": lambda: required.pop("integration_id"),
        "wrong job": lambda: required.update(context="Foundation"),
        "loose": lambda: checks.update(strict_required_status_checks_policy=False),
        "create": lambda: checks.update(do_not_enforce_on_create=True),
        "no PR": lambda: rules["rules"].pop(2),
        "no deletion": lambda: rules["rules"].pop(0),
        "force": lambda: rules["rules"].pop(1),
        "wrong branch": lambda: rules["conditions"]["ref_name"].update(include=["main"]),
        "exception": lambda: rules["conditions"]["ref_name"].update(exclude=[gate.MAIN]),
        "disabled": lambda: rules.update(enforcement="evaluate"),
        "foreign": lambda: rules.update(source="elsewhere"),
        "reviewers": lambda: rules["rules"][2]["parameters"].update(
            required_approving_review_count=1
        ),
    }
    actions[change]()
    with pytest.raises((ValueError, KeyError)):
        gate.protection()


@pytest.mark.parametrize(
    "target,key,value",
    [
        ("run", "name", "other"),
        ("run", "event", "pull_request"),
        ("run", "event", "workflow_dispatch"),
        ("run", "workflow_id", 123),
        ("run", "path", "other.yml"),
        ("run", "head_sha", "0" * 40),
        ("run", "head_commit", dict(id="0" * 40)),
        ("run", "head_branch", "dev"),
        ("run", "repository", dict(id=2)),
        ("run", "head_repository", dict(id=2)),
        ("run", "conclusion", "failure"),
        ("run", "status", "queued"),
        ("job", "name", "Foundation"),
        ("job", "run_id", 124),
        ("job", "run_attempt", 2),
        ("job", "head_sha", "0" * 40),
        ("job", "status", "waiting"),
        ("job", "conclusion", "skipped"),
        ("job", "steps", []),
        ("step", "conclusion", "skipped"),
        ("step", "status", "waiting"),
    ],
)
def test_exact_foundation(evidence, monkeypatch, target, key, value):
    monkeypatch.setattr(gate, "blob", lambda sha, path: (ROOT / path).read_bytes())
    gate.foundation("a" * 40)
    data = evidence.job["steps"][2] if target == "step" else getattr(evidence, target)
    data[key] = value
    with pytest.raises(ValueError):
        gate.foundation("a" * 40)


@pytest.fixture
def history(tmp_path, monkeypatch, evidence):
    """A real repository with an intentionally stale tracking ref."""

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "fixture")

    def commit(path, raw):
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True, parents=True)
        if raw is None:
            target.unlink()
        else:
            target.write_bytes(raw)
        git("add", ".")
        git("commit", "-qm", "fixture")
        return git("rev-parse", "HEAD")

    for path in [*model.SURFACE, gate.CI, "vercel.json", model.CONTRACT, schedule.WORKFLOW_PATH]:
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes((ROOT / path).read_bytes())
    binding = schedule.registration(schedule.WORKFLOW.read_bytes())
    old = commit("app", b"previous")
    worker = commit("app", b"new updater")
    git("update-ref", "refs/remotes/origin/main", worker)
    registration = replace(binding, revision=worker)
    register = commit(schedule.WORKFLOW_PATH, registration.render().encode())
    site = commit("app", b"new website")
    evidence.main = site
    monkeypatch.setattr(model, "ROOT", tmp_path)
    return SimpleNamespace(
        old=old, worker=worker, register=register, site=site, commit=commit, git=git
    )


def test_release_uses_remote_registration_for_forward_and_rollback(history, evidence):
    h = history
    assert gate.qualify(h.site, None) == h.worker
    assert gate.qualify(h.old, None) == h.worker
    assert evidence.checked == [h.site, h.worker, h.old, h.worker]
    with pytest.raises(ValueError, match="registration"):
        gate.qualify(h.site, h.old)
    assert gate.qualify(h.old, h.site, migration=True) == h.site
    with pytest.raises(ValueError, match="successor"):
        gate.qualify(h.site, h.old, migration=True)
    evidence.checked.clear()
    evidence.second = h.register
    with pytest.raises(ValueError, match="Main changed"):
        gate.qualify(h.site, None)


def test_side_parent_and_stale_or_missing_main_fail_closed(history, evidence):
    h = history
    h.git("switch", "-qc", "other")
    side = h.commit("side", b"unreleased")
    h.git("switch", "-q", "main")
    h.git("merge", "-q", "--no-ff", "-m", "merge", "other")
    evidence.main = h.git("rev-parse", "HEAD")
    h.git("update-ref", "refs/remotes/origin/main", side)
    with pytest.raises(ValueError, match="history"):
        gate.qualify(side, None)
    evidence.main = "f" * 40
    with pytest.raises(gate.EvidenceError):
        gate.qualify(h.site, None)


@pytest.mark.parametrize(
    "path,raw",
    [
        (model.CONTRACT, None),
        (model.CONTRACT, b"{}"),
        (model.CONTRACT, RAW.replace(b"[1]", b"[2]")),
        (model.CONTRACT, RAW.replace(b'"writes": 1', b'"writes": 2')),
        ("vercel.json", b'{"git":{"deploymentEnabled":true}}'),
        (gate.CI, b"name: Foundation"),
        (schedule.WORKFLOW_PATH, schedule.WORKFLOW.read_bytes() + b"\n"),
    ],
)
def test_ineligible_main_releases(history, evidence, path, raw):
    evidence.main = history.commit(path, raw)
    with pytest.raises(ValueError):
        gate.qualify(evidence.main, None)


def test_only_exact_legacy_can_lack_contract(monkeypatch):
    monkeypatch.setattr(model, "git", lambda *args: b"")
    assert model.contract(model.LEGACY) == V1
    with pytest.raises(ValueError):
        model.contract("e" * 40)
    with pytest.raises(ValueError):
        model.contract(model.LEGACY[:12])
    monkeypatch.setattr(gate, "main_tip", lambda: "a" * 40)
    monkeypatch.setattr(gate, "protection", lambda: None)
    monkeypatch.setattr(
        gate,
        "registered",
        lambda sha: SimpleNamespace(revision=model.LEGACY, lineage_sha256="a" * 64),
    )
    with pytest.raises(ValueError, match="legacy"):
        gate.qualify("a" * 40, None)
    with pytest.raises(ValueError, match="legacy"):
        gate.qualify("a" * 40, "b" * 40, migration=True)


@pytest.mark.parametrize("count", [0, 2])
def test_missing_or_ambiguous_ci_never_falls_back_to_another_sha(history, evidence, count):
    evidence.count = count
    with pytest.raises(ValueError, match="Foundation"):
        gate.qualify(history.site, None)


def test_same_updater_cannot_substitute_lineage_or_activation(history, evidence):
    binding = gate.registered(history.site)
    for field in (dict(lineage_sha256="a" * 64), dict(activation="123")):
        with pytest.raises(gate.EvidenceError, match="registration"):
            gate.qualify(history.site, history.worker, expected=replace(binding, **field))
    evidence.main = history.commit(
        schedule.WORKFLOW_PATH, replace(binding, lineage_sha256=None).render().encode()
    )
    with pytest.raises(gate.EvidenceError, match="lineage"):
        gate.qualify(history.site, history.worker)


def test_denied_ruleset_metadata_blocks_release(history, monkeypatch):
    def denied():
        raise PermissionError("private diagnostics")

    monkeypatch.setattr(gate, "protection", denied)
    with pytest.raises(gate.EvidenceError, match="bypass") as caught:
        gate.qualify(history.site, None)
    assert "private" not in str(caught.value)


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "stale",
        "missing",
        "bad_generation",
        "bad_digest",
        "manifest",
        "generation",
        "website",
        "checkpoint",
    ],
)
def test_migration_requires_fresh_stable_exact_live_pair(change, monkeypatch):
    from datetime import UTC, datetime

    initial = dict(
        application_revision="a" * 40,
        active_generation="daily-current-" + "1" * 24,
        checked_at=datetime.now(UTC).isoformat(),
        manifest_sha256="d" * 64,
    )
    head = dict(generation_id=initial["active_generation"], manifest_sha256="d" * 64)
    after = initial.copy()
    if change == "stale":
        initial["checked_at"] = "2010-01-01T00:00:00Z"
    elif change == "missing":
        del initial["manifest_sha256"]
    elif change == "bad_generation":
        initial["active_generation"] = head["generation_id"] = after["active_generation"] = "bad"
    elif change == "bad_digest":
        initial["manifest_sha256"] = head["manifest_sha256"] = after["manifest_sha256"] = "bad"
    elif change == "manifest":
        after["manifest_sha256"] = "c" * 64
    elif change == "generation":
        after["active_generation"] = "daily-current-" + "2" * 24
    elif change == "website":
        after["application_revision"] = "b" * 40
    elif change == "checkpoint":
        head["manifest_sha256"] = "e" * 64
    statuses = iter([initial, after])
    monkeypatch.setattr(gate.live_service, "status", lambda: next(statuses))

    def qualify(website, updater, *, migration, expected):
        assert (
            migration and website == "a" * 40 and updater == "b" * 40 and expected == "registration"
        )

    monkeypatch.setattr(gate, "qualify", qualify)
    if change == "none":
        assert gate.migration_site("b" * 40, binding="registration", head=head).revision == "a" * 40
    else:
        with pytest.raises((ValueError, KeyError)):
            gate.migration_site("b" * 40, binding="registration", head=head)


def test_compatible_reader_can_be_requalified_independently(history, evidence):
    path = "src/nbatools/data/data_source.py"
    updated = (
        (ROOT / path).read_bytes().replace(b"generation.strip()", b"generation.strip().strip()")
    )
    assert updated != (ROOT / path).read_bytes()
    evidence.main = history.commit(path, updated)
    with pytest.raises(ValueError, match="Unqualified"):
        gate.qualify(evidence.main, None)
    digest = model.fingerprint(lambda path: (model.ROOT / path).read_bytes())
    pin = model.Contract.parse(RAW).storage_sha256.encode()
    evidence.main = history.commit(
        model.CONTRACT, RAW.replace(pin, digest.encode()).replace(b"[1]", b"[1, 2]")
    )
    assert gate.qualify(evidence.main, None) == history.worker


@pytest.mark.parametrize("change", ["unmerged", "different sha", "foreign", "side branch", "none"])
def test_direct_push_or_unrelated_pr_cannot_authorize_website(history, monkeypatch, change):
    api = gate.api

    def altered(path):
        evidence = api(path)
        if path.startswith(f"commits/{history.site}/pulls"):
            if change == "none":
                return []
            pull = evidence[0]
            if change == "unmerged":
                pull["merged_at"] = None
            if change == "different sha":
                pull["merge_commit_sha"] = history.worker
            if change == "foreign":
                pull["base"]["repo"] = dict(id=111, full_name="other/nbatools")
            if change == "side branch":
                pull["base"]["ref"] = "dev"
        return evidence

    monkeypatch.setattr(gate, "api", altered)
    with pytest.raises(gate.EvidenceError, match="merged main"):
        gate.qualify(history.site, None)


def test_reenable_on_main_blocks_even_old_website_and_updater(history, evidence):
    evidence.main = history.commit("vercel.json", b'{"git":{"deploymentEnabled":true}}')
    with pytest.raises(ValueError, match="Automatic deployments"):
        gate.qualify(history.old, None)


def test_first_transition_then_website_only_and_rollback(history, evidence, monkeypatch):
    """Use a synthetic exact legacy object and a new, separately registered updater."""
    assert gate.LEGACY == model.LEGACY == "e1aee1a1f03a52a462ee367bae4a2e8894854862"
    legacy = history.commit(model.CONTRACT, None)
    monkeypatch.setattr(model, "LEGACY", legacy)
    monkeypatch.setattr(gate, "LEGACY", legacy)
    binding = replace(gate.registered(history.site), revision=legacy)
    history.commit(schedule.WORKFLOW_PATH, binding.render().encode())
    successor = history.commit(model.CONTRACT, RAW)
    evidence.main = successor
    assert gate.qualify(legacy, None) == legacy
    assert gate.qualify(legacy, successor, migration=True, expected=binding) == successor
    with pytest.raises(ValueError, match="legacy"):
        gate.qualify(successor, None)
    migrated = replace(binding, revision=successor, lineage_sha256="9" * 64)
    history.commit(schedule.WORKFLOW_PATH, migrated.render().encode())
    evidence.main = history.commit("app", b"web only")
    assert gate.qualify(evidence.main, None) == successor
    assert gate.qualify(legacy, None) == successor


def test_deployment_command_uses_registered_verifier(history, monkeypatch, capsys):
    import sys

    monkeypatch.setattr(sys, "argv", ["release_eligibility", "--website", history.site])
    monkeypatch.setattr(gate.daily_store, "code_revision", lambda: history.site)
    with pytest.raises(SystemExit, match="registered"):
        gate.main()
    monkeypatch.setattr(gate.daily_store, "code_revision", lambda: history.worker)
    gate.main()
    output = capsys.readouterr().out
    assert history.site in output and history.worker in output and "approval required" in output


@pytest.mark.parametrize("status", [301, 403, 404, 429, 503])
def test_github_errors_and_redirects_never_supply_evidence(monkeypatch, status):
    from contextlib import nullcontext

    def denied(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        assert kwargs["headers"]["Cache-Control"] == "no-cache"
        return nullcontext(SimpleNamespace(status_code=status))

    monkeypatch.setattr(gate.requests, "get", denied)
    with pytest.raises(ValueError, match="unavailable"):
        gate.main_tip()
