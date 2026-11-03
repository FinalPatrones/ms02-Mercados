# Calidad de ms02 en local. Lo mismo corre en GitHub Actions en los PR hacia
# main (.github/workflows/calidad.yml).
#   make calidad       compileall + Ruff + Pylint + pruebas con cobertura >= 80 %
#   make lint          solo compilación y linters (Ruff + Pylint)
#   make pruebas       pruebas con cobertura
#   make integracion   colección Postman contra un ms02 ya levantado (MS02_URL)

PY ?= python
MS02_URL ?= http://localhost:8000

.PHONY: calidad lint compile ruff pylint pruebas integracion

calidad: lint pruebas

lint: compile ruff pylint

compile:
	$(PY) -m compileall -q config mercados

ruff:
	$(PY) -m ruff check .

pylint:
	$(PY) -m pylint config mercados --ignore=tests,migrations

pruebas:
	$(PY) -m coverage run manage.py test
	$(PY) -m coverage report

integracion:
	npx -y newman run postman/ms02-mercados.postman_collection.json -e postman/local.postman_environment.json \
		--env-var baseUrl=$(MS02_URL)
