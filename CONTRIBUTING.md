# Contributing

## Setup

```bash
git clone https://github.com/andrekost/agent-circuit.git
cd agent-circuit
pip install -e ".[dev]"
```

## Run Tests

```bash
python -m pytest tests/ -v
```

## Make Changes

1. Fork the repo
2. Create a branch: `git checkout -b my-fix`
3. Make your changes
4. Run tests: `python -m pytest tests/ -v`
5. Commit: `git commit -m "Fix: description"`
6. Push: `git push origin my-fix`
7. Open a PR

## Rules

- Zero required dependencies. Optional framework deps go in `[project.optional-dependencies]`.
- Every new feature needs a test.
- Keep the demo working: `python -m agent_circuit demo`
