test:
	pytest

coverage:
	coverage run -m pytest

livedocs:
	cd docs && make livehtml

build:
	python -m build

publish: build
	python -m twine upload --repository pypi dist/*
