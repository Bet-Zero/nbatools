import typer

from nbatools import __version__ as APP_VERSION
from nbatools.cli.ops import app as ops_app
from nbatools.cli.pipeline import app as pipeline_app
from nbatools.cli.processing import app as processing_app
from nbatools.cli.raw import app as raw_app

APP_NAME = "nbatools-cli"
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8000

app = typer.Typer(help="Acquire, validate, process and maintain NBA data.", no_args_is_help=True)


@app.command("version")
def version():
    """Show the installed CLI version."""
    print(f"{APP_NAME} {APP_VERSION}")


app.add_typer(
    raw_app,
    name="raw",
    help="Pull raw data from the NBA API.",
)

app.add_typer(
    processing_app,
    name="processing",
    help="Validate and build processed features from raw data.",
)

app.add_typer(
    ops_app,
    name="ops",
    help="Pipeline operations: backfill, manifest, inventory.",
)

app.add_typer(
    pipeline_app,
    name="pipeline",
    help="Refresh, rebuild, backfill, and status workflows.",
)


@app.command("serve")
def serve(
    host: str = typer.Option(DEFAULT_API_HOST, "--host", help="Bind host."),
    port: int = typer.Option(DEFAULT_API_PORT, "--port", help="Bind port."),
    reload: bool = typer.Option(False, "--reload", help="Enable auto-reload for development."),
):
    """Start the local nbatools API server."""
    try:
        import uvicorn
    except ImportError:
        print("uvicorn is required. Install with: pip install 'nbatools[api]'")
        raise typer.Exit(code=1)
    uvicorn.run("nbatools.http.api:app", host=host, port=port, reload=reload)


@app.command("structured-query")
def structured_query(request: str):
    """Execute a JSON request or read it from stdin with '-'."""
    import sys

    _search(
        "/structured-query", sys.stdin.buffer.read(8193) if request == "-" else request.encode()
    )


def _search(endpoint: str, raw: bytes):
    import json

    from nbatools.http.admission_control import AdmissionRejected, parse_and_validate_json_body
    from nbatools.http.search import run_search

    try:
        body = parse_and_validate_json_body(raw, endpoint)
    except (ValueError, AdmissionRejected) as exc:
        raise typer.BadParameter(str(exc)) from exc
    status, result = run_search(endpoint, body)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    if status != 200:
        raise typer.Exit(1)


@app.command("query")
def query(question: str):
    """Translate a basketball question and run its resolved request."""
    import json

    _search("/query", json.dumps({"query": question}, ensure_ascii=False).encode())
