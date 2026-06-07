.PHONY: install test serve webhook seed demo docker clean
install:    ## install with dev + mcp extras
	pip install -e ".[dev,mcp]"
test:       ## run the test suite
	python -m pytest tests/ -q
serve:      ## run the live hub + API on :8090
	recruit-ops-serve
webhook:    ## run the Slack/Teams intake receiver on :8088
	recruit-ops-webhook
seed:       ## seed the demo shortlist
	recruit-ops-seed
demo:       ## offline end-to-end demo
	python -m recruit_documenter.pipeline --demo
docker:     ## build and run the container
	docker compose up --build
clean:
	rm -rf .pytest_cache __pycache__ */__pycache__ *.egg-info shortlists.json mock_crm_store.json
