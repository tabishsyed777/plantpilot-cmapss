PY := .venv/bin/python

.PHONY: all setup info train replay demo demo-inject eval rag adapter-demo ui serve test clean

all: info

setup:
	uv venv --python python3.12 .venv
	uv pip install -e ".[dev]"

info:
	$(PY) -m plantpilot.cli info

train:
	$(PY) -m plantpilot.cli train

replay:
	$(PY) -m plantpilot.cli replay --engines 5

demo:
	$(PY) -m plantpilot.cli demo --engines 5

demo-inject:
	$(PY) -m plantpilot.cli demo --engines 3 --inject

eval:
	$(PY) -m plantpilot.cli eval

rag:
	$(PY) -m plantpilot.cli rag --query "HPC blade fouling compressor degradation"

adapter-demo:
	$(PY) -m plantpilot.cli adapter-demo

ui:
	$(PY) -m streamlit run plantpilot/frontend/app.py

serve:
	$(PY) -m plantpilot.cli serve

test:
	$(PY) -m pytest

clean:
	rm -rf artifacts .pytest_cache
