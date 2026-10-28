.PHONY: setup test lint demo baseline eval study hard plot lock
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
study:            ## deployment-study batches on the local tier, published to docs/results/ (cloud: see README)
	python eval/run_eval.py --tiers local --repeats 3 --prompt v2 --no-escalation --label local-8b-v2 --publish
	python eval/run_eval.py --tiers local --local-model llama3.2:3b --repeats 3 --prompt v2 --no-escalation --label local-3b-v2 --publish
hard:             ## the hard scenarios on local 8B and the cloud, published to docs/results/
	python eval/run_eval.py --tiers local --only hard --repeats 3 --prompt v2 --no-escalation --label hard-local-8b-v2 --publish
	python eval/run_eval.py --tiers cloud --only hard --repeats 3 --prompt v2 --label hard-cloud-v2 --publish
plot:             ## charts and table from docs/results/*.summary.json
	python eval/plot.py
lock:             ## pin exact versions after the first install
	pip freeze > requirements.lock.txt
