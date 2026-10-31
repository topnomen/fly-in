UV ?= uv
UV_CACHE_DIR := $(CURDIR)/.uv-cache
UV_PROJECT_ENVIRONMENT := $(CURDIR)/.venv
MAP ?= data/maps/easy/01_linear_path.txt

export UV_CACHE_DIR
export UV_PROJECT_ENVIRONMENT

.PHONY: install run run-pygame run-raylib run-challenger debug clean lint lint-strict test bench

install:
	$(UV) sync --extra gui --extra dev

run:
	@$(UV) run --quiet --extra gui python3 -m src $(MAP)

run-pygame:
	@$(UV) run --quiet --extra gui python3 -m src $(MAP) --gui pygame

run-raylib:
	@$(UV) run --quiet --extra gui python3 -m src $(MAP) --gui raylib

run-challenger:
	@$(UV) run --quiet --extra gui python3 -m src data/maps/challenger/01_the_impossible_dream.txt

debug:
	$(UV) run --extra gui python3 -m pdb -m src $(MAP)

clean:
	rm -rf .mypy_cache .pytest_cache .flake8_cache __pycache__
	find src tests tools -type d -name __pycache__ -prune -exec rm -rf {} +
	find src tests tools -type f -name '*.py[co]' -delete

lint:
	$(UV) run --extra dev flake8 .
	$(UV) run --extra dev mypy . --warn-return-any --warn-unused-ignores --ignore-missing-imports --disallow-untyped-defs --check-untyped-defs

lint-strict:
	$(UV) run --extra dev flake8 .
	$(UV) run --extra dev mypy . --strict

test:
	$(UV) run --extra dev python3 -m unittest discover -s tests -v

bench:
	$(UV) run python3 tools/benchmark.py
