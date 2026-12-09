.PHONY: build analyse extracts app test nightly
build:    ; python -m fleet.pipeline
analyse:  ; python -m fleet.analytics
extracts: ; python -m tableau.build_extracts
app:      ; flask --app webapp.app run --port 5050
test:     ; python -m pytest -q
nightly:  ; ./bin/nightly_refresh.sh
