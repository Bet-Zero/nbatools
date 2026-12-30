"""Challenge both trust boundaries with real Git objects and offline provider fixtures."""

import hashlib
import json
import shutil
import subprocess
from copy import copy, deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from tools import release_contract as model
from tools import release_eligibility as gate
from tools import schedule_release as schedule
from tools import website_release as operator

ROOT = model.ROOT
RAW = (ROOT / model.CONTRACT).read_bytes()
TIP = "4b9dbb6640e9280c0745b559d39377952a48322b"
GENERATION = "daily-current-" + "1" * 24


def test_current_contract_and_real_predecessor_registration():
    assert model.PREDECESSOR == "e1aee1a1f03a52a462ee367bae4a2e8894854862"
    assert model.Contract.parse(RAW) == model.Contract(1, (1,))
    assert hashlib.sha256((ROOT / gate.CI).read_bytes()).hexdigest() in gate.CI_DIGESTS
    assert model.document((ROOT / "vercel.json").read_bytes())["git"]["deploymentEnabled"] is False
    registration = operator.registered(TIP)
    assert registration.revision == model.PREDECESSOR
    assert (
        registration.lineage_sha256
        == "3c26e9172d302cc765b98bd46bc0419d90ea7a4cb739f17dd5660cf29c506f72"
    )
    assert registration.render().encode() == model.blob(TIP, schedule.WORKFLOW_PATH)


@pytest.mark.parametrize(
    "bad",
    [
        b"[]",
        b"null",
        b"not json",
        b"{}",
        b'{"format":1}',
        RAW.replace(b'"format": 1', b'"format": 1, "format": 1'),
        RAW.replace(b'"format": 1', b'"format": 1, "unknown": 1'),
        RAW.replace(b'"website_accepts"', b'"accepts"'),
        *[
            RAW.replace(b'": 1,', b'": ' + value + b",")
            for value in (b"true", b"1.0", b"0", b"-1", b'"1"', b"null")
        ],
        *[
            RAW.replace(b"[1]", value)
            for value in (
                b"[]",
                b"[1,1]",
                b"[true]",
                b"[[1]]",
                b"[2]",
                b"1",
                b"[1,0]",
                b'[1,"2"]',
                b"[1,1.0]",
            )
        ],
    ],
)
def test_malformed_contract(bad):
    with pytest.raises(ValueError):
        model.Contract.parse(bad)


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

    state.paths = []
    state.head = None
    state.pending = {}
    state.recent = {}
    state.effective = None
    state.live = None

    def api(path):
        state.paths.append(path)
        if path.startswith("commits/"):
            return [
                dict(
                    number=42,
                    head=dict(sha=state.head or path.split("/")[1]),
                    merged_at="2026-12-28T00:00:00Z",
                    merge_commit_sha=path.split("/")[1],
                    base=dict(repo=repo, ref="main"),
                )
            ]
        if path == "rules/branches/main":
            if state.effective is not None:
                return state.effective
            return [
                dict(
                    rule,
                    ruleset_id=30681507,
                    ruleset_source="Bet-Zero/nbatools",
                    ruleset_source_type="Repository",
                )
                for rule in rules["rules"]
            ]
        if path.startswith("actions/runs?status="):
            status = path.split("=")[1].split("&")[0]
            runs = state.pending.get(status, [])
            return dict(workflow_runs=runs, total_count=len(runs))
        if path.startswith("actions/workflows/") and path.endswith("/runs?per_page=20"):
            workflow = ".github/workflows/" + path.split("/")[2]
            assert workflow in operator.PUBLISHERS
            runs = state.recent.get(workflow, [dict(status="completed", path=workflow)])
            return dict(workflow_runs=runs, total_count=len(runs))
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
    monkeypatch.setattr(operator, "api", api)

    class Clock(datetime):
        @classmethod
        def now(cls, zone):
            return datetime(2026, 12, 28, 22, tzinfo=UTC)

    monkeypatch.setattr(operator, "datetime", Clock)
    monkeypatch.setattr(
        gate.live_service,
        "status",
        lambda: dict(
            application_revision=state.live,
            active_generation=GENERATION,
            manifest_sha256="f" * 64,
            checked_at=datetime.now(UTC).isoformat(),
        ),
    )
    return state


