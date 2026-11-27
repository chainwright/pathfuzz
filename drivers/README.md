# Drivers (target side)

Resource managers built for QNX 8.0 with `qcc`, used as robustness-test targets.

- `sensor_rm/` — our planted-bug driver and its clean twin. Ground truth for the
  main-claim case set (`../docs/case_set_plan.md`, table A). Defects are compiled
  in only when a `PLANT_n` macro is defined; the clean twin builds with none
  defined and must yield zero findings.
- `logbuf_rm/` — the second planted-bug driver and its clean twin (case #8 of
  the same table): a record store whose `PLANT_2` build checks the
  offset+length window with a 32-bit sum that can wrap.
- `common/rt_client.c` — a healthy 1 kHz client used by the cost meter to
  measure missed deadlines / blocked time while a campaign runs.
- `common/pf_watchdog.c` — the harness supervisor for those measurements: it
  restarts a driver that exited, and kills and restarts one that stops serving
  (heartbeat with the valid probe). A test fixture, not a health monitor.

Third-party targets (QPP, epoll-mgr, eventfd-mgr, codelab/course resmgrs) are
**not** copied here. They are referenced by upstream URL + commit + licence and
built from their own repositories with their own build files, per the contest
rule on referencing upstream projects by URL. See `../docs/case_set_plan.md`.

- `common/pf_send.c` — delivers exactly one devctl message (hex bytes) with a
  kernel timeout; the transport end of a campaign.

Status (26.11): planted cases #1 (length field trusted, `sensor_rm`) and #8
(offset+length wraps, `logbuf_rm`) and their clean twins are implemented and
verified on QEMU; the other eight are not built. `sensor_rm/seeds.json`
holds one valid message per format, which the generator mutates one field at a
time.
