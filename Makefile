UV ?= uv
UV_CACHE_DIR := $(CURDIR)/.uv-cache
UV_PROJECT_ENVIRONMENT := $(CURDIR)/.venv
export UV_CACHE_DIR UV_PROJECT_ENVIRONMENT

MAP ?= data/maps/easy/01_linear_path.txt
ARGS ?=

.PHONY: install run debug clean lint

install:
	$(UV) sync

run:
	$(UV) run python -m src $(MAP) $(ARGS)

debug:
	$(UV) run python3 -m pdb -m src $(MAP) --gui none

clean:
	rm -rf .mypy_cache .pytest_cache .flake8_cache __pycache__
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name '*.py[co]' -delete

lint:
	$(UV) run flake8 . --exclude=.venv,.uv-cache,.venv,dist,build,.mypy_cache,.pytest_cache,.pytest_cache,*.egg-info
	$(UV) run mypy . --strict --exclude=.venv,.uv-cache,.venv,dist,build,.mypy_cache,.pytest_cache,.pytest_cache,*.egg-info