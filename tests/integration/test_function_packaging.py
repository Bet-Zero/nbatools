"""Keep serving imports within the dependencies of the deployed handler."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path


def test_basic_http_and_cache_telemetry_need_no_statistical_packages():
    # Exclude the developer environment, including packages imported during collection.
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            """
import sys
sys.path.insert(0, 'src')
from nbatools.http import vercel_functions, vercel_http
from nbatools.operations.operational_observability import log_request_complete

assert vercel_functions.health_response()[0] == 200
assert vercel_functions.ui_response()[0] == 200
log_request_complete(request_id='check', endpoint='/health', method='GET',
                     status=200, duration_ms=1)
""",
        ],
        check=True,
    )


def test_each_handler_has_an_isolated_bundle_and_bounded_runtime():
    config = json.loads(Path("vercel.json").read_text())
    handlers = config["functions"]
    assert set(handlers) == {str(path) for path in Path("api").rglob("*.py")}
    durations = {"query": 20, "structured_query": 20, "freshness": 60, "readiness": 60}
    for path, options in handlers.items():
        assert options["includeFiles"] == path
        assert options["excludeFiles"] == "**"
        assert options["memory"] == 1024
        assert options["maxDuration"] == durations.get(Path(path).stem, 10)
    routes = {item["source"]: item["destination"] for item in config["rewrites"]}
    assert len(routes) == len(config["rewrites"])
    assert all(dest.split("?")[0].lstrip("/") + ".py" in handlers for dest in routes.values())
    # The original api/index.py also served the directory with a trailing slash.
    for alias in ("/", "/api", "/api/", "/api/index{.py}?"):
        assert routes[alias] == "/api/web/shell"
    assert routes["/api/artwork{.py}?"] == "/api/storage/artwork"
    assert routes["/assets/index-fallback.js"] == routes["/api/ui_fallback_asset{.py}?"]
    assert routes["/assets/:path*"] == routes["/api/assets{.py}?"] + "?path=assets/:path*"


def test_serving_distribution_reports_the_application_version():
    def project(directory):
        return tomllib.loads(Path(directory, "pyproject.toml").read_text())["project"]

    assert project("src")["version"] == project(".")["version"]
