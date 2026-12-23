.PHONY: setup world check test serve

setup:
	pip install -e '.[dev]'
world:
	niyukti build
check:
	niyukti check
test:
	ruff check . && ruff format --check . && mypy niyukti && pytest -q
serve:
	niyukti serve
