# outbreak-watch: synthetic ER surveillance pipeline
VENV   ?= .venv
PY     := $(VENV)/bin/python
DBT    := $(CURDIR)/$(VENV)/bin/dbt
SEED   ?= 42

export OUTBREAK_DATA_DIR := $(CURDIR)/data
export OUTBREAK_DB       := $(CURDIR)/data/outbreak.duckdb
export DBT_PROFILES_DIR  := $(CURDIR)/dbt

.PHONY: setup generate intake triage-ward detect evaluate run test dashboard all clean

setup:            ## create virtualenv and install pinned dependencies
	python3 -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -r requirements.txt

generate:         ## synthesize hospital feeds + ground truth into data/
	mkdir -p data
	$(PY) -m src.generate --seed $(SEED)

intake:
	$(PY) -m src.intake

triage-ward:      ## dbt: triage + ward models and their tests
	cd dbt && $(DBT) build

detect:
	$(PY) -m src.detect

evaluate:
	$(PY) -m src.evaluate

run: intake triage-ward detect evaluate   ## full pipeline on generated data

test:             ## dbt tests + pytest (pytest builds its own copy of the pipeline)
	cd dbt && $(DBT) test
	$(PY) -m pytest -q

dashboard:
	$(VENV)/bin/streamlit run dashboard/app.py

all: setup generate run test

clean:
	rm -rf data dbt/target dbt/logs .pytest_cache
