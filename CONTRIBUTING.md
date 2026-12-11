# Contributing

## Workflow
1. Create a branch from `main`: `feature/<short-name>`, `fix/<short-name>` or `docs/<short-name>`.
2. Commit small, focused changes with clear messages (below). Push at least once per working session.
3. Open a pull request; another team member reviews it; CI must be green before merging.
4. Each person commits under their own Git identity (`git config user.name` / `user.email` matching their GitHub account),
   so the history shows who did what.

## Commit messages
`<type>: <what changed>`, imperative, under 72 characters. Types: `feat`, `fix`, `docs`, `test`, `refactor`, `style`, `ci`, `chore`.
Examples: `feat: add unit conversion to CSV import`, `docs: add API examples for exports`, `fix: keep top bar height on short pages`.

## Before you push
```bash
pytest backend/tests                       # needs trained artifacts (real data, or python -m backend.ml.demo_data && python -m backend.ml.train)
cd frontend && npm run build               # the build must pass
```
Run the frontend integration test against a fresh API when you change screens (see README).

## Code layout
- `backend/ml/` training pipeline (no web code)
- `backend/app/` API: one router per area, services (`imports.py`, `exports.py`, `rag.py`) hold the logic
- `frontend/src/pages/` screens, `frontend/src/ui.jsx` shared components, `styles.css` design tokens and layouts
- `docs/` architecture, user guide, API, results, market, deployment, demo script

## Style
- Python: PEP 8, type hints on public functions, user-facing error messages in plain language (they are shown in the UI).
- React: function components, shared components from `ui.jsx`, design tokens from `styles.css`; tables use `className="cards"`
  and `data-label` on cells so they work on phones.
- Never present an alert as a confirmed fault; keep the "statistical deviation" wording.

## Suggested ownership (edit to match your team)
| Area | Owner |
|---|---|
| ML pipeline and results | _name_ |
| Backend API, imports and exports | _name_ |
| Frontend and responsive layouts | _name_ |
| Deployment, CI, documentation | _name_ |
| Market research, demo and presentation | _name_ |
