# NBA Tools

This branch is the foundation for a structured, composable NBA statistics product.
It preserves the website, independent calculations, data acquisition and recovery.
Structured search requires a [verified local generation](docs/data.md#reproduce-the-held-generation).

Use a full Git clone, Python 3.12, uv, Node 22, npm and Make. Run these commands
from the repository root. Setup [restores the reference files](docs/data.md#restore-reference-files)
from the original Git objects and checks their hashes.

```sh
make setup
make check test test-web build
.venv/bin/nbatools-api
```

Open the local address printed by the server. No credentials are needed.
See the [development guide](docs/development.md) for focused commands.

- [Product goals and roadmap](docs/product.md)
- [Architecture and integration boundaries](docs/architecture.md)
- [Data coverage, acquisition and recovery](docs/data.md)
- [Statistical capabilities and basketball decisions](docs/statistics.md)
- [Development, testing and release](docs/development.md)

[Original project and history](https://github.com/Bet-Zero/nbatools/tree/archive/phase0-20261212)
