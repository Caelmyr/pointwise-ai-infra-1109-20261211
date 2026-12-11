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

## Optional Docker deployment

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:22650/healthz
docker compose down
```

Compose maps the reader to localhost. The instance stores its journal in a volume. Use `docker compose exec -T app python -m breakerwatch --db /state/shift.sqlite demo` to populate it.
