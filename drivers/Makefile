# Recurse into each target-side component. Needs the QNX SDK (see ../Makefile).
SUBDIRS = sensor_rm

.PHONY: all clean $(SUBDIRS)
all: $(SUBDIRS)
$(SUBDIRS):
	$(MAKE) -C $@
clean:
	@for d in $(SUBDIRS); do $(MAKE) -C $$d clean; done
