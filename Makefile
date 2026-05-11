.PHONY: test lint typecheck verify docker-build ingest-sample train-baseline backtest-baseline serve-api production-run

test:
	python -m pytest

lint:
	python -m ruff check .

typecheck:
	python -m compileall -q src tests

verify: test lint typecheck

docker-build:
	docker build -t signal-xi:local .

ingest-sample:
	python -m fp.cli.main ingest-sample

train-baseline:
	python -m fp.cli.main train-baseline

backtest-baseline:
	python -m fp.cli.main backtest-baseline

serve-api:
	python -m uvicorn fp.api.main:app --reload

production-run:
	python -m fp.cli.main production-run --bankroll 1000 --limit 20
