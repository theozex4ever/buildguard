# Run after dependency setup (see README). The demo uses synthetic records only.
.PHONY: demo check test test-ui smoke regression

BROWSER ?= chrome

demo:
	BUILDGUARD_MODE=demo python -m flask --app app init-db
	BUILDGUARD_MODE=demo python -m flask --app app seed-demo
	BUILDGUARD_MODE=demo python -m flask --app app run

# Everything that needs no browser.
check:
	python -m ruff check .
	python -m ruff format --check .
	$(MAKE) test

test:
	python -m pytest tests/unit tests/services tests/api tests/integration tests/runner

# One browser: make test-ui BROWSER=firefox
test-ui:
	python -m pytest tests/ui --browser $(BROWSER)

smoke:
	python -m pytest tests/ui -m smoke --browser $(BROWSER)

# The full browser matrix.
regression:
	python -m pytest tests/ui --browser chrome
	python -m pytest tests/ui --browser firefox
