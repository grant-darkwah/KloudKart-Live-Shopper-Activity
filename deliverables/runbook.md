# Runbook: live shopper scoreboard

For the person on call. You do not need to know the code. Run every command from the project folder.

**Three things to remember**

1. Files wait safely in `landing/` while the job is down. Nothing is lost. Never delete files from it.
2. Starting the job again is always safe. It cannot count anything twice.
3. Never run `docker compose down -v`. The `-v` deletes the database.

## What is running

| Service | What it does | If it stops |
|---|---|---|
| `db` | Stores events and the scoreboard | Nobody can query; the job fails until it is back |
| `stream` | Reads new files every 10 seconds | Numbers go stale; files wait |
| `monitor` | Checks freshness every 10 seconds and sends email | No alerts |
| `mailpit` | The inbox: http://localhost:8025 | Alerts are retried until it is back |

`spark` is also there, idle, for tests.

## Check the system

```
docker compose exec monitor python3 jobs/monitor.py --status
```

| You see | Meaning |
|---|---|
| `HEALTHY`, `files waiting` 0 to about 5 | All is well |
| `HEALTHY`, `last file arrived` many minutes ago | We are fine, but the storefront is sending nothing |
| `BEHIND`, and `files waiting` falls when you run it again | Recovering. Wait two minutes |
| `BEHIND`, and `files waiting` grows | Stuck. Go to "The freshness alert fired" |
| `BEHIND - the database cannot be read` | Go to step 2 of "The freshness alert fired" |
| `difference` not 0, or scoreboard lines that disagree | Go to "The numbers do not add up" |

The job writes one line per batch. During a live feed a new line appears about every 10 seconds:

```
docker compose logs --tail 20 stream
```

## Start and stop

```
docker compose up -d          # start everything; safe to repeat
docker compose stop stream    # stop only the job
docker compose start stream   # start it again; first rows appear after about 40 seconds
```

After a restart, run the status command until it says `HEALTHY`.

## The freshness alert fired

**Who acts:** the analyst on call. **If a promotion is running, tell Nana first:** what the scoreboard
shows is right, but the latest activity is missing.

1. Run `docker compose ps`.
   - `stream` missing or `Exited`: run `docker compose up -d stream`.
   - `stream` is `Paused`: run `docker compose unpause stream`.
   - `stream` is `Restarting`: something stops it each time. Go to step 3.
2. `db` missing or not `healthy`: run `docker compose up -d db` and wait until it is `healthy`. The job
   restarts itself.
3. Run `docker compose logs --tail 50 stream` and look at the last lines.

   | Last lines | Do this |
   |---|---|
   | `Another copy of the job is already writing` | A second copy is running. Stop the one you did not mean to start |
   | `failed to resolve host`, `connection refused` or `terminating connection` | The database stopped. Step 2 |
   | `No space left on device` | Free disk space, not in `landing/`. Then `docker compose restart stream` |
   | Batch lines are still appearing, each with many files | It is catching up. Wait |
   | Nothing new for two minutes while files wait | `docker compose restart stream` |
   | Any other error | Save it with `docker compose logs stream > stream.log` and call the developer |
4. Run the status command. The all-clear email comes after one healthy minute.

Not fixed in 15 minutes: call the developer. The files are safe meanwhile.

**"QUIET: no shopper activity is arriving"** is a different email. Our system is fine. Open the shop: if
shoppers are active, call the web team, because their feed has stopped.

**"Carts are filling, but few are buying"** goes to Nana, not to you. It is about the shop, not about this
system. If asked, confirm with the status command that the numbers are fresh.

## Drill 1: the job died while writing

What happens by itself: the database undoes the unfinished batch, Docker restarts the job, and the job
repeats that batch. This took about 40 seconds when tested.

1. Write down the time. Run `docker compose ps stream`.
2. `Up` for a few seconds means it restarted itself. If it is not running, which is normal after
   `docker kill`, run `docker compose up -d stream`.
3. Wait for a new `batch=` line in `docker compose logs --tail 20 stream`.
4. Run the status command until it says `HEALTHY`.
5. Prove that nothing was lost or counted twice. When the feed is quiet, or after stopping it, run:
   ```
   python3 tests/compare_with_expected.py landing kloudkart
   ```
   It recounts every file in `landing/` without using our pipeline. The last line must say `PASSED`. While
   files are still arriving it can report a difference; wait 20 seconds after the last file and repeat.
6. Save the evidence: `docker compose logs -t --since 30m stream monitor > incident.log`.

**What was in flight:** the batch after the last `batch=` line. Its rows were in an unfinished
transaction, so nobody ever saw them, and they were read again from `landing/`.

## Drill 2: the scoreboard must change

Use this when a change alters how the scoreboard is grouped or counted. We rebuild it from the stored
events and start on a new checkpoint. Files wait in `landing/` meanwhile.

1. Edit the parts marked `CHANGE HERE` in `jobs/sql/rebuild_scoreboard.sql`. Make the same change to the
   `scoreboard_minute` table and `check_scoreboard` view in `jobs/sql/schema.sql`, and to steps 4 and 5 of
   `jobs/sql/merge.sql`.
2. Stop the job: `docker compose stop stream`.
3. Save the log, because starting on a new checkpoint replaces the container and its log:
   `docker compose logs -t stream > before_change.log`. The last `batch=` line is where you stopped.
4. Rebuild:
   ```
   docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < jobs/sql/rebuild_scoreboard.sql
   ```
   The three rows it prints must have identical totals. If they differ, go to "Undo" below. From now until
   the job starts, the scoreboard check is not available. That is expected.
5. In `.env`, set `CHECKPOINT_NAME` to a new name, such as `stream_events_v2`. The old checkpoint stays
   where it is; do not delete it.
6. Start the job: `docker compose up -d stream`. Expect a STALE email followed by an all-clear, because the
   numbers stand still for about a minute. It reads the whole `landing/` folder again, recognises
   every file it already stored, and adds only those that arrived while it was stopped.
7. Run the status command. It must say `HEALTHY`, `difference 0`, and 0 scoreboard lines that disagree.
8. Keep `scoreboard_minute_old` until Nana has accepted the new scoreboard.

**Undo:** stop the job, restore the three SQL files, set `CHECKPOINT_NAME` back, repeat step 4, and start.

## When is it safe to delete a checkpoint?

The checkpoint is the job's bookmark. The database also remembers what was stored, so a lost bookmark
does not cause double counting.

| Situation | Safe? |
|---|---|
| The database is intact and every file since the last stored batch is still in `landing/` | Yes. Stop the job first. It reads everything again and changes nothing |
| Files not yet stored have been removed from `landing/` | **No.** Those rows exist nowhere else. Put the files back first |
| The database was restored from an old backup | **Required**, and only with all files since that backup in `landing/`. The old bookmark would skip them |
| The job is running | **Never.** Stop it first |

Prefer a new `CHECKPOINT_NAME` to deleting: it has the same effect and can be undone.

## The numbers do not add up

Stop the job, so that nothing changes while you look: `docker compose stop stream`.

- Scoreboard lines disagree, `difference` is 0: the events are right. Run step 4 of Drill 2 without
  editing anything, then start the job.
- `difference` is not 0: do not repair it by hand. Save
  `python3 tests/compare_with_expected.py landing kloudkart` to a file and call the developer. Tell Nana
  that the numbers are under review.
