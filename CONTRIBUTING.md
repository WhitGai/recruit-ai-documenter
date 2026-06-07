# Contributing

Thanks for your interest. This project values correctness over cleverness — the
load-bearing logic is tested, and that's the bar for changes.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate
make install
make test
```

## Ground rules
- The deterministic core stays deterministic and tested. New behavior ships with tests.
- Keep the seams clean: the LLM extracts inputs; tested code computes results.
- Run `make test` before opening a PR; CI runs the suite on 3.10–3.12.
- Use synthetic/sample data only. Never commit secrets — `.env` is git-ignored.
