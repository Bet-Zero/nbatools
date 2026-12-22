from copy import deepcopy
from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
import yaml
from botocore.exceptions import ClientError

from tools import daily_access as access


def test_release_bounds_round_capacity_up_and_observation_time_down():
    now = datetime.now(UTC)
    reading = access.storage.Usage(now, 4_800_000_001, 1_000, 150_001)
    snapshot = access.release_capacity(reading)
    parsed = access.storage.Usage.manual(snapshot)
    assert timedelta(0) <= now - parsed.observed < timedelta(minutes=5)
    assert parsed.observed.timestamp() % 300 == 0
    assert (parsed.size, parsed.class_a, parsed.class_b) == (4_900_000_000, 1_000, 160_000)


def test_release_bounds_reject_stale_or_insufficient_rounded_headroom():
    now = datetime.now(UTC)
    for reading in (
        access.storage.Usage(now - timedelta(hours=4), 4_800_000_001, 0, 0),
        access.storage.Usage(now, 8_699_999_999, 0, 0),
        access.storage.Usage(now, 4_800_000_001, 879_999, 0),
        access.storage.Usage(now, 4_800_000_001, 0, 8_649_999),
    ):
        with pytest.raises(ValueError, match="headroom"):
            access.release_capacity(reading)


def test_only_owner_dispatch_on_reviewed_main_and_separate_role_steps():
    path = access.store.ROOT / access.ACCESS_WORKFLOW
    parsed = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    assert set(parsed["on"]) == {"workflow_dispatch"}
    assert set(parsed["permissions"].values()) == {"read"}
    assert parsed["concurrency"]["group"] == "r2-data-publication"
    (job,) = parsed["jobs"].values()
    assert job["environment"] == access.ENVIRONMENT
    for required in (
        "refs/heads/main",
        "github.run_attempt == 1",
        "github.actor_id == '205859440'",
    ):
        assert required in job["if"]
    assert "secrets." not in str(job["steps"][:-3])
    assert "daily_access authorize" in job["steps"][-4]["run"]
    for step, role in zip(job["steps"][-3:], ("DAILY", "RECOVERY", "BACKUP"), strict=True):
        assert set(step["env"]) == {
            "R2_ACCOUNT_ID",
            "CLOUDFLARE_ANALYTICS_TOKEN",
            role + "_ACCESS_KEY_ID",
            role + "_SECRET_ACCESS_KEY",
        }
        assert step["run"].strip().endswith("tools.daily_access " + role)


def _guard(role):
    storage = access.storage
    usage = storage.Usage(datetime.now(UTC), 5_000_000_000, 900, 150_000)
    bucket = storage.PUBLIC if role == "DAILY" else storage.PRIVATE
    config = storage.R2Config("a" * 32, "test", "test", bucket)
    return access.RollbackGuard(config, role, usage)


@pytest.mark.parametrize("role", ["DAILY", "RECOVERY", "BACKUP"])
def test_only_the_fixed_copy_is_writable_once_without_overwriting(role):
    guard = _guard(role)
    headers = {"Content-Length": str(len(access.release.BASE)), "If-None-Match": "*"}
    request = SimpleNamespace(method="PUT", url=guard.destination, headers=headers)
    guard(SimpleNamespace(method="HEAD", url=guard.denied))
    for bad in (
        dict(method="DELETE"),
        dict(url=guard.denied),
        dict(url=guard.prefix + "/worker/current.json"),
        dict(url=guard.prefix + "/" + access.storage.POINTER),
        dict(url=guard.prefix + "/generations/another"),
        dict(url=guard.destination + "?acl"),
        dict(headers={}),
        dict(headers={**headers, "If-Match": "old"}),
        dict(headers={**headers, "Content-Length": "0"}),
    ):
        with pytest.raises(ValueError):
            guard(SimpleNamespace(**(vars(request) | bad)))
    if role == "BACKUP":
        with pytest.raises(ValueError):
            guard(request)
        guard.verified = True
    guard(request)
    with pytest.raises(ValueError):
        guard(request)


class Conditional:
    def __init__(self, role, *, broad=False, writer=False):
        self.guard = _guard(role)
        self.broad = broad
        self.writer = writer
        self.saved = None
        self.created = 0

    @staticmethod
    def deny(status):
        raise ClientError({"ResponseMetadata": {"HTTPStatusCode": status}}, "check")

    def head_object(self, *, Bucket, Key):
        assert (Bucket, Key) == self.guard.other
        if not self.broad:
            self.deny(403)

    def get_object(self, *, Bucket, Key):
        assert (Bucket, Key) == (self.guard.bucket, self.guard.key)
        if self.saved is None:
            self.deny(404)
        return {"Body": BytesIO(self.saved)}

    def put_object(self, *, Bucket, Key, Body, ContentLength, IfNoneMatch):
        assert (Bucket, Key) == (self.guard.bucket, self.guard.key)
        assert IfNoneMatch == "*" and ContentLength == len(Body) and Body == access.release.BASE
        if not self.writer:
            self.deny(403)
        if self.saved is not None:
            self.deny(412)
        self.created += 1
        self.saved = Body


@pytest.mark.parametrize("role", ["DAILY", "RECOVERY"])
def test_bucket_scope_immutability_and_reader_permission_are_mandatory(role):
    client = Conditional(role, writer=True)
    access.prove_permissions(client)
    access.prove_permissions(client)
    assert client.created == 1
    reader = Conditional("BACKUP")
    with pytest.raises(ClientError):
        access.prove_permissions(reader)
    reader.saved = client.saved
    access.prove_permissions(reader)
    assert reader.created == 0
    reader.writer = True
    with pytest.raises(ClientError):
        access.prove_permissions(reader)
    with pytest.raises(ValueError):
        access.prove_permissions(Conditional(role, writer=True, broad=True))
    with pytest.raises(ClientError):
        access.prove_permissions(Conditional(role))
    client.saved = b"wrong"
    with pytest.raises(ValueError):
        access.prove_permissions(client)
    assert client.created == 1


@pytest.mark.parametrize(
    "bad", ["tag", "unrestricted", "reviewer", "bypass", "replacement", "wildcard"]
)
def test_daily_policy_is_main_branch_only_and_manual_protection_stays_intact(monkeypatch, bad):
    daily = dict(
        name=access.ENVIRONMENT,
        id=31694251042,
        protection_rules=[{"type": "branch_policy"}],
        deployment_branch_policy={"custom_branch_policies": True, "protected_branches": False},
    )
    branches = [dict(type="branch", name="main")]
    monkeypatch.setattr(
        access.policy,
        "api",
        lambda path: deepcopy(daily) if "?" not in path else dict(branch_policies=branches),
    )
    manual = {"publication_ready": True}
    monkeypatch.setattr(access.policy, "environment_audit", lambda: manual)
    access.check_environment()
    if bad == "tag":
        branches[0]["type"] = "tag"
    if bad == "wildcard":
        branches.append(dict(type="branch", name="*"))
    if bad == "replacement":
        daily["id"] += 1
    if bad == "unrestricted":
        daily["deployment_branch_policy"] = None
    if bad == "reviewer":
        daily["protection_rules"].append({"type": "required_reviewers"})
    if bad == "bypass":
        manual["publication_ready"] = False
    with pytest.raises(ValueError):
        access.check_environment()
