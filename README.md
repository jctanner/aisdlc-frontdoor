# AI SDLC Front Door

Rapid prototype for a hosted, state-aware workspace covering the RFE and STRAT lifecycle.

## Run the static prototype

The first milestone has no dependencies. From this directory, run:

```bash
python3 -m http.server 4173 --directory prototype
```

Then open <http://127.0.0.1:4173>.

The prototype uses mock data only. It does not connect to Jira, invoke agents, persist conversations, or provide real authentication. Those boundaries are tracked in [PLAN.md](PLAN.md).

## Run the full-stack prototype

From the repository root, install the frontend dependencies once:

```bash
npm --prefix src/frontend install
cp .env.example .env
```

Then start the complete development stack:

```bash
make dev
```

`make dev` uses Honcho and `Procfile.dev` to launch the FastAPI backend, Vite
frontend, Jira emulator, and Jira MCP server together. Keep that command
running while using the application.

The services bind to `0.0.0.0`. Open the frontend at
<http://127.0.0.1:5137>; the API documentation is available at
<http://127.0.0.1:8127/docs>.
The full-stack version uses mock fixtures plus disk-backed user drafts under
the gitignored `workspace/` directory. User-owned drafts and metadata live in
`workspace/local/<feature>/`, while CI-simulation artifacts and traces live in
`workspace/ci/<feature>/`; both survive a FastAPI restart. RFE assessment additionally requires the Vertex
environment from `.env` and Google Application Default Credentials.

## What to try

1. Start on the Features portfolio and inspect the linked RFE and STRAT state.
2. Click a feature row to open its unified workspace, or click `Create feature` to start a new RFE.
3. For a new feature, capture the human-owned business inputs, click `Save draft`, then `Assess RFE`; watch the live assessment log and correct any findings until it passes.
4. Click `Prepare RFE`, edit the generated Markdown artifact directly, and run `Review RFE`. Any edit invalidates the previous final review; Jira creation stays blocked until the current artifact passes.
5. Approve submission, set Target Version, verify the rubric gate, and clone the RFE into its initial STRAT.
6. In the cloned STRAT workspace, add Staff Engineer / SME Input and regenerate the strategy.
7. Use `Review STRAT` to search/select a `RHAISTRAT-*` ticket and inspect the needs-attention and CI re-evaluation path.

## Project ledger

Work state lives in `docs/tasks/` by directory placement. Architectural choices live in `docs/decisions/`, milestones in `docs/milestones/`, and durable notes in `docs/notes/`.
