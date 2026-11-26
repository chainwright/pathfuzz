# Targets

One `target.json` per resource manager under test. `pathfuzz campaign --target
targets/<name>.json` runs the coverage-guided loop against it (see
`src/pathfuzz/targetspec.py` for the schema).

- `sensor_rm.json` — our planted-bug driver + clean twin (instrumented).

To test your own driver, copy `sensor_rm.json`, point `header`/`device_path`/
`seeds` at yours, set `build` to compile it instrumented
(`qcc -fsanitize-coverage=trace-pc` linked with `drivers/common/cov_rt.o`) and
name the binaries. For an unmodified / binary-only service set
`"instrument": false` and give a `launch` command; the loop then runs without
coverage feedback on read-only paths and reports counts only.
