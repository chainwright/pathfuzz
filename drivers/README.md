# Drivers (target side)

Resource managers built for QNX 8.0 with `qcc`, used as robustness-test targets.

- `sensor_rm/` — our planted-bug driver and its clean twin. Ground truth for the
  main-claim case set (`../docs/case_set_plan.md`, table A). Defects are compiled
  in only when a `PLANT_n` macro is defined; the clean twin builds with none
  defined and must yield zero findings.
- `logbuf_rm/` — the second planted-bug driver and its clean twin (case #8 of
  the same table): a record store whose `PLANT_2` build checks the
  offset+length window with a 32-bit sum that can wrap.
- `ring_rm/` — the third planted-bug driver and its clean twin: a sample ring
  that answers a read once `min_count` samples are buffered. The `PLANT_3`
  build stores `min_count` unchecked; above the ring's capacity the wait never
  ends and the driver goes silent (our variant of case #5: it blocks instead
  of looping).
- `common/rt_client.c` — a healthy 1 kHz client used by the cost meter to
  measure missed deadlines / blocked time. Its loop runs in a child process so
  that a driver which never answers cannot hold the result back.
- `common/pf_watchdog.c` — the harness supervisor for those measurements: it
  restarts a driver that exited, and kills and restarts one that stops serving
  (heartbeat with the valid probe). A test fixture, not a health monitor.

Third-party targets (QPP, epoll-mgr, eventfd-mgr, codelab/course resmgrs) are
**not** copied here. They are referenced by upstream URL + commit + licence and
built from their own repositories with their own build files, per the contest
rule on referencing upstream projects by URL. See `../docs/case_set_plan.md`.

- `common/pf_send.c` — delivers exactly one devctl message (hex bytes) with a
  kernel timeout, through a child process, and reports a request that was
  received and not answered.
- `common/pf_agent.c` — executes the campaign's inputs on the target and kills
  the driver when one of its calls is held.

Status (27.11): planted cases #1 (length field trusted, `sensor_rm`), #8
(offset+length wraps, `logbuf_rm`) and a variant of #5 (a wait that cannot
end, `ring_rm`) and their clean twins are implemented and verified on QEMU;
the other seven are not built. `sensor_rm/seeds.json`
holds one valid message per format, which the generator mutates one field at a
time.
