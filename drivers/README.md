# Drivers (target side)

Resource managers built for QNX 8.0 with `qcc`, used as robustness-test targets.

- `sensor_rm/` — our planted-bug driver and its clean twin. Ground truth for the
  main-claim case set (`../docs/case_set_plan.md`, table A). Defects are compiled
  in only when a `PLANT_n` macro is defined; the clean twin builds with none
  defined and must yield zero findings.
- `common/rt_client.c` — a healthy 1 kHz client used by the cost meter to
  measure missed deadlines / blocked time while a campaign runs.

Third-party targets (QPP, epoll-mgr, eventfd-mgr, codelab/course resmgrs) are
**not** copied here. They are referenced by upstream URL + commit + licence and
built from their own repositories with their own build files, per the contest
rule on referencing upstream projects by URL. See `../docs/case_set_plan.md`.

Status: skeletons. The concrete driver source lands during the 16.11 spike
(`../docs/spike_go_no_go.md`), once `qcc` is available.
