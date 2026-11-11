/*
 * rt_client — a healthy 1 kHz client (SKELETON).
 *
 * While a campaign runs against a target resource manager, this client opens
 * the same device and issues one well-formed request every 1 ms, recording how
 * many deadlines it misses, its maximum blocked time, and (with a supervisor)
 * the target's restart time. Those are the real-time-cost numbers reported per
 * finding (../../docs/case_set_plan.md; PLAN 26-27.11).
 *
 * STATUS: skeleton. Wired at the spike once qcc and a QEMU target exist.
 */
#if 0
#include <time.h>
#include <fcntl.h>
/* TODO(spike): open(/dev/sensor); clock_nanosleep loop at 1 kHz; measure. */
#endif
int main(void) { return 0; }
