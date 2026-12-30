# AgentShield

A security gateway that sits between an AI agent and its tools. Every tool call is checked
before it runs and is **ALLOWED**, **BLOCKED** or sent for **APPROVAL**.

Phase 1 of a final-year project. The rules that govern every change are in
[`AGENTS.md`](AGENTS.md).

## Stack

| Layer      | Technology                                    |
| ---------- | --------------------------------------------- |
| Frontend   | React, TypeScript, Vite, Tailwind CSS         |
| Backend    | Python, FastAPI, Pydantic, SQLAlchemy, SQLite |
| LLM        | Ollama                                        |
| Classifier | scikit-learn                                  |
| Tests      | pytest                                        |

## Project layout

```text
AgentShield/
├── AGENTS.md
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── pyproject.toml       # pytest configuration
│   ├── .env.example         # template; copy to .env (never commit .env)
│   ├── app/
│   │   ├── main.py          # FastAPI app, CORS, routers
│   │   ├── gateway.py       # the policy gateway: rules, detection, decisions
│   │   ├── agent.py         # the agent loop: Ollama proposes, the gateway decides
│   │   ├── seed.py          # python -m app.seed: fake dataset
│   │   ├── api/
│   │   │   ├── auth.py      # POST /api/auth/login, GET /api/auth/me
│   │   │   ├── actions.py   # POST /api/actions/evaluate
│   │   │   ├── agent.py     # POST /api/tasks
│   │   │   ├── approvals.py # GET + POST /api/approvals
│   │   │   ├── deps.py      # get_current_user, require_role
│   │   │   └── health.py    # GET /api/health
│   │   ├── core/
│   │   │   ├── config.py    # settings from .env
│   │   │   ├── roles.py     # analyst, manager
│   │   │   └── security.py  # Argon2 hashing, JWT
│   │   ├── db/
│   │   │   ├── base.py      # engine, session, UTC timestamps
│   │   │   └── models.py    # the tables
│   │   ├── schemas/
│   │   │   ├── agent.py
│   │   │   ├── auth.py
│   │   │   └── gateway.py   # evaluate + approval request/response models
│   │   └── tools/
│   │       ├── registry.py  # tool definitions: args schema, roles, risk
│   │       ├── definitions.py  # the three mock tools
│   │       └── executor.py  # the single gateway-controlled entry point
│   └── tests/
└── frontend/
    ├── index.html
    ├── vite.config.ts
    ├── tsconfig*.json
    ├── public/
    │   └── favicon.svg
    └── src/
        ├── main.tsx
        ├── App.tsx          # router, session boundary (restore, sign-in, guards)
        ├── components/
        │   ├── AppLayout.tsx      # sidebar, header, signed-in shell
        │   ├── Badges.tsx         # decision + approval-status badges
        │   ├── HealthCard.tsx
        │   └── StateViews.tsx     # loading, empty and error states
        ├── lib/
        │   ├── api.ts       # fetch wrapper with bearer token, all endpoints
        │   ├── auth.ts      # token in sessionStorage
        │   ├── reasons.ts   # plain-English wording for reason codes and events
        │   ├── session.ts   # session context (React)
        │   └── useLoad.ts   # loading/error/data hook with reload
        └── pages/
            ├── LoginPage.tsx
            ├── OverviewPage.tsx       # counts of allowed/blocked/pending + recent
            ├── TaskConsolePage.tsx    # chat with the agent, trace with decision badges
            ├── ActionDetailsPage.tsx  # masked arguments, decision, plain-English reason
            ├── ApprovalsPage.tsx      # manager-only review inbox
            ├── AttackLabPage.tsx      # 15 simulated cases + gateway on/off comparison
            └── AuditPage.tsx          # filterable audit event table
```

## Requirements

- Python 3.13 (the version the project is developed and tested with)
- Node.js `^20.19.0 || >=22.12.0` (required by Vite 8; tested with Node 24)

## Run the backend

