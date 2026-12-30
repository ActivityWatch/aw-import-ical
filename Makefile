typecheck:
	poetry run mypy . --ignore-missing-imports

test:
	poetry run pytest
