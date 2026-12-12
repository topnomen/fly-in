UV ?= uv
UV_CACHE_DIR := $(CURDIR)/.uv-cache
UV_PROJECT_ENVIRONMENT := $(CURDIR)/.venv
export UV_CACHE_DIR UV_PROJECT_ENVIRONMENT

MAP ?= data/maps/easy/01_linear_path.txt
ARGS ?=

.PHONY: install run debug clean lint

install:
	$(UV) sync --extra gui --extra dev

run:
	$(UV) run --extra gui python3 main.py $(MAP) $(ARGS)

debug:
	$(UV) run --extra gui python3 -m pdb main.py $(MAP) --gui none

clean:
	rm -rf .mypy_cache .pytest_cache .flake8_cache __pycache__
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name '*.py[co]' -delete

lint:
	$(UV) run --extra dev flake8 .
	$(UV) run --extra dev mypy . --strict
