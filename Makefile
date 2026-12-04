.DEFAULT_GOAL := test
.PHONY: lint unit integration test demo

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .

unit:
	uv run --locked pytest tests/unit

integration:
	scripts/stack.sh python -m pytest -p no:cacheprovider tests/integration

test: lint unit integration

demo:
	scripts/stack.sh python -m meter.cli demo