@pytest.mark.parametrize(
    "change",
    [
        "bypass",
        "hidden",
        "unknown",
        "wrong app",
        "extra check",
        "wrong ruleset",
        "duplicate rule",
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
    operator.protection()
    rules = evidence.rules
    checks = rules["rules"][-1]["parameters"]
    required = checks["required_status_checks"][0]
    actions = {
        "bypass": lambda: rules.update(bypass_actors=[dict(actor_id=1)]),
        "hidden": lambda: rules.pop("bypass_actors"),
        "unknown": lambda: rules.pop("current_user_can_bypass"),
        "wrong app": lambda: required.update(integration_id=1),
        "extra check": lambda: checks["required_status_checks"].append(
            dict(context="other", integration_id=15368)
        ),
        "wrong ruleset": lambda: rules.update(id=1),
        "duplicate rule": lambda: rules["rules"].append(dict(type="deletion")),
        "any app": lambda: required.pop("integration_id"),
        "wrong job": lambda: required.update(context="Foundation"),
        "loose": lambda: checks.update(strict_required_status_checks_policy=False),
        "create": lambda: checks.update(do_not_enforce_on_create=True),
        "no PR": lambda: rules["rules"].pop(2),
        "no deletion": lambda: rules["rules"].pop(0),
        "force": lambda: rules["rules"].pop(1),
        "wrong branch": lambda: rules["conditions"]["ref_name"].update(include=["main"]),
        "exception": lambda: rules["conditions"]["ref_name"].update(exclude=[operator.MAIN]),
        "disabled": lambda: rules.update(enforcement="evaluate"),
        "foreign": lambda: rules.update(source="elsewhere"),
        "reviewers": lambda: rules["rules"][2]["parameters"].update(
            required_approving_review_count=1
        ),
    }
    if change == "duplicate rule":
        # Keep the effective view valid. A duplicate in the configuration alone
        # must fail even if collapsing it to a dictionary hides the extra rule.
        evidence.effective = deepcopy(operator.api("rules/branches/main"))
    actions[change]()
    with pytest.raises((ValueError, KeyError)):
        operator.protection()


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
        ("run", "repository", dict(id=gate.REPO_ID, full_name="other/nbatools")),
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
    monkeypatch.setattr(model, "blob", lambda sha, path: (ROOT / path).read_bytes())
    operator.checks(gate.foundation("a" * 40))
    data = evidence.job["steps"][2] if target == "step" else getattr(evidence, target)
    data[key] = value
    with pytest.raises(ValueError):
        operator.checks(gate.foundation("a" * 40))


@pytest.mark.parametrize("key,invalid", [("id", 0), ("run_attempt", 0), ("run_attempt", True)])
def test_daily_ci_requires_a_real_run_and_attempt(history, evidence, key, invalid):
    evidence.run[key] = invalid
    with pytest.raises(gate.EvidenceError, match="Unexpected Foundation"):
        gate.foundation(history.site)


def test_operator_requires_one_complete_job_with_every_step(evidence, monkeypatch):
    run = dict(evidence.run, head_sha="a" * 40)
    job = dict(evidence.job, head_sha=run["head_sha"])
    response = dict(total_count=1, jobs=[job])
    monkeypatch.setattr(operator, "api", lambda path: response)
    operator.checks(run)
    response["total_count"] = 2
    with pytest.raises(gate.EvidenceError, match="ambiguous"):
        operator.checks(run)
    response["total_count"] = 1
    for removed in evidence.job["steps"]:
        job["steps"] = [s for s in evidence.job["steps"] if s != removed]
        with pytest.raises(gate.EvidenceError, match="incomplete"):
            operator.checks(run)


def _commands(repo):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    def commit(path, raw):
        target = repo / path
        target.parent.mkdir(exist_ok=True, parents=True)
        if raw is None:
            target.unlink()
        else:
            target.write_bytes(raw)
        git("add", ".")
        git("commit", "-qm", "fixture")
        return git("rev-parse", "HEAD")

    return git, commit


@pytest.fixture(scope="session")
def initial_history(tmp_path_factory):
    """Build the real merge graph once, including a deliberately stale tracking ref."""
    repo = tmp_path_factory.mktemp("release-history")
    git, commit = _commands(repo)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "fixture")
    for path in [gate.CI, "vercel.json", schedule.WORKFLOW_PATH]:
        target = repo / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes((ROOT / path).read_bytes())
    binding = operator.registered(TIP)
    first = commit("app", b"too old")
    legacy = commit("app", b"legacy")
    binding = replace(binding, revision=legacy)
    old = commit(schedule.WORKFLOW_PATH, binding.render().encode())
    worker = commit(model.CONTRACT, RAW)
    git("update-ref", "refs/remotes/origin/main", worker)
    registration = replace(binding, revision=worker)
    register = commit(schedule.WORKFLOW_PATH, registration.render().encode())
    git("switch", "-qc", "search")
    reviewed = commit("app", b"Search")
    git("switch", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "Search release", "search")
    site = git("rev-parse", "HEAD")
    fix = commit("app", b"later fix")
    return SimpleNamespace(
        root=repo,
        first=first,
        legacy=legacy,
        old=old,
        worker=worker,
        register=register,
        reviewed=reviewed,
        site=site,
        fix=fix,
    )


@pytest.fixture
def history(tmp_path, initial_history, monkeypatch, evidence):
    """Give every case a private work tree, object database, refs and mutable state."""
    h = copy(initial_history)
    h.root = shutil.copytree(h.root, tmp_path / "repository")
    h.git, h.commit = _commands(h.root)
    evidence.main = h.fix
    evidence.live = h.site
    monkeypatch.setattr(model, "ROOT", h.root)
    monkeypatch.setattr(model, "PREDECESSOR", h.legacy)
    monkeypatch.setattr(operator.daily_store, "code_revision", lambda: h.worker)
    return h


def test_event_bounded_first_parent_and_only_daily_api(history, evidence):
    """A1–A9, B1–B3. A newer tracking ref cannot expand a running event's horizon."""
    h = history
    h.git("update-ref", "refs/remotes/origin/main", h.fix)
    for sha in (h.legacy, h.site, h.fix, h.site):
        evidence.live = sha
        assert gate.Website.approved(h.worker, h.fix).revision == sha
    unmerged = h.commit("app", b"next PR")
    for refused in (
        unmerged,
        h.reviewed,
        h.first,
        h.old,
        "a" * 40,
        h.site[:12],
        None,
        h.site.upper(),
    ):
        with pytest.raises(ValueError):
            gate.qualify(refused, h.worker, h.fix)
    with pytest.raises(ValueError, match="history"):
        gate.qualify(h.fix, h.worker, h.site)
    gate.qualify(h.fix, h.worker, h.fix)
    assert evidence.checked == [h.legacy, h.site, h.fix, h.site, h.fix]
    assert evidence.paths == [
        f"actions/workflows/258895111/runs?event=push&branch=main&head_sha={sha}&per_page=20"
        for sha in evidence.checked
    ]
    with pytest.raises(ValueError, match="history"):
        gate.qualify(h.site, h.reviewed, h.fix)
    with pytest.raises(ValueError, match="Missing"):
        gate.qualify(h.legacy, h.legacy, h.fix)


def test_deleted_invalid_or_symlinked_contract_is_fatal(history):
    h = history
    for data in (None, b"{}", b'{"format":1,"website_accepts":[2]}'):
        sha = h.commit(model.CONTRACT, data)
        for website, updater in ((sha, h.worker), (h.site, sha)):
            with pytest.raises(ValueError):
                gate.qualify(website, updater, sha)
    path = model.ROOT / model.CONTRACT
    path.unlink()
    path.symlink_to("../app")
    sha = h.commit("app", RAW)
    with pytest.raises(ValueError, match="unsafe"):
        gate.qualify(sha, h.worker, sha)


def test_local_replacement_cannot_supply_the_approved_contract(history):
    broken = history.commit(model.CONTRACT, b"{}")
    history.git("replace", broken, history.site)
    assert history.git("show", f"{broken}:{model.CONTRACT}") == RAW.decode().strip()
    with pytest.raises(ValueError, match="contract"):
        gate.qualify(broken, history.worker, broken)


def test_format_overlap_in_both_directions(history, evidence):
    h = history
    dual = h.commit(model.CONTRACT, b'{"format":2,"website_accepts":[1,2]}')
    only = h.commit(model.CONTRACT, b'{"format":2,"website_accepts":[2]}')
    gate.qualify(dual, h.worker, only)
    gate.qualify(dual, only, only)
    for web, writer in ((only, h.worker), (h.site, only), (h.legacy, only)):
        with pytest.raises(ValueError, match="Incompatible"):
            gate.qualify(web, writer, only)
    assert evidence.checked == [dual, dual]


def test_narrowing_requires_proof_of_last_published_format(
    history, evidence, monkeypatch, tmp_path
):
    """A new updater can run for days without publishing its first changed generation."""
    from io import BytesIO

    from tools import daily_store as store

    h = history
    dual = h.commit(model.CONTRACT, b'{"format":2,"website_accepts":[1,2]}')
    evidence.main = dual
    assert operator.qualify(dual, dual)[2] == h.worker  # Adding a reader needs no storage access.
    evidence.live = dual
    h.commit(
        schedule.WORKFLOW_PATH, replace(operator.registered(dual), revision=dual).render().encode()
    )
    monkeypatch.setattr(store, "code_revision", lambda: dual)
    target = h.commit(model.CONTRACT, b'{"format":2,"website_accepts":[2]}')
    evidence.main = target
    with pytest.raises(gate.EvidenceError, match="receipt"):
        operator.qualify(target, target)

    class Reader:
        def get_object(self, Bucket, Key):
            assert Bucket == "nbatools-data" and Key == "metadata/active_generation.json"
            return {"Body": BytesIO(active)}

        def close(self):
            pass

    monkeypatch.setattr(operator.published_data, "reader", Reader)
    path = tmp_path / "receipt.json"
    receipt = dict(
        target="r2",
        publication_state=operator.SWITCH,
        generation_id=GENERATION,
        prepared_manifest_sha256="f" * 64,
        verified_pointer=dict(
            schema_version=1,
            generation_id=GENERATION,
            previous_generation_id="daily-current-" + "2" * 24,
            manifest_sha256="f" * 64,
            published_at="2026-12-28T15:00:00+00:00",
        ),
    )

    def check():
        path.write_bytes(store.encode(receipt))
        return operator.qualify(target, target, receipt=path)

    for writer in (h.legacy, h.worker):
        receipt["workflow_sha"] = writer
        active = store.encode(store.publication_pointer(receipt))
        with pytest.raises(gate.EvidenceError, match="cannot read"):
            check()
    for writer in (h.reviewed, h.first, target):
        receipt["workflow_sha"] = writer
        active = store.encode(store.publication_pointer(receipt))
        with pytest.raises(gate.EvidenceError, match="eligible"):
            check()
    receipt["workflow_sha"] = dual
    with pytest.raises(gate.EvidenceError, match="pointer"):
        check()
    active = store.encode(store.publication_pointer(receipt))
    assert check()[2] == dual
    # Even a matching pointer digest cannot turn a rehearsal into a hosted publication.
    for key, wrong in (
        ("target", "isolated"),
        ("publication_state", "staged"),
        ("generation_id", "daily-current-" + "a" * 24),
        ("prepared_manifest_sha256", "c" * 64),
    ):
        with monkeypatch.context() as fault:
            fault.setitem(receipt, key, wrong)
            active = store.encode(store.publication_pointer(receipt))
            with pytest.raises(gate.EvidenceError, match="eligible"):
                check()
    active = store.encode(store.publication_pointer(receipt))
    path.write_text(json.dumps(receipt, indent=2))
    with pytest.raises(gate.EvidenceError, match="eligible"):
        operator.qualify(target, target, receipt=path)
    active = store.encode(dict(store.publication_pointer(receipt), pending_publication={}))
    with pytest.raises(gate.EvidenceError, match="pointer"):
        check()
    receipt["verified_pointer"]["manifest_sha256"] = "0" * 64
    active = store.encode(store.publication_pointer(receipt))
    with pytest.raises(gate.EvidenceError, match="eligible"):
        check()


@pytest.mark.parametrize("count", [0, 2])
def test_missing_or_ambiguous_ci_never_falls_back_to_another_sha(history, evidence, count):
    evidence.count = count
    with pytest.raises(gate.EvidenceError, match="Foundation"):
        gate.qualify(history.site, history.worker, history.fix)


def test_latest_ci_result_and_outage(history, evidence, monkeypatch):
    def qualify():
        return gate.Website.approved(history.worker, history.fix)

    data = gate.api(
        "actions/workflows/258895111/runs?event=push&branch=main&head_sha=" + history.site
    )
    run = data["workflow_runs"][0]
    older = dict(run, id=1)
    data.update(total_count=2, workflow_runs=[run, older])
    monkeypatch.setattr(gate, "api", lambda path: data)
    older.update(conclusion="failure")
    assert qualify().revision == history.site
    older.update(id=run["id"])
    with pytest.raises(gate.EvidenceError, match="incomplete"):
        gate.foundation(history.site)
    older.update(id=1)
    older.update(conclusion="success")
    data["workflow_runs"].reverse()
    run.update(conclusion="failure")
    with pytest.raises(gate.EvidenceError):
        qualify()
    data.update(total_count=0, workflow_runs=[])
    with pytest.raises(gate.EvidenceError):
        qualify()

    def denied(path):
        raise PermissionError("private diagnostics")

    monkeypatch.setattr(gate, "api", denied)
    with pytest.raises(gate.EvidenceError) as caught:
        qualify()
    assert "private" not in str(caught.value)


def test_review_requires_exact_pr_head_and_entire_merged_tree(history, evidence):
    h = history
    evidence.head = h.reviewed
    assert h.reviewed != h.site and operator.review(h.site, h.reviewed) == 42
    with pytest.raises(ValueError, match="head"):
        operator.review(h.site, h.site)
    with pytest.raises(ValueError, match="tree"):
        operator.review(h.fix, h.reviewed)
    with pytest.raises(ValueError, match="SHA"):
        operator.review(h.site, h.reviewed[:12])


@pytest.mark.parametrize(
    "change",
    ["unmerged", "different sha", "foreign", "side branch", "none", "ambiguous", "full page"],
)
def test_direct_push_or_unrelated_pr_cannot_authorize_website(history, monkeypatch, change):
    api = operator.api

    def altered(path):
        evidence = api(path)
        if path.startswith(f"commits/{history.site}/pulls"):
            if change == "none":
                return []
            pull = evidence[0]
            if change == "ambiguous":
                return [pull, pull]
            if change == "full page":
                return [pull] + [dict(pull, merged_at=None)] * 19
            if change == "unmerged":
                pull["merged_at"] = None
            if change == "different sha":
                pull["merge_commit_sha"] = history.worker
            if change == "foreign":
                pull["base"]["repo"] = dict(id=111, full_name="other/nbatools")
            if change == "side branch":
                pull["base"]["ref"] = "dev"
        return evidence

    monkeypatch.setattr(operator, "api", altered)
    with pytest.raises(gate.EvidenceError, match="merged main"):
        operator.qualify(history.site, history.site)


@pytest.mark.parametrize(
    "missing", ["pull_request", "required_status_checks", "non_fast_forward", "deletion"]
)
def test_effective_protection_must_match_configured_rules(evidence, missing):
    evidence.effective = [
        rule for rule in operator.api("rules/branches/main") if rule["type"] != missing
    ]
    with pytest.raises(gate.EvidenceError):
        operator.protection()


@pytest.mark.parametrize("change", ["provider", "ruleset", "strict", "duplicate"])
def test_effective_rules_can_have_the_right_names_but_the_wrong_policy(evidence, change):
    evidence.effective = deepcopy(operator.api("rules/branches/main"))
    rule = evidence.effective[-1]
    if change == "provider":
        rule["parameters"]["required_status_checks"][0]["integration_id"] = 1
    elif change == "ruleset":
        rule["ruleset_id"] = 1
    elif change == "duplicate":
        evidence.effective.append(deepcopy(rule))
    else:
        rule["parameters"]["strict_required_status_checks_policy"] = False
    with pytest.raises(gate.EvidenceError, match="protection"):
        operator.protection()


def test_denied_ruleset_blocks_release_without_disclosing_details(history, monkeypatch):
    def denied():
        raise PermissionError("private diagnostics")

    monkeypatch.setattr(operator, "protection", denied)
    with pytest.raises(gate.EvidenceError, match="bypass") as caught:
        operator.qualify(history.site, history.site)
    assert "private" not in str(caught.value)
    # The authorized workflow has no permission to fetch a bypass list.
    assert gate.Website.approved(history.worker, history.fix).revision == history.site


@pytest.mark.parametrize("month,offset", [(7, 4), (12, 5)])
@pytest.mark.parametrize("hour", [9, 13])
@pytest.mark.parametrize(
    "delta,minute,allowed",
    [(0, 1, True), (0, 2, False), (0, 17, False), (1, 17, False), (1, 18, True)],
)
def test_new_york_release_windows(month, offset, hour, delta, minute, allowed):
    at = datetime(2026, month, 27, hour + offset + delta, minute, 59, tzinfo=UTC)
    if allowed:
        operator.window(at)
    else:
        with pytest.raises(ValueError, match="due"):
            operator.window(at)


@pytest.mark.parametrize("crossing", ["before queries", "during queries", "final ref"])
def test_release_cannot_cross_into_an_update_window(history, monkeypatch, crossing):
    class Clock:
        blocked = crossing == "before queries"

        @classmethod
        def now(cls, zone):
            return datetime(2026, 12, 28, 14, 2 if cls.blocked else 1, tzinfo=UTC)

    api = operator.api
    seen = []

    def read(path):
        if crossing == "before queries":
            pytest.fail("Already inside the update window")
        seen.append(path)
        if crossing == "during queries" or seen.count("git/ref/heads/main") == 2:
            Clock.blocked = True
        return api(path)

    monkeypatch.setattr(operator, "api", read)
    monkeypatch.setattr(operator, "datetime", Clock)
    with pytest.raises(gate.EvidenceError, match="due"):
        if crossing == "final ref":
            operator.qualify(history.fix, history.fix)
        else:
            operator.quiet()


@pytest.mark.parametrize("status", ["queued", "in_progress", "requested", "waiting", "pending"])
@pytest.mark.parametrize("path", sorted(operator.PUBLISHERS))
def test_competing_maintenance_or_publication_blocks_deployment(history, evidence, status, path):
    evidence.pending[status] = [dict(status=status, path=path)]
    with pytest.raises(ValueError, match="maintenance"):
        operator.qualify(history.fix, history.fix)


def test_active_runs_must_be_complete(evidence, monkeypatch):
    monkeypatch.setattr(operator, "api", lambda path: dict(total_count=1, workflow_runs=[]))
    with pytest.raises(gate.EvidenceError, match="maintenance"):
        operator.quiet()


@pytest.mark.parametrize("malformed", [{}, "", None])
def test_empty_runs_must_be_a_list(evidence, malformed, monkeypatch):
    monkeypatch.setattr(operator, "api", lambda path: dict(total_count=0, workflow_runs=malformed))
    with pytest.raises(gate.EvidenceError, match="maintenance"):
        operator.quiet()


@pytest.mark.parametrize("workflow", sorted(operator.PUBLISHERS))
@pytest.mark.parametrize("status", ["pending", "waiting", "unknown"])
def test_recent_job_changed_state_between_status_queries(evidence, workflow, status):
    # The run was queued during the pending query and pending during the queued query.
    evidence.recent[workflow] = [dict(path=workflow, status=status)]
    with pytest.raises(gate.EvidenceError, match="recent maintenance"):
        operator.quiet()


@pytest.mark.parametrize("change", ["wrong path", "incomplete", "wrong status"])
def test_inconsistent_run_evidence_cannot_establish_a_quiet_window(evidence, monkeypatch, change):
    api = operator.api

    def read(path):
        data = api(path)
        if path.startswith("actions/workflows/"):
            if change == "wrong path":
                data["workflow_runs"][0]["path"] = "unrelated.yml"
            if change == "incomplete":
                data["total_count"] += 1
        return data

    if change == "wrong status":
        evidence.pending["waiting"] = [dict(status="completed", path="unrelated.yml")]
    monkeypatch.setattr(operator, "api", read)
    with pytest.raises(gate.EvidenceError, match="maintenance"):
        operator.quiet()


def test_competing_runs_can_include_a_ref(evidence):
    evidence.pending["waiting"] = [dict(status="waiting", path="unrelated.yml")]
    operator.quiet()
    evidence.pending["waiting"][0]["path"] = schedule.WORKFLOW_PATH + "@refs/heads/main"
    with pytest.raises(gate.EvidenceError, match="maintenance"):
        operator.quiet()


def test_remote_tip_and_registration_are_authoritative(history, evidence, monkeypatch):
    h = history
    evidence.head = h.reviewed
    assert operator.qualify(h.site, h.reviewed)[:3] == (42, h.site, h.worker)
    evidence.head = None
    assert operator.qualify(h.fix, h.fix)[2] == h.worker
    assert operator.qualify(h.legacy, h.legacy)[2] == h.worker
    evidence.checked.clear()
    evidence.second = h.register
    with pytest.raises(ValueError, match="Main changed"):
        operator.qualify(h.fix, h.fix)
    evidence.second = None
    evidence.main = "f" * 40
    with pytest.raises(gate.EvidenceError, match="history"):
        operator.qualify(h.fix, h.fix)
    evidence.main = h.fix
    monkeypatch.setattr(operator.daily_store, "code_revision", lambda: h.site)
    with pytest.raises(gate.EvidenceError, match="registered"):
        operator.qualify(h.fix, h.fix)


@pytest.mark.parametrize("ref,kind", [("refs/heads/main", "tag"), ("refs/heads/dev", "commit")])
def test_remote_ref_must_name_the_main_commit(ref, kind, monkeypatch):
    data = {"ref": ref, "object": {"type": kind, "sha": TIP}}
    monkeypatch.setattr(operator, "api", lambda path: data)
    with pytest.raises(ValueError, match="main reference"):
        operator.main_tip()


def test_eligible_target_cannot_hide_an_unmerged_live_site(history, evidence):
    evidence.live = history.reviewed  # Same tree, only a second parent of a main merge.
    with pytest.raises(ValueError, match="history"):
        operator.qualify(history.fix, history.fix)


def test_transition_then_independent_migration_and_wrong_registration(
    history, evidence, monkeypatch
):
    h = history
    evidence.main = h.worker
    evidence.live = h.legacy
    with pytest.raises(ValueError, match="registered"):
        operator.qualify(h.worker, h.worker)
    assert operator.qualify(h.worker, h.worker, migration=True)[:3] == (42, h.legacy, h.worker)
    assert evidence.checked == [h.legacy, h.worker]
    evidence.live = h.worker
    with pytest.raises(gate.EvidenceError, match="legacy updater"):
        operator.qualify(h.worker, h.worker, migration=True)
    evidence.main = h.fix
    evidence.live = h.site
    assert operator.qualify(h.fix, h.fix)[:3] == (42, h.fix, h.worker)
    monkeypatch.setattr(operator.daily_store, "code_revision", lambda: h.fix)
    assert operator.qualify(h.fix, h.fix, migration=True)[:3] == (42, h.site, h.fix)
    original = operator.registered(h.fix)
    for field in (dict(lineage_sha256="a" * 64), dict(activation="123")):
        evidence.main = h.commit(
            schedule.WORKFLOW_PATH, replace(original, **field).render().encode()
        )
        with pytest.raises(gate.EvidenceError, match="registration"):
            operator.qualify(h.fix, h.fix, migration=True)
    evidence.main = h.commit(
        schedule.WORKFLOW_PATH, replace(original, lineage_sha256=None).render().encode()
    )
    with pytest.raises(gate.EvidenceError, match="registered"):
        operator.qualify(h.fix, h.fix, migration=True)


@pytest.mark.parametrize(
    "path,raw",
    [
        (model.CONTRACT, None),
        (model.CONTRACT, b"{}"),
        ("vercel.json", b'{"git":{"deploymentEnabled":true}}'),
        (gate.CI, b"name: Foundation"),
        (schedule.WORKFLOW_PATH, schedule.WORKFLOW.read_bytes() + b"\n"),
    ],
)
def test_ineligible_main_releases(history, evidence, path, raw):
    evidence.main = history.commit(path, raw)
    with pytest.raises(ValueError):
        operator.qualify(evidence.main, evidence.main)


def test_reenable_on_main_blocks_even_old_website_and_updater(history, evidence):
    evidence.main = history.commit("vercel.json", b'{"git":{"deploymentEnabled":true}}')
    with pytest.raises(ValueError, match="Automatic deployments"):
        operator.qualify(history.legacy, history.legacy)


@pytest.mark.parametrize("role", ["website", "updater"])
def test_each_release_must_disable_automatic_deployment(history, evidence, monkeypatch, role):
    bad = history.commit("vercel.json", b'{"git":{"deploymentEnabled":true}}')
    tip = history.commit("vercel.json", (ROOT / "vercel.json").read_bytes())
    if role == "updater":
        binding = replace(operator.registered(tip), revision=bad)
        tip = history.commit(schedule.WORKFLOW_PATH, binding.render().encode())
        monkeypatch.setattr(operator.daily_store, "code_revision", lambda: bad)
    evidence.main = tip
    target = bad if role == "website" else history.site
    with pytest.raises(gate.EvidenceError, match="Automatic deployments"):
        operator.qualify(target, target)


def test_updater_migration_requires_a_website_compatible_with_both_writers(
    history, evidence, monkeypatch
):
    proposed = history.commit(model.CONTRACT, b'{"format":2,"website_accepts":[2]}')
    evidence.main = evidence.live = proposed
    monkeypatch.setattr(operator.daily_store, "code_revision", lambda: proposed)
    with pytest.raises(ValueError, match="Incompatible"):
        operator.qualify(proposed, proposed, migration=True)


@pytest.mark.parametrize(
    "change",
    ["stale", "missing", "bad_generation", "bad_digest", "manifest", "generation", "website"],
)
def test_migration_requires_fresh_stable_live_pair(history, evidence, monkeypatch, change):
    initial = gate.live_service.status()
    after = initial.copy()
    if change == "stale":
        initial["checked_at"] = "2010-01-01T00:00:00Z"
    elif change == "missing":
        del initial["manifest_sha256"]
    elif change == "bad_generation":
        initial["active_generation"] = after["active_generation"] = "bad"
    elif change == "bad_digest":
        initial["manifest_sha256"] = after["manifest_sha256"] = "bad"
    elif change == "manifest":
        after["manifest_sha256"] = "c" * 64
    elif change == "generation":
        after["active_generation"] = "daily-current-" + "2" * 24
    elif change == "website":
        after["application_revision"] = history.legacy
    statuses = iter([initial, after])
    monkeypatch.setattr(gate.live_service, "status", lambda: next(statuses))
    monkeypatch.setattr(operator.daily_store, "code_revision", lambda: history.fix)
    with pytest.raises((ValueError, KeyError)):
        operator.qualify(history.fix, history.fix, migration=True)


@pytest.mark.parametrize("status", [301, 403, 404, 429, 503])
def test_github_errors_and_redirects_never_supply_evidence(monkeypatch, status):
    from contextlib import nullcontext

    def denied(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        assert kwargs["headers"]["Cache-Control"] == "no-cache"
        return nullcontext(SimpleNamespace(status_code=status))

    monkeypatch.setattr(gate.requests, "get", denied)
    with pytest.raises(ValueError, match="unavailable"):
        operator.main_tip()


def test_github_body_is_bounded_before_parsing(monkeypatch):
    from contextlib import nullcontext

    def oversized(limit, *, decode_content):
        assert decode_content and limit == 1_000_001
        return b"{}" + b" " * (limit - 2)

    reply = SimpleNamespace(status_code=200, raw=SimpleNamespace(read=oversized))
    monkeypatch.setattr(gate.requests, "get", lambda *a, **kw: nullcontext(reply))
    with pytest.raises(gate.EvidenceError, match="Oversized"):
        gate.api("git/ref/heads/main")


@pytest.mark.parametrize(
    "change",
    [
        None,
        "connector",
        "api-trigger-git-deploy",
        "git-deploy-hook",
        "invalid id",
        "wrong name",
        "wrong project name",
        "not ready",
        "wrong team",
        "wrong project",
        "production",
        "wrong target",
        "wrong repo",
        "wrong generation",
        "wrong checkout",
        "failed probe",
        "untrusted source",
        "missing source",
        "wrong git sha",
        "wrong git repo",
        "different provider",
        "changed policy",
        "changed run",
        "competing publication",
        "changed live website",
        "changed project",
        "different account",
    ],
)
def test_preview_uses_registered_updater_on_independently_bound_deployment(
    history, evidence, tmp_path, monkeypatch, change
):
    from contextlib import nullcontext

    record = dict(
        id="dpl_123abc",
        name="nbatools",
        source="git",
        url="nbatools-abc123def-zeros-projects-686e97fc.vercel.app",
        readyState="READY",
        project=dict(id="prj_luTVKSLCFRQP3BYwk93XETz9WwCy"),
        target=None,
        meta=dict(githubOrg="Bet-Zero", githubRepo="nbatools", githubCommitSha=history.fix),
    )
    event = None
    if change in ("connector", "api-trigger-git-deploy", "git-deploy-hook"):
        # The actual connector replies omitted both origin fields. Their initial
        # clone messages fell between createdAt and buildingAt, before ready.
        record.update(createdAt=100, buildingAt=130, ready=500)
        record["meta"]["githubCommitRef"] = "preview/reviewed"
        if change == "connector":
            del record["source"]
        else:
            record["source"] = change
        event = tmp_path / "clone.json"
        event.write_text(
            json.dumps(
                dict(
                    text=f"Cloning github.com/Bet-Zero/nbatools (Branch: preview/reviewed, Commit: {history.fix[:7]})",
                    type="stdout",
                    info=dict(type="build"),
                    created=120,
                )
            )
        )
    if change == "invalid id":
        record["id"] = "not-a-deployment"
    if change == "wrong name":
        record["name"] = "other"
    if change == "wrong project name":
        record["project"]["name"] = "other"
    if change == "not ready":
        record["readyState"] = "BUILDING"
    if change == "wrong team":
        record["url"] = "nbatools-abc123def-other.vercel.app"
    if change == "wrong project":
        record["project"]["id"] = "prj_other"
    if change == "production":
        record["target"] = "production"
    if change == "wrong target":
        record["meta"]["githubCommitSha"] = history.site
    if change == "wrong repo":
        record["meta"]["githubOrg"] = "unknown"
    if change == "changed project":
        record["projectId"] = "prj_other"
    if change == "different account":
        record["teamId"] = "team_other"
    if change == "untrusted source":
        record["source"] = "cli"
    if change == "missing source":
        del record["source"]
    if change in (None, "wrong git sha", "wrong git repo", "different provider"):
        record["gitSource"] = dict(
            type="gitlab" if change == "different provider" else "github",
            sha=history.worker if change == "wrong git sha" else history.fix,
            repoId=123 if change == "wrong git repo" else gate.REPO_ID,
        )
    if change == "wrong checkout":
        monkeypatch.setattr(operator.daily_store, "code_revision", lambda: history.site)
    root = tmp_path / ("other" if change == "wrong generation" else GENERATION)
    path = tmp_path / "deployment.json"
    path.write_text(json.dumps(record))
    seen = []
    preview = operator.preview_verification
    session = object()
    monkeypatch.setattr(operator.getpass, "getpass", lambda _: seen.append("prompt") or "fixture")
    monkeypatch.setattr(preview, "preview_session", lambda origin: nullcontext(session))
    monkeypatch.setattr(preview, "exchange_share", lambda *args: seen.append(args))

    def verify(*args):
        seen.append(args)
        if change == "failed probe":
            raise preview.PreviewVerificationError("incorrect website answer")
        if change == "changed policy":
            evidence.rules["bypass_actors"] = [dict(actor_type="Team")]
        if change == "changed run":
            evidence.run["status"] = "queued"
        if change == "competing publication":
            evidence.pending["queued"] = [dict(status="queued", path=schedule.WORKFLOW_PATH)]
        if change == "changed live website":
            evidence.live = history.fix

    monkeypatch.setattr(preview, "verify_candidate", verify)

    def check():
        return operator.qualify(
            history.fix, history.fix, deployment=path, root=root, clone_event=event
        )

    if change not in (None, "connector"):
        with pytest.raises(ValueError):
            check()
    else:
        assert check()[2] == history.worker
    if change in (
        None,
        "connector",
        "failed probe",
        "changed policy",
        "changed run",
        "competing publication",
        "changed live website",
    ):
        origin = "https://" + record["url"]
        assert seen == ["prompt", (session, origin, "fixture"), (session, origin, root, "f" * 64)]
    else:
        assert not seen


@pytest.mark.parametrize(
    "change", [None, "commit", "branch", "repo", "early", "late", "stream", "type", "ambiguous"]
)
def test_connector_requires_matching_provider_clone_event(history, tmp_path, change, monkeypatch):
    record = dict(createdAt=100, ready=500, meta=dict(githubCommitRef="main"))
    short = (history.reviewed if change == "commit" else history.site)[:7]
    repo = "Bet-Zero/other" if change == "repo" else "Bet-Zero/nbatools"
    ref = "unrelated" if change == "branch" else "main"
    event = dict(
        text=f"Cloning github.com/{repo} (Branch: {ref}, Commit: {short})",
        created={"early": 99, "late": 501}.get(change, 120),
        type="stderr" if change == "stream" else "stdout",
        info=dict(type="runtime" if change == "type" else "build"),
    )
    if change == "ambiguous":
        monkeypatch.setattr(
            model, "git", lambda *args: f"{history.site}\n{history.reviewed}\n".encode()
        )
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event))
    if change:
        with pytest.raises(gate.EvidenceError, match="clone event"):
            operator.git_preview(record, history.site, path)
    else:
        operator.git_preview(record, history.site, path)


def test_cli_distinguishes_eligibility_from_preview_and_approval(history, monkeypatch, capsys):
    import sys

    monkeypatch.setattr(sys, "argv", ["website_release", history.fix, "--reviewed", history.fix])
    operator.main()
    out = capsys.readouterr().out
    assert history.fix in out and history.worker in out
    assert "No preview" in out and "approval required" in out
