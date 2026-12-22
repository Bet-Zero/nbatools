.PHONY: setup check test test-data test-web build
PYTHON = .venv/bin/python

setup:
	python3 -m tools.restore_references
	uv sync --locked --extra api --extra dev
	npm --prefix frontend ci --no-audit --no-fund

check:
	.venv/bin/ruff check src api tools tests
	.venv/bin/ruff format --check src api tools tests
	npm --prefix frontend run lint

test:
	DATA_SOURCE=local NBATOOLS_DATA_ROOT="" NBATOOLS_DATA_GENERATION="" $(PYTHON) -m pytest -q

test-data:
	@test -n "$(NBATOOLS_DATA_ROOT)" && test -d "$(NBATOOLS_DATA_ROOT)/data" || (echo "Set NBATOOLS_DATA_ROOT to the directory containing the restored data/ folder." && exit 1)
	DATA_SOURCE=local NBATOOLS_DATA_ROOT="$(abspath $(NBATOOLS_DATA_ROOT))" $(PYTHON) -m pytest -q -m needs_data

test-web:
	npm --prefix frontend test

build:
	npm --prefix frontend run build

.PHONY: published-data
published-data:
	@$(PYTHON) -m tools.published_data > .venv/published-data.sh
	@echo 'Run . .venv/published-data.sh in this shell to use the verified local copy.'
