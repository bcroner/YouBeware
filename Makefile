# make setup   install everything (needs Python 3.12+, Node 22.22+, a C++17 compiler)
# make demo    fill an empty database with invented people and stories
# make run     serve the whole site at http://localhost:8000
# make test    run every test
PYTHON ?= python3
VENV   := $(CURDIR)/.venv
MANAGE := cd backend && YOUBEWARE_DEBUG=1 $(VENV)/bin/python manage.py

.PHONY: setup bridge frontend demo run test
setup: bridge frontend
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install -q -r backend/requirements.txt
	$(MANAGE) migrate

bridge:
	test -f third_party/NOMGR/NOMGR.cpp || git submodule update --init
	$(MAKE) -C nomgr_bridge

frontend:
	cd frontend && npm ci && npm run build

demo:
	$(MANAGE) seed_demo

run:
	$(MANAGE) runserver

test:
	$(MANAGE) test
	cd frontend && npm test -- --watch=false
