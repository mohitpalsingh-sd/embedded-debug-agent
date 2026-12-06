.PHONY: setup test lint demo baseline eval study hard v3 route auto route-check real real-pi repairs plot report report-outputs lock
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
v3:               ## held-out cases on v2 (local and cloud), then prompt v3 on local 8B, hard and easy
	python eval/run_eval.py --tiers local --ids h9_cgroup_oom_then_device_timeout,h10_one_off_crash_then_missing_binary --repeats 3 --prompt v2 --no-escalation --label holdout-local-8b-v2 --publish
	python eval/run_eval.py --tiers cloud --ids h9_cgroup_oom_then_device_timeout,h10_one_off_crash_then_missing_binary --repeats 3 --prompt v2 --label holdout-cloud-v2 --publish
	python eval/run_eval.py --tiers local --only hard --repeats 3 --prompt v3 --no-escalation --label hard-local-8b-v3 --publish
	python eval/run_eval.py --tiers local --only easy --repeats 3 --prompt v3 --no-escalation --label local-8b-v3 --publish
route:            ## routing policies simulated from the published v2 local and cloud batches (no model calls)
	python eval/route_sim.py --local docs/results/local-8b-v2.csv docs/results/hard-local-8b-v2.csv docs/results/holdout-local-8b-v2.csv --cloud docs/results/cloud-v2.csv docs/results/hard-cloud-v2.csv docs/results/holdout-cloud-v2.csv --out docs/results/routing.md
report:           ## build docs/report/AAI530-Group2-Embedded-Debug-Agent-report.pdf (needs a TeX distribution, e.g. MacTeX or BasicTeX + latexmk)
	cd docs/report && latexmk -g -pdf -jobname=AAI530-Group2-Embedded-Debug-Agent-report -interaction=nonstopmode report.tex && latexmk -c -jobname=AAI530-Group2-Embedded-Debug-Agent-report
report-outputs:   ## copy the 3B model's raw collapsed reply into the report appendix
	python -c "import csv,glob; f=sorted(glob.glob('eval/results/*collapse-3b-v2.csv'))[-1]; r=[x for x in csv.DictReader(open(f)) if x['error']][0]; t=r['error']+'\n\n--- last raw reply ---\n'+r['last_reply']+'\n'; open('docs/report/outputs/collapse_3b_reply.txt','w').write(t.encode('ascii','replace').decode())"
auto:             ## the routing rule live: all scenarios with --tiers auto, published as auto-v2
	python eval/run_eval.py --tiers auto --repeats 3 --prompt v2 --label auto-v2 --publish
route-check:      ## compare the live auto-v2 batch with the replay's prediction (no model calls)
	python eval/route_sim.py --local docs/results/local-8b-v2.csv docs/results/hard-local-8b-v2.csv docs/results/holdout-local-8b-v2.csv --cloud docs/results/cloud-v2.csv docs/results/hard-cloud-v2.csv docs/results/holdout-cloud-v2.csv --actual docs/results/auto-v2.csv --check-out docs/results/routing-check.md
real:             ## the five real qemuarm64 fault logs (samples/real/), local 8B and cloud, prompt v2, published
	python eval/run_eval.py --scenarios eval/scenarios_real.yaml --tiers local --repeats 3 --prompt v2 --no-escalation --label real-local-8b-v2 --publish
	python eval/run_eval.py --scenarios eval/scenarios_real.yaml --tiers cloud --repeats 3 --prompt v2 --label real-cloud-v2 --publish
real-pi:          ## the Raspberry Pi 3B+ logs (samples/real-pi/): local 8B, cloud and the routing rule, prompt v2, published
	python eval/run_eval.py --scenarios eval/scenarios_real_pi.yaml --tiers local --repeats 3 --prompt v2 --no-escalation --label real-pi-local-8b-v2 --publish
	python eval/run_eval.py --scenarios eval/scenarios_real_pi.yaml --tiers cloud --repeats 3 --prompt v2 --label real-pi-cloud-v2 --publish
	python eval/run_eval.py --scenarios eval/scenarios_real_pi.yaml --tiers auto --repeats 1 --prompt v2 --label real-pi-auto-v2 --publish
repairs:          ## the closed loop over the five real faults on QEMU, approved in advance (emulated targets only)
	python eval/run_repairs.py --target lab/profiles/qemuarm64.yaml --label v2
plot:             ## charts and table from docs/results/*.summary.json
	python eval/plot.py
lock:             ## pin exact versions after the first install
	pip freeze > requirements.lock.txt
