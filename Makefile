all: init locale staticfiles
MANAGE:="src/manage.py"

test:
	pytest

coverage:
	coverage run -m pytest

livedocs:
	cd docs && make livehtml

publish:
	flit publish