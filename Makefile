.PHONY: setup auth run dev check

setup:
	uv sync --group dev
	npm --prefix frontend ci
	npm --prefix frontend run build
	uv run pre-commit install

auth:
	uv run python setup_oauth.py

run:
	uv run uvicorn web.backend:app --host 127.0.0.1 --port 8787

dev:
	npm --prefix frontend run dev

check:
	uv run python scripts/check_public_safety.py
	uv run pytest -q
	npm --prefix frontend run build
