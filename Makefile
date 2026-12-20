PYTHON := .venv/bin/python
PIP := .venv/bin/pip

.PHONY: install install-dev run migrate makemigrations test check icons shell backup_db verify_backup

install:
	python3.12 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

install-dev:
	$(PIP) install -r requirements-dev.txt

run:
	$(PYTHON) manage.py runserver

migrate:
	$(PYTHON) manage.py migrate

makemigrations:
	$(PYTHON) manage.py makemigrations
	$(PYTHON) manage.py makemigrations --check --dry-run

test:
	$(PYTHON) -m pytest

check:
	$(PYTHON) manage.py check

icons:
	$(PYTHON) scripts/generate_icons.py

shell:
	$(PYTHON) manage.py shell

backup_db:
	$(PYTHON) scripts/backup_db.py backup

verify_backup:
	$(PYTHON) scripts/backup_db.py verify "$(BACKUP_FILE)" --branch "$(RESTORE_BRANCH)" --database "$(RESTORE_DATABASE)"
