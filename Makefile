.PHONY: setup test lint demo baseline eval lock
setup:            ## create venv and install (uv if present, else pip)
	@command -v uv >/dev/null && uv venv && uv pip install -r requirements.txt -e . || (python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -e .)
test:
	pytest -q
lint:
	ruff check agent eval tests
demo:             ## mock run, no model or key required
	python -m agent.cli triage samples/oom_kill.log --tier mock --platform qemuarm64 --symptom "telemetry dies a minute after boot" --image 6.6.52-yocto-standard-image2
baseline:
	python -m agent.cli baseline samples/oom_kill.log
eval:             ## mock evaluation over all scenarios
	python eval/run_eval.py --tiers mock --repeats 1
lock:             ## pin exact versions after the first install
	pip freeze > requirements.lock.txt
