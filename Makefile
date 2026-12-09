OUT ?= ./index.html

.DEFAULT_GOAL := all
.PHONY: all main debug record docs docs-fetch clean help

## all: fetch + build eeeeverything (default)
all: docs-fetch docs main

## main: build ./index.html from content.md and content.fr.md
main: Makefile content.md content.fr.md build.py assets/theme.css assets/app.js assets/tailwind.config.js assets/replay.json
	./build.py --out $(OUT)

## docs: render the docs pages (/build, /configuration, /guides/...) next to index.html; needs docker
##       (it indexes index.html for search, so it builds that first)
docs: main
	./docs.py build

## docs-fetch: refresh docs/upstream/ from supergreen's main and cargo's latest stable tag
docs-fetch:
	./docs.py fetch

## record: re-record the hero terminal replay by running the build for real
record:
	./record.py

## debug: build, serve on http://localhost:4347, open a browser, rebuild on change
debug:
	./build.py --out $(OUT) --watch

## clean: remove generated files
clean:
	rm -f $(OUT)

## help: list targets
help:
	@grep -E '^## ' $(MAKEFILE_LIST) | sed 's/## /  make /'
