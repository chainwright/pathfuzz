# Pathfuzz top-level Makefile.
#
# Host targets need only Python 3 + pycparser and run today.
# Target (QNX) targets need the SDP toolchain; they fail early with a clear
# message when ~/qnx800/qnxsdp-env.sh is absent, so a fresh checkout still
# runs `make test`.

PYTHON ?= python3
QNX_ENV ?= $(HOME)/qnx800/qnxsdp-env.sh

.PHONY: test lint drivers image spike clean check-sdk

## test: run the host-side unit tests (no SDK required)
test:
	cd $(CURDIR) && PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

## lint: byte-compile the package to catch syntax errors (no SDK required)
lint:
	$(PYTHON) -m compileall -q src

check-sdk:
	@test -f "$(QNX_ENV)" || { \
	  echo "QNX SDP not found at $(QNX_ENV)."; \
	  echo "Install QNX SDP 8.0 first (see docs/build_plan.md,"; \
	  echo "../FIELD_BEAT_2026-11-11/SETUP_2026-11-11.md). Host 'make test' still works."; \
	  exit 1; }

## drivers: build the target-side drivers with qcc (needs the SDK)
drivers: check-sdk
	. "$(QNX_ENV)" && $(MAKE) -C drivers

## image: assemble a QEMU image with the drivers (needs the SDK)
image: check-sdk
	. "$(QNX_ENV)" && ./build/make_image.sh

## spike: run the 16.11 go/no-go script (needs SDK + QEMU target)
spike: check-sdk
	. "$(QNX_ENV)" && ./build/spike.sh

clean:
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete
