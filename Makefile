# `make check` = lint + typecheck + tests, the same command CI runs. Needs uv, Node and `npm ci --prefix ui`.
.PHONY: check lint typecheck test
check: lint typecheck test
lint:
	uvx ruff@0.17.6 check .
	npm --prefix ui run lint --silent
typecheck:
	uvx mypy@2.4.1 lc_checker worker scripts
	cd ui && npx tsc -b
test:
	python3 -m unittest
	node --test scripts/hooks/guard.check.mjs
