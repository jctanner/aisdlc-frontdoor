.PHONY: backend frontend dev

UV_CACHE_DIR ?= /tmp/aisdlc-front-door-uv-cache

backend:
	uv run --directory src/backend --with fastapi --with 'uvicorn[standard]' --with claude-agent-sdk --with python-dotenv uvicorn main:app --host 0.0.0.0 --reload --port 8000

frontend:
	npm --prefix src/frontend run dev -- --host 0.0.0.0

dev:
	UV_CACHE_DIR=$(UV_CACHE_DIR) uv run --with honcho honcho start -e .env -f Procfile.dev
