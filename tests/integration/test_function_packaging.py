"""Keep serving imports within the dependencies of the deployed handler."""

import subprocess
import sys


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
