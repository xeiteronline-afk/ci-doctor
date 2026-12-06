# CI Doctor

GitHub Action that reads a failed CI log and explains what broke, why, and how to fix it.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```
