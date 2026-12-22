"""Disposable local DuckDB experiment. Never imported by the application.

Use a private scratch directory. Compare selectivity on an existing numeric box
predicate, grouped totals and aligned comparisons or membership joins.
Basketball semantics, evidence, ordering, response sizes and deadlines stay
in the real application.
"""

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import Timer
from time import monotonic

from nbatools.data import player_games
from nbatools.data.data_source import current_data_generation, data_generation_context
from nbatools.data.seasons import int_to_season
from nbatools.data.verified import inventory
from nbatools.deadlines import remaining_query_work
from nbatools.engine import page, selection, stat_lines
from nbatools.engine.study import bindings, games, match, result
from nbatools.engine.study.models import Source, StudyRequest
from nbatools.statistics.stat_lines import MEASURES, VERSION

INPUTS = {k for spec in MEASURES.values() for k in spec.inputs} - {"wl"}
SCHEMA = 1
_ACTIVE = ContextVar("experiment_connection", default=None)


@contextmanager
def calculator(*paths):
    if (active := _ACTIVE.get()) is not None:
        yield active
        return
    import duckdb

    with duckdb.connect(
        config=dict(
            threads=1,
            memory_limit="128MiB",
            max_temp_directory_size="0B",
            autoinstall_known_extensions=False,
            autoload_known_extensions=False,
        )
    ) as connection:
        if paths:
            connection.execute("SET allowed_paths = ?", [[str(path) for path in paths]])
        connection.execute("SET enable_external_access = false")
        connection.execute("SET lock_configuration = true")
        cancel = Timer(remaining_query_work() or 16.5, connection.interrupt)
        cancel.start()
        try:
            yield connection
        finally:
            cancel.cancel()


def totals(batch, rows, inputs):
    import numpy as np
    import pandas as pd

    if not inputs:
        return {}
    if not set(inputs) <= INPUTS.intersection(rows) or batch.width:
        raise ValueError("Use complete box columns for the grouped benchmark")
    frame = rows[inputs].iloc[batch.index].reset_index(drop=True)
    frame["bucket"] = np.repeat(np.arange(len(batch.lengths)), batch.lengths)
    # Identifiers come exclusively from catalog inputs. SQL never receives
    # request text, paths, expression fragments or user-defined aliases.
    expressions = [f'if(count("{k}")=count(*),sum("{k}"),NULL)::DOUBLE' for k in inputs]
    with calculator() as db:
        db.register("facts", pd.DataFrame(frame))
        result = db.execute(
            f"SELECT {','.join(expressions)} FROM facts GROUP BY bucket ORDER BY bucket"
        ).df()
        db.unregister("facts")
    return {k: result.iloc[:, i].to_numpy() for i, k in enumerate(inputs)}


def predicate(rows, step, *, negate=False):
    import pandas as pd

    if step.stat not in INPUTS or step.owner != "subject" or negate:
        raise ValueError("The benchmark supports positive subject box tests only")
    terms, params = [], []
    for sign, strict, bound in (
        (">", step.strict_min, step.min_value),
        ("<", step.strict_max, step.max_value),
    ):
        if bound is not None:
            terms.append("credit " + sign + ("" if strict else "=") + " ?")
            params.append(bound)
    with calculator() as db:
        db.register("facts", pd.DataFrame({"credit": rows[step.stat]}))
        result = db.execute(f"SELECT {' AND '.join(terms)} AS hit FROM facts", params).df()
        db.unregister("facts")
    return pd.Series(result.hit.array, index=rows.index, dtype="boolean")


def lookup(facts, reference, on):
    """Benchmark the aligned, unique comparison keys used by the full request."""
    import numpy as np

    aligned = {
        "season": "season",
        "player": "player",
        "team": "team",
        "player_id": "player",
        "team_id": "team",
        "opponent_team_id": "team",
    }
    if (
        not on
        or any(aligned.get(k) != v for k, v in on.items())
        or len(set(on.values())) != len(on)
    ):
        raise ValueError("Only aligned season, subject or opponent keys are benchmarked")
    keys = list(on.values())
    if reference.duplicated(keys).any() or reference[keys].isna().any(axis=None):
        raise ValueError("Reference keys must be unique and known")
    left = facts[list(on)].rename(columns=on).assign(pos=np.arange(len(facts)))
    right = reference[keys].assign(ref=np.arange(len(reference)))
    with calculator() as db:
        db.register("candidates", left)
        db.register("targets", right)
        columns = ", ".join(f'"{key}"' for key in keys)
        answer = db.execute(
            f"SELECT coalesce(ref,-1) AS idx FROM candidates LEFT JOIN targets "
            f"USING ({columns}) ORDER BY pos"
        ).df()
        db.unregister("candidates")
        db.unregister("targets")
    return answer.idx.to_numpy(dtype=int)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dependency():
    items = sorted((name, entry.sha256) for name, entry in inventory().items())
    return hashlib.sha256(json.dumps(items).encode()).hexdigest()