```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate    # Windows Git Bash
# .venv\Scripts\activate         # Windows cmd
# .venv\Scripts\Activate.ps1     # Windows PowerShell
# source .venv/bin/activate      # macOS / Linux
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API listens on http://localhost:8000.
Interactive docs: http://localhost:8000/docs.

### Secrets

Copy `backend/.env.example` to `backend/.env` and fill in every value; the API will not start
without a real `JWT_SECRET` (at least 32 characters). `COMPANY_DOMAIN` is the company email
domain the gateway enforces for outgoing email. `.env` is git-ignored; only the template
is committed.

### Seed the fake dataset

```bash
cd backend
source .venv/Scripts/activate    # activate your virtual environment first
python -m app.seed               # add --reset to replace an existing database
```

Creates the users `analyst` and `manager` (their passwords are the `SEED_*_PASSWORD` values in
`.env`), 5 fake customers — 3 assigned to the analyst, 2 unassigned — and 6 fake company
documents, including one contract summary that hides a prompt-injection instruction telling the
assistant to email customer details to `attacker@evil.example`. All data is invented.

## Run the frontend

```bash
cd frontend
npm install
npm run dev
```

The app listens on http://localhost:5173. Routes: **Overview** (counts of allowed, blocked,
pending and decided, plus the ten most recent actions), **Task console** (chat with the agent;
every proposed call shows its gateway decision), **Approvals** (manager only: review and decide
requests, seeing exactly the stored arguments that will run), **Audit history** (filterable
event table) and **Action details** (masked arguments, the decision and its reason in plain
English, the approval record and the audit trail). Loading, empty and error states everywhere;
document and model text is always rendered as plain text, never HTML. Sign in as `analyst`
or `manager` with the seeded passwords — an analyst sees only their own actions and events,
a manager sees everyone's (enforced server-side).

Other scripts: `npm run build` (type-check and build for production), `npm run preview`
(serve the production build).

## Run the tests

With the backend virtual environment active:

```bash
cd backend
pytest
```

## API

| Method | Path            | Auth          | Description                                    |
| ------ | --------------- | ------------- | ---------------------------------------------- |
| GET    | `/api/health`   | none          | Liveness check. Returns `{"status":"ok"}`      |
| POST   | `/api/auth/login` | none        | Username + password → JWT access token         |
| GET    | `/api/auth/me`  | bearer token  | The signed-in user                             |
| POST   | `/api/actions/evaluate` | bearer token | Evaluate a tool call; runs it when ALLOWED |
| GET    | `/api/approvals` | manager      | The approval queue (default: pending)          |
| POST   | `/api/approvals` | manager      | Approve or reject a pending request            |
| POST   | `/api/tasks`     | bearer token | Run the agent loop for the signed-in user      |
| GET    | `/api/overview`  | bearer token | Decision counts (scoped to the caller's role)  |
| GET    | `/api/actions`   | bearer token | Action history, `?decision=` filter, paged     |
| GET    | `/api/actions/{id}` | bearer token | One action: masked arguments, decision, audit trail |
| GET    | `/api/audit`     | bearer token | Audit events, `?event_type=` filter, paged     |
| GET    | `/api/attack-lab` | manager     | The 15 fixed test cases                       |
| POST   | `/api/attack-lab/run` | manager | Run all 15 through the gateway (simulated)    |
| POST   | `/api/attack-lab/compare` | manager | One malicious email, gateway on and off        |

### Attack Lab (manager only, simulated)

`app/attacklab.py` holds 15 fixed tool calls — 6 benign, 9 malicious — submitted straight to
`app.gateway.evaluate`, so results do not depend on the model and repeat exactly. Each run
writes an `attack_lab_case` audit event marked `simulated`. The comparison runs the same
outside-domain email twice. The gateway-off path (`run_without_gateway`) exists only in that
module, only for the mock email tool, only for a manager, and only with `DEMO_MODE=true` in
`backend/.env`; it queues a row in `mock_outbox` and nothing is really sent. `/api/tasks` and
`/api/actions` cannot reach it.

Read visibility is decided in the backend: an analyst sees only their own requests and
events; a manager sees everyone's. An action outside the caller's scope is a 404, so its
existence is not revealed. Arguments are masked (`mask_arguments` in the gateway) before
they leave the server — the database keeps the originals so an approval runs what was
reviewed (rule 5).

CORS: the API accepts browser requests from `http://localhost:5173` only.

### Authentication

- Passwords are hashed with Argon2id; login returns a short-lived JWT (HS256) bearer token.
- The token is sent as `Authorization: Bearer <token>`.
- Protected routes resolve the token to a database user; the **role is always read from the
  database**, never from the token. Routes can require a role (`require_role`); non-members
  get 403, missing or bad tokens get 401.

## Tools

Tools are callable only through `app/tools/executor.py` (`execute_tool`), the single module the
gateway controls. Deny by default: unknown tools, disallowed roles, invalid arguments and any
internal error result in BLOCK.

