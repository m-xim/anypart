set shell := ["bash", "-eu", "-o", "pipefail", "-c"]
set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

_default:
    @just --list --unsorted

install:
    uv sync --all-groups

format:
    uv run --group lint ruff format
    uv run --group lint ruff check --fix

lint:
    uv run --group lint ruff check
    uv run --group lint ruff format --check
    uv run --group lint slotscheck -m anypart
    uv run --group lint lint-imports
    uv run --group lint typos
    uv run --group lint zizmor .github

type-check:
    uv run --group lint --group bench mypy
    uv run --group lint --group bench ty check

test *args:
    uv run pytest {{args}}

cov:
    uv run coverage run -m pytest
    uv run coverage report
    uv run coverage xml

benchmarks *args:
    uv run --group bench python -I benchmarks/report.py {{args}}

check: lint type-check cov

# Advisory reports: review findings against the public API and dynamic hooks.
audit: audit-duplicates audit-complexity audit-dead-code

audit-duplicates:
    uv tool run --from pylint==4.1.3 pylint --disable=all --enable=duplicate-code --exit-zero src/anypart

audit-complexity:
    uv tool run --from radon==6.0.1 radon cc src --show-complexity --min C

audit-dead-code *args:
    uv tool run --python 3.12 --from deadtrace==0.1.0a6 deadtrace scan . --require-complete {{args}}