def partition(folder, season, kind):
    if season != int_to_season(int(season[:4])) or kind not in {"Regular Season", "Playoffs"}:
        raise ValueError("Invalid competition")
    path = folder / f"{season}-{kind.split()[0]}.parquet"
    if path.is_symlink() or path.with_suffix(".json").is_symlink():
        raise ValueError("Expected private scratch files")
    return path


def read(path, proof):
    import pandas as pd

    if proof["sha256"] != digest(path):
        raise ValueError("Changed partition")
    with calculator(path) as db:
        result = db.execute("SELECT * FROM read_parquet(?)", [str(path)]).df()
    return pd.DataFrame(result).astype(proof["types"])


def prepare(folder, start, end, kind):
    import pandas as pd

    with data_generation_context() as generation:
        source = dependency()
        for year in range(start, end + 1):
            season = int_to_season(year)
            path = partition(folder, season, kind)
            if path.exists() or path.with_suffix(".json").exists():
                raise ValueError("Use a new temporary directory")
            rows = player_games._read_season(season, kind)
            with calculator(path) as db:
                db.register("facts", rows)
                db.execute("COPY facts TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(path)])
            proof = dict(
                generation=generation,
                source=source,
                schema=SCHEMA,
                definition=VERSION,
                sha256=digest(path),
                types=rows.dtypes.astype(str).to_dict(),
            )
            pd.testing.assert_frame_equal(rows, read(path, proof), check_exact=True)
            path.with_suffix(".json").write_text(json.dumps(proof))


def install(mode, directory):
    """Instrumentation is local to a fresh measure_search process."""
    timers = dict(read=0.0, calculation=0.0, prepared_bytes=0, setup=0.0)
    execute = page.execute
    study = result.evaluate

    def with_connection(request, **kwargs):
        # One restricted calculator per request, created inside the same
        # admitted worker. No connection startup penalty per partition.
        start = monotonic()
        paths = []
        if mode.startswith("parquet"):
            folder = Path(directory).resolve()
            if isinstance(request, StudyRequest):
                paths = [
                    partition(folder, int_to_season(y), stage.season_type)
                    for stage in request.stages
                    if isinstance(stage, Source)
                    for y in stage.years
                ]
            else:
                years = range(
                    int(request.season[:4]), int((request.end_season or request.season)[:4]) + 1
                )
                paths = [partition(folder, int_to_season(y), request.season_type) for y in years]
        with calculator(*paths) as db:
            token = _ACTIVE.set(db)
            timers["setup"] += monotonic() - start
            try:
                run = study if isinstance(request, StudyRequest) else execute
                return run(request, **kwargs)
            finally:
                _ACTIVE.reset(token)

    if mode != "baseline":
        page.execute = with_connection
        result.evaluate = with_connection

    def timed(name, fn):
        def call(*args, **kwargs):
            start = monotonic()
            try:
                return fn(*args, **kwargs)
            finally:
                timers[name] += monotonic() - start

        return call

    hashes = {}

    def prepared(season, kind):
        path = partition(Path(directory).resolve(), season, kind)
        proof = json.loads(path.with_suffix(".json").read_text())
        generation = current_data_generation()
        if generation not in hashes:
            hashes[generation] = dependency()
        source = hashes[generation]
        if (proof["source"], proof["generation"], proof["schema"], proof["definition"]) != (
            source,
            current_data_generation(),
            SCHEMA,
            VERSION,
        ):
            raise ValueError("Wrong generation, schema or definitions")
        timers["prepared_bytes"] += path.stat().st_size
        return read(path, proof)

    use_sql = mode in ("duckdb", "parquet-duckdb")
    player_games._read_season = timed(
        "read", prepared if mode.startswith("parquet") else player_games._read_season
    )
    selection.threshold = timed("calculation", predicate if use_sql else selection.threshold)
    stat_lines.totals_for = timed("calculation", totals if use_sql else stat_lines.totals_for)
    games.totals_for = stat_lines.totals_for
    match.lookup = timed("calculation", lookup if use_sql else match.lookup)
    bindings.lookup = match.lookup
    return timers


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("start", type=int)
    parser.add_argument("end", type=int)
    parser.add_argument("competition", choices=["Regular Season", "Playoffs"])
    args = parser.parse_args()
    if (
        os.environ.get("DATA_SOURCE") != "local"
        or not os.environ.get("NBATOOLS_DATA_ROOT")
        or not 1996 <= args.start <= args.end <= 2026
    ):
        parser.error("Choose the local generation and a bounded season range")
    prepare(args.folder.resolve(), args.start, args.end, args.competition)
