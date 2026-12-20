# Every test, run again on the code as submitted

Run on 20 December 2026 on one laptop, with the live pipeline running beside them (Spark job
limited to 2 CPUs and 4 GB). Each file starts with the exact command and date. Every one ends in `PASSED`.

These runs were made after the tests were changed to stop on any SQL error, to fail when a repeat changes a
count instead of only printing it, and to refuse to start while another test is using the spark container.

| File | Command | Shows |
|---|---|---|
| `duplicate_safety.txt` | `python3 tests/prove_duplicate_safety.py` | Two kills, a repeated batch, re-sent files and a lost checkpoint change no count |
| `queue_safety.txt` | `.venv/bin/python tests/prove_queue_safety.py` | The same on a queue |
| `odd_rows.txt` | `python3 tests/check_odd_rows.py` | Rows and files the feed has not sent yet |
| `alert_rules.txt` | `python3 tests/check_alert_rules.py` | When alerts fire, repeat and clear, with the monitor's own limits |
| `cart_warning.txt` | `tests/check_cart_watch.py`, started as its first lines show | The cart warning fires when sales stop, and stays silent otherwise |
| `freshness_alert.txt` | `bash tests/demonstrate_alert.sh` | One alert and one all-clear on a live feed |
| `drill_1_rehearsal.txt` | `bash tests/rehearse_drill_1.sh` | Killed mid-batch, recovered from the runbook |
| `drill_2_rehearsal.txt` | `bash tests/rehearse_drill_2.sh` | Scoreboard changed by city on a new checkpoint, then changed back |
| `load_test_runner.txt` | `STEP_MINUTES=0.5 python3 loadtest/run_load_test.py spark 175`, then `poller 175` | The load-test runner still works. Too short to measure; the measurements are in `loadtest/results/` |
| `live_database_recount.txt` | `python3 tests/compare_with_expected.py landing kloudkart` | The live database still matches the files after all of the above |

**Read the times with care.** The counts were right every time, but today's machine was slow, and the speeds here
are not the measured ones. Those come from runs made alone, on 19 December, in `deliverables/latency_report.md`.

- The duplicate proof ran at the same time as the alert demonstration and Drill 1. Only counts matter in those runs.
- A first Drill 2 run, also made beside the duplicate proof, stopped with "gave up waiting for a new batch": on a new
  checkpoint the job reads the whole landing folder again, and under that load it took over 3 minutes. The script put
  the old scoreboard back by itself, and the status stayed healthy with difference 0. The run saved here was made alone.
- After the kill in Drill 1, the job took 113 seconds from its restart to its first batch, against 35 seconds on
  19 December.
- In step 1 of the queue proof, files took a median of 86.0 seconds and at worst 133.9, against 9.8 and 46.8 on
  19 December. That step includes a kill and a restart of the job.
