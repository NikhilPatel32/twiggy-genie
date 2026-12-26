# Twiggy Genie

**A constraint-aware conversational food ordering platform built for India AI Open — Round 2.**

Twiggy Genie lets users discover meals, compare recommendations, manage their cart and place simulated delivery orders through a web app or an authenticated remote Model Context Protocol (MCP) server. Users can describe what they want in natural language, including Hinglish, while backend rules enforce dietary, allergen, budget and checkout constraints.

## Demo and documentation

> [!IMPORTANT]
> **Wake up the backend before opening the web app.** The backend is hosted on Render’s free tier and goes to sleep after 15 minutes of inactivity. First, open the [live backend URL](https://twiggy-genie-api-m23k.onrender.com) and wait until it responds. Then open the frontend. The first request may take a minute or longer while the service starts up.

- Web app: [twiggy-genie-henna-two.vercel.app](https://twiggy-genie-henna-two.vercel.app)
- Backend: [twiggy-genie-api-m23k.onrender.com](https://twiggy-genie-api-m23k.onrender.com)
- OpenAPI interface: [API documentation](https://twiggy-genie-api-m23k.onrender.com/docs)
- Remote MCP endpoint: `https://twiggy-genie-api-m23k.onrender.com/mcp`
- [Architecture and implementation](ARCHITECTURE.md)
- [Evaluation report](EVALUATION.md) · [Full case-level results](evaluation-results.json)

The URLs above are the configured deployment destinations. The application uses a supplied competition catalogue and simulated fulfillment, not real restaurant orders or payments.

## Test logins and evaluator access

**Reviewer account — provisioning required before submission:** use the following intentionally public, disposable demo credentials only for this simulated application. These are proposed credentials, not an assertion that an account already exists on the deployed database. The maintainer must create the account once using Sign up and verify the login in an incognito window before submitting.

| Field | Demo value |
| --- | --- |
| Email | `twiggy-reviewer@example.com` |
| Demo password | `TwiggyDemo2026!` |
| City | Bengaluru |
| Address | MG Road, Bengaluru |
| Diet | Vegetarian (`veg`) |
| Allergen exclusions | Peanut |
| Default budget | ₹500 |

To try the app, wake the backend, open the frontend, sign in with the provisioned demo account or create a fresh test account through Sign up.

For programmatic tests, the evaluation-token endpoint creates a new synthetic user for each request when `EVAL_TOKEN_ENABLED=true`. No pre-existing email/password is required for this workflow. Example from a PowerShell terminal:

```powershell
$base = "http://127.0.0.1:8000"
$profile = @{ city = "Bengaluru"; diet = "veg"; allergens = @("peanut"); budget = 500 } | ConvertTo-Json
$auth = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType "application/json" -Body $profile
$headers = @{ Authorization = "Bearer $($auth.token)" }
Invoke-RestMethod -Uri "$base/api/profile" -Headers $headers
```

Use only an evaluation-enabled development/demo environment; keep the returned token out of source control and public logs.

## What problem does it solve?

A food ordering assistant must do more than understand a sentence. It must preserve constraints across follow-up turns, avoid recommending incompatible dishes, recover from unavailable choices, and require explicit approval before executing an order.

Twiggy Genie separates **language interpretation from business authority**. The LLM interprets intent and suggests catalogue-grounded search parameters. A LangGraph workflow drives the interaction using typed MCP tools; the commerce layer independently validates state changes and authorization.

## Features

| Component / feature | Status | Functionality |
| --- | --- | --- |
| Genie assistant | Implemented | Natural-language food discovery, ordered recommendations, clarification, multi-turn selection, quantity changes, dish swaps, cart management, order tracking and cancellation |
| Commerce API | Implemented | User accounts, saved profiles, city-specific restaurant/menu search, carts, order previews, checkout, status history |
| Remote MCP | Implemented | Authenticated Streamable HTTP endpoint exposing 8 core tools and 3 cart-editing tools with typed inputs and structured outputs |
| Constraint enforcement | Implemented | Saved and explicit diet, allergen exclusions, spending caps, ETA and spice filtering, restaurant availability |
| Human-in-the-loop | Implemented | Preview before placement; an additional approval for totals above ₹2,000; expired, stale and replayed confirmations rejected |
| Semantic retrieval | Implemented | LLM-assisted mapping to actual city catalogue names, conservative lexical matching, filtered alternatives and clear no-match responses |
| Stateful orchestration | Implemented | Persistent conversation and pending approval state, task-scope awareness, profile-version invalidation and request idempotency |
| Web interface | Implemented | Account and profile pages, search/menu browsing, interactive chat, cart, approval cards, order history and streamed tool progress |
| Bonus — Hinglish | Implemented | Mixed Hindi-English text requests handled by the same intent and constraint pipeline |
| Evaluation | Implemented | Executable company-intent harness, supplemental scenarios, deterministic regression tests, MCP smoke test and optional LangSmith tracing |
| Voice input/output | Planned, not implemented | Separate experimental branch; not part of the evaluated text release |
| Google Maps integration | Implemented, optional | Geocoding and Routes APIs disabled by default; deterministic offline city-centre ETA |
| Unlimited or multiple chat histories | Not implemented | Only bounded recent conversation memory is persisted |

**Example requests**

- “Order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian.”
- “Show me something sweet.”
- “Make the second option two portions.”
- “Less spicy kar do, budget 400 ke andar rakhna.”
- “Mujhe kuch vegetarian chahiye, peanuts nahi.”

These are illustrative requests, not guaranteed matches in every city. Hinglish is supported as a text-input bonus; a separate language-specific accuracy benchmark has not been reported.

## Architecture at a glance

```mermaid
flowchart LR
    U[User] --> W[React web app]
    W --> A[FastAPI REST and SSE]
    A --> G[LangGraph Genie]
    G --> L[LLM intent planner]
    G --> M[Authenticated MCP client]
    X[External MCP client] --> S[Remote MCP endpoint]
    M --> S
    S --> C[Commerce services]
    A --> C
    C --> D[(PostgreSQL)]
    G --> D
    C --> R[ETA and location services]
    B[Order simulator] --> D
```

The Genie uses the same remote tool boundary as external MCP clients. Direct REST calls and MCP calls share commerce services rather than implementing separate checkout rules.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React, Vite, Tailwind CSS, React Router, Lucide icons |
| Backend | Python, FastAPI, Uvicorn, Pydantic, HTTPX |
| Agent | LangGraph; structured JSON intent planning using OpenAI-compatible provider endpoints |
| Models | Groq primary, Gemini fallback, optional OpenAI fallback |
| MCP | Official Python MCP SDK 1.29.0; Streamable HTTP |
| Database | PostgreSQL, SQLAlchemy 2, Alembic |
| Location | Optional Google Geocoding and Routes APIs; deterministic Haversine fallback |
| Observability/testing | Python pytest, Node test runner, evaluation harness, optional LangSmith |
| Deployment | Dockerized backend on Render; frontend on Vercel |

## Competition data

The supplied dataset remains the source of truth.

- 6 cities: Bengaluru, Mumbai, Delhi, Hyderabad, Pune and Chennai
- 120 restaurants (20 per city)
- 3,000 dishes (25 per restaurant)
- 40 company evaluation intents

Restaurant data includes city, cuisine, coordinates, rating, description, opening information and availability. Dish data includes IDs, diet type, Jain suitability, spice level, allergen tags, price, preparation time and rating. No catalogue entries are invented to satisfy a benchmark.

## Repository structure

```text
twiggy-genie/
├── README.md
├── ARCHITECTURE.md
├── EVALUATION.md
├── evaluation-results.json
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── data/twiggy_genie_v1/
│   ├── restaurants.json / restaurants.csv
│   ├── dishes.json / dishes.csv
│   └── intents.json
├── backend/
│   ├── app/
│   │   ├── main.py, config.py, schemas.py, errors.py
│   │   ├── api/          # HTTP commerce endpoints
│   │   ├── agent/        # LangGraph, planner, memory, MCP client, SSE
│   │   ├── mcp/          # Authenticated MCP gateway and tools
│   │   ├── services/     # Auth, catalogue, policy, commerce, location, simulator
│   │   ├── models/       # SQLAlchemy data models
│   │   └── db/           # Connection and seed importer
│   ├── migrations/       # Alembic schema migrations
│   ├── evals/            # Harness, checks, supplemental intents, prices
│   ├── scripts/mcp_smoke.py
│   └── tests/
└── frontend/
    ├── src/              # Pages, components, layouts, context, API and utilities
    ├── tests/
    └── package.json
```

## Local setup (Windows PowerShell)

### Prerequisites

Python 3.11+ (the user’s existing local tests used Python 3.11.9; Docker uses 3.12), Git, Docker with Compose, and Node.js compatible with the pinned Vite version (Node 22.12+ recommended). The tested constraints file records core Linux Python 3.12 versions; if a fresh Windows installation cannot resolve them, retain the existing working environment or check the dependency versions rather than assuming cross-platform pin compatibility. Obtain at least one configured LLM provider API key for model-backed requests.

### 1. Configure the project and start PostgreSQL

From the repository root:

```powershell
Copy-Item .env.example .env
# Edit .env before starting Compose.
docker compose up -d postgres
docker compose ps
```

The committed configuration template is [`.env.example`](.env.example); it contains placeholders rather than live secrets. Set these values in the root `.env`. Replace example passwords and keys with your own; URL-encode special characters in database credentials.

```dotenv
POSTGRES_USER=twiggy
POSTGRES_PASSWORD=replace_with_local_password
POSTGRES_DB=twiggy_db
DATABASE_URL=postgresql+psycopg://twiggy:replace_with_local_password@localhost:5433/twiggy_db
FRONTEND_ORIGIN=http://localhost:5173
TWIGGY_BASE_URL=http://127.0.0.1:8000

GROQ_API_KEY=
GROQ_MODEL=
GOOGLE_API_KEY=
GOOGLE_MODEL=
OPENAI_API_KEY=
OPENAI_MODEL=

CONFIRMATION_EXPIRY_SECONDS=300
HIGH_VALUE_ORDER_THRESHOLD=2000
DEFAULT_DELIVERY_SPEED_KMPH=20
SIMULATOR_ENABLED=true
ORDER_STEP_SECONDS=15
EVAL_TOKEN_ENABLED=true
GOOGLE_GEOCODING_ENABLED=false
GOOGLE_ROUTES_ENABLED=false
GENIE_TRACE_LLM=false
```

The planner uses configured keys in Groq → Gemini → OpenAI order. Set model names to models available to your account; the final evaluation used `qwen/qwen3.8-27b` and `gemini-3.5-flash-lite`. Quotas and model availability can change. The template includes some legacy knobs (such as JWT settings and provider-selection fields); current auth uses opaque tokens and current provider selection follows the code's fixed order.

### 2. Install backend and seed data

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -c constraints-tested.txt
python -m alembic upgrade head
python -m app.db.seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Database runs on local port 5433; API runs on 8000. Verify `http://127.0.0.1:8000/api/health` and `/api/health/db`.

### 3. Start frontend

In a separate terminal at the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. The Vite proxy routes local API calls to port 8000. Set `VITE_API_BASE_URL` for a separately deployed backend.

### 4. Try an order

1. Sign up and set a supported city, diet, budget and allergen preferences.
2. Ask Genie for a meal with constraints.
3. Choose a returned option; review or edit the cart.
4. Review the order preview and approve it explicitly. High-value orders require two approvals.
5. Open Orders to track the simulated delivery.

## REST endpoints (implementation contract)

Base path: `/api`. Except the public health and account/evaluation-token endpoints, requests require an authenticated bearer token. Evaluation-token access is conditional on server configuration.

| Method | Exact implemented route |
| --- | --- |
| GET | `/` |
| GET | `/api/health` |
| GET | `/api/health/db` |
| POST | `/api/auth/signup` |
| POST | `/api/auth/login` |
| POST | `/api/eval/token` |
| GET, PATCH | `/api/profile` |
| GET, POST | `/api/restaurants/search` |
| GET | `/api/restaurants/{restaurant_id}/menu` |
| GET, DELETE | `/api/cart` |
| POST | `/api/cart/items` |
| PATCH, DELETE | `/api/cart/items/{dish_id}` |
| POST | `/api/cart/swap` |
| POST | `/api/orders/preview` |
| POST, GET | `/api/orders` |
| GET | `/api/orders/{order_id}` |
| POST | `/api/orders/{order_id}/cancel` |
| GET | `/api/genie/state` |
| POST | `/api/genie/chat` |
| POST | `/api/genie/chat/stream` |

OpenAPI documentation is available at `/docs`. The remote MCP endpoint is exactly `/mcp`; the tool names below are the names registered in the actual server. No route or tool has been renamed by this documentation update.

## MCP integration

The public interface is Streamable HTTP at `/mcp`. Obtain a bearer token through account signup/login, or through `POST /api/eval/token` in an evaluation-enabled environment. Connect an MCP client with header `Authorization: Bearer <token>`. Initialize the session and discover tools with `list_tools`.

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | Filter restaurants and eligible dishes |
| `get_menu` | Inspect a restaurant menu |
| `add_to_cart` | Add a validated dish and quantity |
| `view_cart` | Retrieve current cart and totals |
| `preview_order` | Validate cart and issue expiring confirmation |
| `place_order` | Place only against a valid final confirmation |
| `track_order` | Read owned order and status history |
| `cancel_order` | Cancel an eligible owned order |
| `set_cart_quantity` | Edit or remove a cart item |
| `swap_cart_item` | Replace a cart item atomically |
| `clear_cart` | Clear cart and its spending cap |

Use the exact endpoint (no trailing slash). The MCP transport host/origin allowlists are configurable. Never pass identity in tool arguments; the token determines the user.

## Testing and evaluation

Run the following from `backend/` with its virtual environment active.

### Regression tests

Use a dedicated database named `twiggy_test`, never the production database. The integration suite modifies database state.

```powershell
# From root, create once (if not already present):
docker compose exec postgres createdb -U twiggy twiggy_test
# Then from backend:
$env:TEST_DATABASE_URL = "postgresql+psycopg://twiggy:YOUR_PASSWORD@localhost:5433/twiggy_test"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
python -m pytest -v
```

For frontend tests, run `npm test` and `npm run build` from `frontend/`.

### Remote MCP smoke test

With a development/evaluation-enabled server running:

```powershell
$env:TWIGGY_BASE_URL = "http://127.0.0.1:8000"
python -m scripts.mcp_smoke
```

This creates a fresh evaluation user, discovers tools and executes a constrained search without placing an order. Set the deployed base URL to test the remote service where evaluation access is enabled.

### Official company evaluation

Run against a running server and isolated demo/evaluation database. The harness creates independent evaluation users and can place simulated orders; it should not target a real production commerce environment.

```powershell
python -m evals.run --base-url http://127.0.0.1:8000 --delay 10
# Selected cases, for debugging:
python -m evals.run --ids 5 6 15 20 29 32 34
# Supplemental cases:
python -m evals.run --intents evals/supplemental_intents.json
```

Reports are generated in `backend/evals/reports/<UTC timestamp>/` as JSON and CSV. Delay helps avoid bursts but cannot bypass daily provider quotas.

### Final company-intent evaluation

| Metric | Latest result |
| --- | ---: |
| Total cases | 40 |
| Passed | 33 |
| Task success | **82.5%** |
| Failed / not evaluable / errors | 6 / 1 / 0 |
| Recorded constraint violations | **0 / 40 (0.0%)** |
| Average tool calls per case | 5.28 |
| Average end-to-end case latency | 15.48 s |
| p95 end-to-end case latency | 25.22 s |
| Model-turn pricing coverage | 0 / 40 |
| Observed model cost | Not available |

Earlier reported full regression run: 120 passed, 1 warning (before the latest refinement). The final 40-intent result is a separate live-model evaluation, not a claim that every final regression test was rerun. The raw outcomes and limitations are documented in [EVALUATION.md](EVALUATION.md).

## Deployment

Backend Dockerfile installs pinned/tested dependencies, copies the original catalogue, applies migrations, seeds the database and launches a single Uvicorn worker on the platform's `PORT`. Configure managed PostgreSQL with a `postgresql+psycopg://` URL, provider keys, `FRONTEND_ORIGIN` and MCP allowed hosts/origins. The container sets the internal MCP base URL to loopback on the same port. Configure the frontend build on Vercel with `VITE_API_BASE_URL` pointing to Render. Disable unrestricted evaluation-token issuance outside an intentionally isolated evaluation environment; use HTTPS and keep secrets out of Git.

## AI usage log

Generative AI was used as a development assistant throughout the project. The following is a retrospective summary of the actual assistance used, not a verbatim prompt transcript or a claim that every suggestion was accepted.

| Development phase | AI tool / assistance | Output or change applied | Verification / human involvement |
| --- | --- | --- | --- |
| Design and initial planning | ChatGPT; system design and implementation guidance | Commerce API, MCP boundary, LangGraph workflow, PostgreSQL storage and frontend architecture | Developer chose the architecture and technology stack and ran the application locally |
| Backend and agent implementation | ChatGPT; code generation, review and debugging | Authentication, typed MCP tools, agent routes, confirmation workflow, persistence and guardrails | Developer integrated changes and ran backend regression tests and MCP smoke tests |
| Documentation and deployment guidance | ChatGPT; setup, troubleshooting and document generation | README, architecture diagrams, evaluation report, setup and testing commands, Render/Vercel configuration guidance | Developer deployed the application and is responsible for final repository, security and live-access checks |

Representative development requests included reducing overly literal word matching, preserving allergy and budget constraints across follow-ups, preventing stale confirmation reuse and analyzing unsuccessful company evaluation cases. The developer selected and integrated the changes; the reported metrics are from the provided test execution output, not AI-generated estimates.

**Runtime AI usage (separate from development assistance):** Genie uses configured Groq, Gemini and optional OpenAI model endpoints for structured intent planning. The final live-model run recorded 37 Groq turns (`qwen/qwen3.8-27b`) and 3 Gemini turns (`gemini-3.5-flash-lite`). Deterministic approval, authorization, policy enforcement and commerce mutations remain in application code. Pricing coverage was unavailable for this run.

## Limitations and feature boundaries

- The supplied catalogue is finite and city-specific; no dishes are fabricated to satisfy an unavailable request.
- Allergy compatibility refers to declared dataset metadata, not real kitchen safety or cross-contamination guarantees.
- Offline ETA uses selected-city centre coordinates, restaurant coordinates and assumed delivery speed. Offline address-city consistency cannot be reliably validated; optional geocoding and traffic-aware routing are available but disabled by default.
- Genie retains the most recent 12 chat messages (up to six turns) and a bounded active-task dialogue, not unlimited historical chats or multiple conversation threads.
- Fulfillment and order status are simulated. No actual payment or courier integration is included.
- The implemented bonus is Hinglish text. Voice input and output are planned, not part of the evaluated text release.
