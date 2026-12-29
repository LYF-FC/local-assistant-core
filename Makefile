.PHONY: check backend frontend policy
check: backend frontend policy
backend:
	cd backend && uv sync --locked --extra dev
	cd backend && uv run --locked ruff check . ../pdf-worker && uv run --locked ruff format --check . ../pdf-worker
	cd backend && uv run --locked pytest -m 'not integration' --allow-unix-socket --cov=app --cov-report=term-missing
frontend:
	cd frontend && npm ci --ignore-scripts && npm test && npm run build
policy:
	cd backend && uv run --locked python ../scripts/check_repository.py
	cd backend && uv run --locked python ../scripts/test_ci_scope.py
	python3 scripts/test_mvp01_owner.py
	python3 -B scripts/test_answers_local_trial.py
	python3 -B scripts/test_answers_host_observe.py
	python3 -B scripts/test_mvp01_isolated_preflight.py
	python3 -B scripts/cobrain/test_cobrain.py
	python3 -B scripts/readiness/test_readiness.py
	bash scripts/backup/test-nightly.sh
	bash scripts/backup/test-install.sh
	bash scripts/backup/test-restore-drill.sh
	python3 -B scripts/test_recording.py
	python3 -B scripts/test_external_access_config.py
