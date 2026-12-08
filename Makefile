.PHONY: lint test test-data demo run report dictionary

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright
	uv run shiftwise dictionary --check

test:
	uv run pytest

test-data:
	uv run pytest -m data

demo:
	uv run shiftwise demo

run:
	uv run shiftwise run

report:
	uv run shiftwise report

dictionary:
	uv run shiftwise dictionary
