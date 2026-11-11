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

## drivers: build the target-side drivers with qcc (in the qnx-build container)
drivers: check-sdk
	./build/build_in_container.sh make -C drivers

## image: assemble the QEMU image with mkqnximage (runs in the qnx-build container)
image: check-sdk
	./build/make_image.sh

## spike: the 16.11 go/no-go loop, boot to verdict (needs SDK container + qemu)
spike: check-sdk
	./build/spike.sh

clean:
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete
