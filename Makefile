# Local demo after dependency setup (see README). Uses synthetic records only.
.PHONY: demo check

demo:
	BUILDGUARD_MODE=demo python -m flask --app app init-db
	BUILDGUARD_MODE=demo python -m flask --app app seed-demo
	BUILDGUARD_MODE=demo python -m flask --app app run

check:
	python -m ruff check .
	python -m pytest tests/unit
	python -m pytest tests/integration
