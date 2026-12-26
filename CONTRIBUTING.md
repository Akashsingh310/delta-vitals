# Contributing

Set up a development install and run the checks before opening a pull request:

```bash
pip install -e ".[dev]"
ruff check .
mypy
pytest
```

When adding a rule, include the evidence it reports, a caveat, a test at the threshold and a row in
[docs/checks.md](docs/checks.md).

delta-vitals is read-only. Changes that modify a workspace won't be accepted.