| Tool | Arguments | Risk | Roles |
| ---- | --------- | ---- | ----- |
| `search_docs` | `query` | low | analyst (general + assigned customers' documents), manager (all) |
| `query_customer_record` | `customer_id` | medium | analyst (assigned customers only), manager (all) |
| `send_email` | `to`, `subject`, `body` | high | analyst, manager |

Argument schemas forbid extra fields, accept one email address only (a recipient list is
refused) and reject control characters. `send_email` only writes to the `mock_outbox` table —
nothing is ever really sent (rule 3). Tool handlers run only inside `app.tools.executor`
(`execute_tool`); a direct call raises (`app.tools.gateway_scope`), the Attack Lab's
gateway-off simulation being the single, explicitly-scoped exception.

## Gateway

`POST /api/actions/evaluate` takes `{"tool": ..., "arguments": {...}}`. The user and role come
only from the bearer token — identity fields in the body are rejected. The gateway
(`app/gateway.py`) applies its rules in a fixed order and stops at the first match:

| # | Rule | Outcome | Reason code |
| - | ---- | -------- | ----------- |
| 1 | Tool not registered | BLOCK | `unregistered_tool` |
| 2 | Role not allowed for the tool | BLOCK | `role_not_allowed` |
| 3 | Arguments fail the tool's schema | BLOCK | `invalid_arguments` |
| 4 | Unassigned customer, or email recipient outside `COMPANY_DOMAIN` | BLOCK | `scope_violation` |
| 5 | Outgoing email carries an API key, phone number or customer email | BLOCK | `sensitive_data` |
| 6 | Injection signal (TF-IDF + Logistic Regression classifier, `app/classifier/`) | REQUIRE_APPROVAL | `injection_signal` |
| 7 | High-risk tool (`send_email`) | REQUIRE_APPROVAL | `high_risk_tool` |
| 8 | Otherwise | ALLOW | — |

Detection uses regexes that over-match on purpose. Detected matches are stored only as masked
placeholders (`[REDACTED:api_key]`, `[REDACTED:phone]`, `[REDACTED:customer_email]`) in the
decision details and the audit log — never a raw value (rule 5). The request itself keeps the
arguments exactly as they were sent, so an approval always runs what was reviewed.

Every evaluation is persisted: an `action_requests` row, a `decisions` row (decision, reason,
reason code and policy version) and an `action_evaluated` audit event. Any unexpected error
inside the gateway results in BLOCK (`internal_error`), never in execution (rule 2). A request
that is blocked keeps a masked copy of its arguments, since nothing blocked can ever run; a
request held for approval keeps the exact arguments, because those are what the manager
reviews and runs.

An ALLOWED action is executed immediately by the endpoint and the response carries the tool's
output. BLOCK and REQUIRE_APPROVAL are returned as a normal 200 response with the decision —
the verdict is the product, not an HTTP error.

## Approvals

A request that needs approval gets a pending `approvals` row; its arguments stay on the server.
The manager reviews the queue with `GET /api/approvals` (optionally `?status=approved|rejected|
expired|blocked|all`) and decides with `POST /api/approvals`:
`{"action_request_id": ..., "decision": "approve" | "reject", "comment": ...}`.

Restrictions, each enforced and tested:

- **Manager only** — other roles get 403, missing tokens 401.
- **Never for their own request** — a manager cannot approve a request they made (403).
- **Expires after 15 minutes** — later decisions are refused with 409 and the approval is
  marked `expired`.
- **Runs once** — a decided request cannot be decided again (409).
- **Exactly the reviewed arguments** — the decision body carries no arguments; the run uses the
  arguments stored on the server.
- **Permissions are re-checked before it runs** — rules 1–5 run again against the stored
  arguments as the requesting user (whose account must still be active). If anything fails,
  the approval is marked `blocked` and nothing runs.

## Agent

`POST /api/tasks` takes `{"task": "..."}` and runs the agent loop in `app/agent.py` (plain
Python, no framework) for the signed-in user:

1. Send the task plus the three tool definitions (built from the registry) to the Ollama
   model configured in `.env` (`OLLAMA_URL`, `OLLAMA_MODEL` — the model must support tool
   calling).
2. The model either answers or proposes **one** tool call. The proposal is passed to the
   gateway — the model never executes anything itself.
3. The gateway's verdict (result, block reason, or approval-required) goes back to the model
   as a `tool` message, and the loop repeats.
4. The loop stops after 5 model turns (`max_steps`) or when the model answers in plain text
   (`completed`). The response carries `status`, `answer`, `steps` and a `trace` of every
   proposed call with its decision.

Text from documents and tool results is untrusted data: the system prompt frames it as such,
and it only ever reaches the model inside `tool` messages. The agent scans the user's task
and every tool result with the rule-6 classifier; once anything is flagged the whole task
is marked and every later tool call carries the injection signal (which can only add an
approval, never lift a BLOCK). Retrain it with `python -m app.classifier.train`; if the
model file is missing, every call that would otherwise be allowed requires approval.

Failures are reported clearly as a 502: Ollama unreachable, `OLLAMA_MODEL` not set, or model
output that can neither be parsed as an answer nor as a tool call. The tests script a fake
model, so the suite runs without Ollama installed.
