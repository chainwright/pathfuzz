# The authoritative recipe is ../Makefile (outputs to ../../build/out/<variant>/):
#   sensor_rm, sensor_rm_noasan      clean twin (with / without ASan)
#   sensor_rm_p1, sensor_rm_p1_noasan  planted case #1 (with / without ASan)
# On a macOS host: ../../build/build_in_container.sh make -C drivers
.PHONY: all clean
all clean:
	$(MAKE) -C .. $@
