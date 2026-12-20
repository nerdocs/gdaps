.PHONY: test coverage docs-live docs-build build publish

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

# twine, not `uv publish`: only twine reads the token from ~/.pypirc. Only the
# current version is uploaded; dist/ keeps older builds.
VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' gdaps/__init__.py)

publish: build
	uv tool run twine upload -r pypi dist/gdaps-$(VERSION)*
