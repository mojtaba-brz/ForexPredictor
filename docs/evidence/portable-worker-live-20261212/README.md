# Packaged automatic worker preparation on a live terminal

On 2026-12-12 the relocated `b0b0d88` candidate used its own Python 3.12.16
runtime and packaged `DataPage.prepare_worker()` with an already connected
terminal selected and the chart field blank. The page automatically resolved
the active `EURUSD_o,M5` chart, compiled and attached its packaged research
worker, and reported success. The test invoked the page method directly; it did
not exercise the Connect button or a human click on Prepare. The separate
`portable-native-mt5-20261212` evidence verifies packaged terminal discovery.

The helper verified the existing lab worker and its chart before replacing it,
and preserved the observed permission states. Its readiness request returned
two closed H1 bars from bridge 0.16 with the MA(1) buffer matching close. The
previous project worker was then reattached from the original installed binary;
its own two-bar readiness request also passed. After restoration the worker was
running, with no pending request or enqueue lock. The jobs remain in the
terminal's research mailbox; their IDs and artifact hashes are in `result.json`.
No orders or account-setting changes were made.

`gui-probe.py` is the driver used for the package-side page method. The terminal
and package paths and scratch database were supplied as environment variables.
The attachment and restoration helpers' reports were checked and summarized
without account identifiers; raw GUI handles and local paths are not retained
here. This is one chart, terminal and package on the development machine: it is
not a clean-machine test, a general MT5 compatibility claim or evidence of
historical UTC alignment.
