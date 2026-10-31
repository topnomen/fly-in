UV ?= uv
UV_CACHE_DIR := $(CURDIR)/.uv-cache
UV_PROJECT_ENVIRONMENT := $(CURDIR)/.venv
MAP ?= data/maps/easy/01_linear_path.txt
ARGS ?=

export UV_CACHE_DIR
export UV_PROJECT_ENVIRONMENT

.PHONY: install run run-terminal run-plain run-pygame run-raylib run-challenger debug clean lint lint-strict test bench

install:
	$(UV) sync --extra gui --extra dev

run:
	@$(UV) run --quiet --extra gui fly-in $(MAP) --gui auto $(ARGS)

run-terminal:
	@$(UV) run --quiet --extra gui fly-in $(MAP) --gui none --visual --animate $(ARGS)

run-plain:
	@$(UV) run --quiet --extra gui fly-in $(MAP) --gui none $(ARGS)

run-pygame:
	@$(UV) run --quiet --extra gui fly-in $(MAP) --gui pygame $(ARGS)

run-raylib:
	@$(UV) run --quiet --extra gui fly-in $(MAP) --gui raylib $(ARGS)

run-challenger:
	@$(UV) run --quiet --extra gui fly-in data/maps/challenger/01_the_impossible_dream.txt --gui auto $(ARGS)

debug:
	$(UV) run --extra gui python -m pdb -m flyin $(MAP) --gui none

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
	$(UV) run --extra dev python -m unittest discover -s tests -v

bench:
	$(UV) run python tools/benchmark.py
