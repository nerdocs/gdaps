test:
	uv run pytest

coverage:
	uv run coverage run -m pytest

docs-live:
	uv run mkdocs serve

docs-build:
	uv run mkdocs build

build:
	uv build

publish: build
	uv publish
