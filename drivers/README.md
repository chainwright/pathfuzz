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

- `common/pf_send.c` — delivers exactly one devctl message (hex bytes) with a
  kernel timeout; the transport end of a campaign.

Status (11.11): planted case #1 (length field trusted) and the clean twin are
implemented and verified on QEMU; cases 2–10 are next. `sensor_rm/seeds.json`
holds one valid message per format, which the generator mutates one field at a
time.
