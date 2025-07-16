test:
	pytest

coverage:
	coverage run -m pytest

docs-live:
	mkdocs serve

docs-build:
	mkdocs build

build:
	python -m build

publish: build
	python -m twine upload --repository pypi dist/*
