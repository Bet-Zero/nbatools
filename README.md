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

For real records, use [read-only access](docs/data.md#read-only-development).
In the same shell run the following commands.

```sh
make published-data && . .venv/published-data.sh
.venv/bin/nbatools-api
```

Open [the local website](http://127.0.0.1:8000). The default download follows
the active production pointer. The [release checkpoint](docs/development.md#release-decision)
identifies the live version and any separate candidate pins. Routine development
needs no private backup, publisher access or database rebuild.

- [Using the website and current status](docs/product.md)
- [Architecture and integration boundaries](docs/architecture.md)
- [Data coverage, acquisition and recovery](docs/data.md)
- [Statistical capabilities and basketball decisions](docs/statistics.md)
- [Development, testing and release](docs/development.md)

[Original project and history](https://github.com/Bet-Zero/nbatools/tree/archive/phase0-20261212)
