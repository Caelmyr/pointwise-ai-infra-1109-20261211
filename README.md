# Breakerwatch

## Quick start

Run locally with Python 3.11 and the standard library.

```sh
export PYTHONPATH=src
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 -m breakerwatch --db :memory: demo
python3 -m breakerwatch --db :memory: bench --rows 128 --runs 12
python3 -m breakerwatch --db :memory: fuzz --cases 80
```

The demo registers a two-seat rack, stores an independent review stream, classifies a live request and gives the reader its committed receipt. It accepts repeat runs against the same demonstration database.

## Running the reader

```sh
python3 -m breakerwatch --db state/tutorial.sqlite demo
python3 -m breakerwatch --db state/tutorial.sqlite serve --port 22650
```

From a separate terminal, read the committed result, risk view and rack status.

```sh
curl -fsS http://127.0.0.1:22650/healthz
curl -fsS http://127.0.0.1:22650/result/wing/warmup
curl -fsS http://127.0.0.1:22650/risk/wing/evening
curl -fsS http://127.0.0.1:22650/rack/wing
```

The [operator example](examples/README.md) uses the same commands with files. The [interface specification](docs/SPEC.md) and [design notes](docs/DESIGN.md) describe the journal and rack contract.

## Supervised-stop acceptance replay

The repaired review/接管/领取 chain has a one-command, clean-ledger acceptance entry. It runs the regression suite, replays the preserved README drills, builds a fresh `state/replay.sqlite` ledger, drives the full narrative through the same CLI services, re-reads the witness from new CLI processes, and checks the reader over HTTP:

```sh
scripts/reproduce.sh            # uses port 22651 for the replay reader
scripts/reproduce.sh 23000     # optional alternate reader port
```

The underlying scenario is also available directly and is covered by `tests/test_replay.py`:

```sh
export PYTHONPATH=src
python3 -m breakerwatch --db state/replay.sqlite replay
```

The replay freezes two four-sample trials at threshold power 2 (risk boundary `4/1`, exact units `2/1` / `4/1` / `1/1`):

- `失败、失败、通过、通过` (`ffpp`): the account is `1/1 → 2/1 → 4/1` and first crosses at position 2, whose witness is bound to the position-1..2 ballots. The packet is received as positions 3–4 first and 1–2 second; after the later passes the terminal reading is `1/1`, but the first-crossing fact and witness identity never change. `verify-witness` stays valid after reopening and `hold watch ffpp stop-ffpp` actually issues the risk order.
- `失败、通过、失败、通过` (`fpfp`): the path is `2/1 → 1/1 → 2/1 → 1/1`; the terminal reading is also `1/1` and the support counts are also two failures/two passes, but the boundary is never reached, so `hold watch fpfp stop-fpfp` is rejected.

For the crossing shift the formal `adopt watch stop-ffpp` uses the workbench's owned default `Desk.RISK_DEFAULT_POLICY = 'fallback'`: the two-seat rack is taken over by two reference seats (`stable-a`), so live business keeps serving the trusted revision and the candidate leaves live service. The replay then proves the collection contract:

- `early-live` was collected from the candidate before the stop and remains readable as the same delivered receipt after adoption (CLI `job`, HTTP `/result`, and a reopened connection agree);
- `late-live` was computed on the candidate before the stop but left uncollected; its first `collect` after adoption settles the job as `withdrawn` with `reason: seat-arrangement-interrupted` (generation 1 replaced `compute-2` candidate `trial-b` with reference `stable-a`), and every repeat read returns the same reason without a second event;
- `after-failover-live` is a new live request served by the two reference seats and is collectible; a `probe` request on the reference-only rack is rejected at `start` ("paired inspection requires one reference and one candidate seat") and leaves no job record — that business waits for a later inspection placement;
- the independent operator practice order `approved-drill` on a line with no review profile drives the identical gate via `order`/`adopt`/`collect` (the statistics branch is not involved), and `--policy inspection` reproduces the one-reference/one-candidate rack for drills. Practice placements always contain exactly two seats and never override the risk default.

Two probe generation-replacement archives (`harbor`, `jetty`) finish on the same physical inspection layout (`compute-1=reference/stable-a`, `compute-2=candidate/trial-b`):

- `harbor`: the staged same-field pair is computed on inspection generation 1, then two practice `--policy inspection` replacements advance generations 2 and 3 while both comparison seats keep the same roles and revisions. The waiting pair is collected on its original execution receipt (`delivery.execution` equals the staged execution); repeats are idempotent and there is exactly one delivery event;
- `jetty`: the waiting pair is staged on generation 1; practice order `jetty-free` installs the reference pair at generation 2 and a reference live request is really delivered during the interruption; `jetty-restore` brings back inspection at generation 3. The old pair is settled `withdrawn` (`seat-arrangement-interrupted`, interrupted generation 2, order `jetty-free`) even though the final seats match; a fresh `jetty-pair-redo` execution on generation 3 is delivered with a new execution/delivery digest, and repeats cannot replace it.

The HTTP checker `scripts/http_readback_check.py` asserts the same facts against `/risk`, `/rack`, `/result` and `/receipt`; the script also smoke-tests the documented README reader on `state/tutorial.sqlite` and port 22650.

## Optional Docker deployment

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:22650/healthz
docker compose down
```

Compose maps the reader to localhost. The instance stores its journal in a volume. Use `docker compose exec -T app python -m breakerwatch --db /state/shift.sqlite demo` to populate it.
