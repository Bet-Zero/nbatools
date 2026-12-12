# NBA Tools

Search NBA games, compare players and inspect the evidence behind an answer.
The website, HTTP adapters and CLI run the same structured calculations.
English search translates a question into those editable conditions.

Use a full Git clone, Python 3.12, uv, Node 22, npm and Make. Run these commands
from the repository root. Setup [restores the reference files](docs/data.md#restore-reference-files)
from the original Git objects and checks their hashes.

```sh
make setup
make check test test-web build
```

[Restore the held data](docs/data.md#reproduce-the-held-generation) once and keep
its variables in this shell. [Rebuild the candidate](docs/data.md#rebuild-the-candidate)
for the later slate and additional evidence. Start `.venv/bin/nbatools-api` and
open [the local website](http://127.0.0.1:8000). No credentials are needed.
See the [development guide](docs/development.md) for CLI examples and checks.

- [Using the website and current status](docs/product.md)
- [Architecture and integration boundaries](docs/architecture.md)
- [Data coverage, acquisition and recovery](docs/data.md)
- [Statistical capabilities and basketball decisions](docs/statistics.md)
- [Development, testing and release](docs/development.md)

[Original project and history](https://github.com/Bet-Zero/nbatools/tree/archive/phase0-20261212)
