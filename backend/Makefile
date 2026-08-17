.PHONY: install dev seed eval test fmt clean

# Use `uv run` so commands always pick up the project venv created by `uv sync`.
RUN := uv run

install:
	uv sync || pip install -e ".[dev]"

dev:
	# Single worker, no --reload: keeps SQLite to one writer at a time so concurrent
	# draft/edit/ingest requests don't trip "database is locked". Add --reload if you're
	# actively editing backend code and accept the occasional retry.
	$(RUN) uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1

seed:
	$(RUN) python -m app.scripts.seed_samples

eval:
	$(RUN) python -m app.evaluation.runner

test:
	$(RUN) pytest -q

fmt:
	$(RUN) ruff format app tests
	$(RUN) ruff check --fix app tests

clean:
	rm -rf data/chroma data/bm25/*.pkl data/uploads/* data/app.db
	mkdir -p data/chroma data/bm25 data/uploads
