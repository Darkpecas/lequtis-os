# Nightly self-care review

Route 1, Test 4 ("wakes") and Test 6 ("evolves"). Her kernel does the work;
the server's clock wakes her at 03:00 and the existing Hermes 11:00 morning
briefing carries the result. No new notification is added.

## What one night does

`python3 core/lequtis.py nightly` records today's goal
`Nightly self-care review YYYY-MM-DD` (idempotency key `nightly:YYYY-MM-DD`)
and runs one full loop on it: NOTICE, THINK, CHOOSE, ACT, OBSERVE, EVALUATE,
LEARN, REMEMBER, UPDATE AGENDA. The act is `nightly_review`
(`core/nightly_review.py`):

1. hash chain verifies
2. database `quick_check` is ok
3. no failed tasks
4. no task running for more than 6 hours
5. no open goal untouched for 7+ days
6. no loop crash in 7 days
7. last night's report exists (a gap restarts the three-night count)
8. the state disk has room

Then one decision: rank the suggestions, apply Alan's earlier answers, and
ask one yes / no / later question about the top one.

It never deletes, spends, merges or touches access. A second run on the same
date prints `already_done` and does nothing.

## What it leaves behind (the read-back for Test 4)

- `/var/lib/lequtis/nightly/YYYY-MM-DD.json`: the full report with `sha256`, the SHA-256
  of the report body. The `nightly.report` event holds the same hash.
- `/var/lib/lequtis/nightly/latest.txt`: at most six short lines for the briefing.
- a `loop_runs` row with status `completed` and every phase's evidence.

## Alan's answers (Test 6)

`python3 core/lequtis.py answer CODE yes|no|later [SOURCE] [MESSAGE_ID]`

`no` stops that suggestion for 30 days, `later` lowers it, `yes` keeps it at
the top until it is fixed. The next report cites the answer's memory ID.
The Telegram reply hook still has to call this command with the real
message ID; until then Test 6 can only be proven on a disposable database.

## Install (only after Alan's yes, with an hPanel snapshot first)

    cp runtime/nightly/lequtis-nightly.{service,timer} /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable --now lequtis-nightly.timer

Then add one line to the 11:00 briefing's `lequtis_health.sh` so the
briefing reads her findings:

    cat /var/lib/lequtis/nightly/latest.txt 2>/dev/null || echo "Nightly review: no report."

To undo: `systemctl disable --now lequtis-nightly.timer` and remove the
two unit files. Her database and reports are untouched by an undo.

## Virtual nights vs real nights

`tests/test_nightly_review.py` replays three nights, a missed night, a
restart and the four Test 6 checks on a disposable database in seconds.
Those are development tests. Route 1's Test 4 still needs three real,
scheduler-started nights on the live server.

## Which database

The timer sets `LEQUTIS_STATE=/var/lib/lequtis`, the same as Hermes's
`lequtis_intake`, so the review audits her canonical memory
(`/var/lib/lequtis/lequtis.db`). Reports land beside it in
`/var/lib/lequtis/nightly/`. Never run `lequtis.py nightly` by hand without
that variable: the default path is an unused copy.
