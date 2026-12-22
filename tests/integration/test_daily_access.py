from copy import deepcopy

import pytest
import yaml

from tools import daily_access as access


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
    for step, role in zip(job["steps"][-3:], ("BACKUP", "RECOVERY", "DAILY"), strict=True):
        assert set(step["env"]) == {
            "R2_ACCOUNT_ID",
            "CLOUDFLARE_ANALYTICS_TOKEN",
            role + "_ACCESS_KEY_ID",
            role + "_SECRET_ACCESS_KEY",
        }
        assert step["run"].strip().endswith("tools.daily_access " + role)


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
