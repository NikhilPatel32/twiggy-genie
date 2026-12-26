# Twiggy Genie — System Architecture

This document describes the implemented text-based release of Twiggy Genie. The planned voice interface is intentionally separated from current functionality.

## 1. Design goals and boundaries

The system must translate natural-language requests into useful food recommendations and safe commerce operations. Its core design principle is **the model proposes; deterministic software authorizes and executes**.

- The database and original competition dataset are authoritative for dishes, prices, restaurants and order state.
- The model cannot generate valid order confirmations or directly modify database records.
- Every mutation is scoped to the authenticated user.
- Multi-turn context improves convenience without silently relaxing allergy, diet or spending constraints.
- Incompatible or unavailable requests should produce clarification or safe refusal, not invented dishes.
- A stable remote MCP contract enables tools to be reused by other clients independently of the Genie model.
- The system is a competition prototype: no payment processor, real restaurant integration or actual delivery.

## 2. System components

```mermaid
flowchart TB
    subgraph Client
        W[React and Vite interface]
        X[External MCP client]
    end
    subgraph Backend["FastAPI application"]
        A[REST routes]
        SSE[Genie REST and SSE routes]
        G[LangGraph orchestration]
        P[Structured intent planner]
        F[Auth and identity]
        MC[Remote MCP client]
        MS[Streamable HTTP MCP gateway]
        C[Shared commerce services]
        E[Location and ETA services]
        O[Order lifecycle simulator]
        ST[Conversation state and ledger]
    end
    subgraph External
        L[Groq / Gemini / OpenAI]
        MAP[Optional Google Maps APIs]
        LS[Optional LangSmith]
    end
    D[(PostgreSQL)]
    W --> A
    W --> SSE
    SSE --> F
    SSE --> G
    G --> P
    P --> L
    P -. optional tracing .-> LS
    G --> ST --> D
    G --> MC --> MS
    X --> MS
    MS --> F
    A --> F
    A --> C
    MS --> C
    C --> E
    E -. optional .-> MAP
    C --> D
    O --> D
```

### Frontend

The React app owns the presentation layer: account flows, saved profile editor, Genie interaction, restaurant/menu browsing, cart controls, approval cards and order history. API helpers manage bearer authentication; the frontend consumes SSE events to expose progress and updates state after tool effects. Authorization does not depend on UI visibility. Even an independently written client must pass backend validation.

### Backend composition

FastAPI initializes PostgreSQL health connectivity, starts the order simulator (when enabled), creates the MCP server and runs its Streamable HTTP session manager in the application lifespan. The REST router, Genie router and exact `/mcp` route share the same app. SQLAlchemy sessions provide transactional access to PostgreSQL. Docker starts a single worker for the deployed prototype.

### Source-to-component map

| Path (under backend/app/) | Responsibility |
| --- | --- |
| `main.py`, `config.py` | Lifecycle, routing, CORS, environment and business settings |
| `api/routes.py` | Authenticated REST commerce API |
| `schemas.py`, `errors.py` | Validated inputs and typed domain errors |
| `agent/routes.py` | Chat, state and SSE transport |
| `agent/store.py` | Persistence, advisory lock and request ledger |
| `agent/graph.py` | State machine, search, selection, editing and approvals |
| `agent/provider.py`, `agent/schemas.py` | LLM prompt and structured intent validation |
| `agent/context.py`, `agent/constraints.py` | Profile/cart synchronization, task scope and explicit constraint extraction |
| `agent/vocabulary.py` | City-specific ground-truth menu vocabulary |
| `agent/client.py` | Authenticated remote MCP calls and tool traces |
| `mcp/auth.py`, `mcp/server.py`, `mcp/schemas.py` | Bearer gateway, tool registry, input/output contracts |
| `services/auth.py`, `services/policy.py` | Account identity, saved preferences and dietary/allergen checks |
| `services/catalogue.py`, `services/search_terms.py` | Search, lexical normalization, ranking and diagnostic codes |
| `services/commerce.py` | Cart mutations, preview, checkout and owned orders |
| `services/location.py`, `services/simulator.py` | Location resolution, ETA and simulated lifecycle |
| `models/`, `db/` | Database entities, sessions and catalogue seeding |

## 3. Authentication and trust boundaries

Accounts use salted scrypt password hashes. Login or signup issues a cryptographically random opaque bearer token; the SHA-256 digest and expiry are stored in `auth_sessions`. The server authenticates requests against the stored digest. This is session-token authentication, not JWT authentication.

A user profile contains city, delivery address/location, diet (veg, Jain, eggetarian or nonveg), allergy exclusions, optional budget and a version counter. Profile mutation increments its version. REST and MCP derive user identity from the token; user IDs supplied by an LLM or caller are not accepted as authority.

The MCP gateway authenticates each request and propagates the user through a request-local context variable. Tool execution uses a separate SQLAlchemy session with thread-pool dispatch for synchronous commerce logic. Transport security enables DNS-rebinding protection with host/origin allowlists. The server is stateless at the MCP transport layer, while application state persists in PostgreSQL.

The evaluation token endpoint creates synthetic users from supplied evaluation profiles. Protect or disable this feature outside competition/demo environments. CORS is not a substitute for authentication.

## 4. Agent orchestration

The LangGraph graph uses explicit nodes rather than an unrestricted autonomous tool loop.

```mermaid
flowchart TD
    START([Start turn]) --> Load[load: synchronize profile and cart context]
    Load --> Route{route}
    Route -->|Recognized approval or rejection| Approval[approval]
    Route -->|Known social or profile request| Respond[respond]
    Route -->|Numbered choice| Execute[execute]
    Route -->|Other request| Interpret[interpret]
    Interpret --> Execute
    Approval --> End([End turn])
    Respond --> End
    Execute --> End
```

### Node behavior

1. **load:** synchronizes current profile and cart context with persisted memory.
2. **route:** recognizes explicit approval/rejection, numbered selections, known greetings/social phrases, profile help and reset requests. New unrelated instructions invalidate pending approval. Deterministic paths can avoid model calls.
3. **interpret:** invokes the structured planner when needed, validates the returned intent and applies explicit constraints and scope reconciliation. General chat or profile questions should not trigger commerce tools.
4. **execute:** handles known actions such as search, order intent, choose, edit, preview, track, cancel, clear and clarification. Tools are invoked through the authenticated MCP client, not by unrestricted model-generated code.
5. **approval:** checks pending preview/reference and cart/profile versions, distinguishes the first high-value approval from the final approval and calls the appropriate tool.
6. **respond:** produces a non-mutating response for deterministic routes.

The schema limits actions and fields (quantity, budget, ETA, diet, spice bounds, catalogue candidates and IDs). It deliberately has no free-form placement or approval action. No user ID or secret confirmation ID is requested from the LLM.

### LLM provider strategy

`provider.py` builds a concise context with profile, current task information and a city-specific menu vocabulary. The model is asked for a single JSON object validated by Pydantic's `Intent` schema (unknown fields forbidden; typed and bounded fields). Configured providers are attempted in fixed order:

1. Groq — `GROQ_API_KEY`, `GROQ_MODEL`.
2. Gemini — `GOOGLE_API_KEY`, `GOOGLE_MODEL`.
3. OpenAI — `OPENAI_API_KEY`, `OPENAI_MODEL`.

Each provider uses an OpenAI-compatible chat-completions API. Missing keys are skipped; provider failures or invalid responses can fall through. The implementation uses a 25-second HTTP client timeout per provider invocation (not a guarantee on end-to-end latency). If no provider produces a usable plan, the agent fails safely instead of pretending an order succeeded. Optional LangSmith tracing records model invocations when enabled; keys remain outside traced arguments. Provider requests do contain selected context, so production deployment should review privacy and retention.

### Multi-turn context and idempotency

The conversation is stored in PostgreSQL JSONB rather than browser-only memory. The recent display history retains the last 12 messages (up to six completed turns); the active-task dialogue passed to the planner is bounded to eight messages. The state endpoint returns recent history, suggestions and sanitized pending approval data. This is per-user bounded memory, not an unlimited archive or multi-conversation chat system. The state contains current task constraints, recommendations, recent conversation information, cart context and pending approval metadata. The cart and order records remain independently authoritative.

- Independent browsing resets old query/budget/spice/ETA task details where appropriate without altering an existing cart.
- Follow-up requests preserve the relevant task context.
- Saved diet and allergens cannot be overridden by a less restrictive planner result. Explicit exclusions are retained conservatively within the relevant task.
- Profile version changes drop stale preferences, suggestions and pending approval context. Backend confirmation checks independently invalidate previously issued previews.
- The graph uses scoped task memory and an independent backend cart cap; an unrelated search cannot loosen the existing cart cap.

Each chat request contains a UUID `request_id`. The store serializes per-user turns with a PostgreSQL advisory lock and records a fingerprint and RUNNING/DONE status in the ledger. A completed duplicate request can return its cached response; incompatible reuse or uncertain in-progress state is not blindly rerun. This is separate from order-level idempotency. A process failure may require state review before retrying an interrupted turn.

## 5. Semantic search and catalogue grounding

The original problem with purely literal word matching is that a phrase like “something sweet” or “veg dinner under 300” is not necessarily the stored name of a dish.

The current implementation combines **semantic interpretation with deterministic retrieval**, not a vector database or unconstrained model-generated recommendations.

```mermaid
flowchart LR
    Q[User request] --> C[Explicit hard constraints]
    Q --> V[Planner with city vocabulary]
    V --> I[Validated intent and grounded dish names]
    C --> S[Normalized search filters]
    I --> S
    S --> D[(Actual city catalogue)]
    D --> F[Diet, allergens, availability, price, ETA and spice filters]
    F --> R{Eligible matches?}
    R -->|Yes| L[Ranked choices and IDs]
    R -->|No| N[Aggregate diagnostics and safe alternatives]
    L --> U[Ask user to select]
    N --> U
```

1. Build vocabulary from canonical names and cuisines in the supplied dataset for the user's city.
2. Extract a named food query when the user explicitly requests a dish; for broader cravings, allow grounded semantic candidates in `dish_names` (at most 12).
3. Validate candidate names against the actual catalogue vocabulary and use conservative token/name matching to handle punctuation and name variants. Do not treat an unrelated similar token as an exact dish.
4. Normalize search categories such as dessert/sweet and broad meal requests. Strip redundant restriction words only if their corresponding hard filters are already enforced.
5. Apply city, restaurant, diet, allergen, price, ETA, spice and other requested filters in the shared catalogue service. Free-text restaurant descriptions are not exposed through the menu/search result schemas; they are not instructions to the model. Restaurants are not rejected solely because a description contains injected text.
6. Rank eligible choices using catalogue attributes (including budget preference, ETA and rating where applicable) and present a small selection rather than adding arbitrary items.
7. If no match exists, return diagnostic reason codes and, where appropriate, separately identified compatible alternatives. A substitution is not treated as the original named dish and requires the user's choice.

Diet and allergen hard constraints are the intersection of saved policy and explicit request constraints. The saved default budget is a recommendation preference; an explicit cart spending cap is a hard limit. Generic browsing does not inherit unrelated cart restrictions; mutation still respects authoritative cart constraints. A named dish cannot bypass the backend just because the LLM believes it is suitable.

This design offers semantic flexibility and explainability against a small finite catalogue. It does not require embedding indexing, but remains limited by model interpretation, catalogue coverage and imperfect lexical aliases.

## 6. Commerce domain and guardrails

### Search and eligibility

The catalogue contains 120 restaurants and 3,000 dishes across six cities. Search filters by delivery city, cuisine/query and restaurant; does not expose free-text restaurant descriptions and excludes closed restaurants; applies requested constraints to the result. Diet checks account for veg, egg, nonveg and Jain suitability. Allergen exclusions are normalized and intersected with dish labels.

The agent enforces additional task-specific limits on options, explicit allergens, ETAs and cart plans. The backend independently validates saved diet, saved allergens, availability, city, cart spending cap and confirmation state for commerce operations. It does not rely on the agent for those invariants.

### Cart and budget

- One active cart per user; one restaurant per nonempty cart.
- Each line has a canonical dish ID and positive quantity; quantity zero is a removal in the edit flow.
- The price is read from the database. Mutations are transactional and may be rejected without partial changes.
- A requested cart spending cap can tighten, not silently relax. Clearing the cart resets its cap.
- Every effective cart change increments the version. Old previews no longer authorize the changed contents.
- The current prototype uses item prices and quantities; the delivery fee is zero. No real payment is processed.

### ETA

Location resolution uses city-centre coordinates when geocoding is disabled or for evaluation profiles. If geocoding is enabled but cannot verify a suitable address, the service returns an explicit error rather than silently inventing a location. Restaurant coordinates come from the competition dataset. Google route-matrix travel estimates are optional; otherwise Haversine distance and configured delivery speed estimate travel time. A dish ETA combines preparation and travel; cart ETA uses the maximum item preparation time plus travel. This is an estimate, not a live delivery guarantee. With geocoding disabled, the selected city is authoritative and the address string is not verified against that city; an inconsistent address can therefore produce an approximate ETA for the selected city. Evaluation profiles always use city-centre coordinates for reproducibility. With geocoding enabled, the resolver checks returned locality and rejects unresolved, mismatched or insufficiently specific addresses.

### Checkout and human approval

```mermaid
sequenceDiagram
    participant U as User
    participant G as Genie / client
    participant C as Commerce service
    participant D as PostgreSQL
    U->>G: Choose items and request preview
    G->>C: preview_order
    C->>D: Lock user and validate cart + profile
    C-->>G: Snapshot, total, ETA, expiry and confirmation
    G-->>U: Show preview
    alt Total above INR 2000
        U->>G: First explicit approval
        G->>C: preview_order with initial approval ID
        C->>D: Consume initial token and create next
        C-->>G: Fresh high-value-approved preview
        G-->>U: Show final approval request
    end
    U->>G: Explicit final approval
    G->>C: place_order with final confirmation ID
    C->>D: Validate, consume, insert order, clear cart atomically
    C-->>G: Order ID and current status
    G-->>U: Order placed
```

A preview is created only for a valid nonempty cart. Confirmation IDs are random tokens whose hashes are stored server-side with user, cart ID, cart version, profile version, total, stage and expiration (default 300 seconds). The pending UI uses a separate approval reference.

At placement the backend validates ownership, expiry, unused status, cart/profile versions, unchanged total and the required stage; it revalidates the cart and restaurant. For totals strictly greater than ₹2,000, the initial confirmation cannot place an order: it must be consumed to issue a fresh high-value-approved preview, which requires a second explicit approval.

Order creation, item snapshots, event history, token consumption and cart clearing occur within a single committed transaction. Mutations lock the user aggregate and checkout checks catalogue state; a uniqueness constraint on source-cart/version prevents redundant orders from the same cart revision. The system rejects replayed, stale, cross-user and expired tokens, including requests arriving outside the Genie UI.

### Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    PREPARING --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

The optional background simulator advances eligible orders on configured timing (default 15 seconds per stage), using database state and recording events. Cancellation is restricted to eligible owned orders before dispatch. Delivery, cancellation and status history are simulated; no external courier is contacted.

## 7. PostgreSQL data model

```mermaid
erDiagram
    USERS ||--|| PROFILES : has
    USERS ||--o{ AUTH_SESSIONS : authenticates
    USERS ||--|| CARTS : owns
    RESTAURANTS ||--o{ DISHES : lists
    CARTS ||--o{ CART_ITEMS : contains
    DISHES ||--o{ CART_ITEMS : references
    USERS ||--o{ CONFIRMATIONS : authorizes
    CARTS ||--o{ CONFIRMATIONS : snapshots
    USERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o{ ORDER_EVENTS : records
    USERS ||--o| AGENT_CONVERSATIONS : remembers
    USERS ||--o{ AGENT_TURNS : records
```

| Entity | Role |
| --- | --- |
| users, profiles, auth_sessions | Account, preference/version, credential digest and expiry |
| restaurants, dishes | Original catalogue with stable IDs and policy labels |
| carts, cart_items | Active cart aggregate, spending cap, version and quantities |
| confirmations | Hashed expiring one-time preview tokens and version bindings |
| orders, order_items, order_events | Durable order snapshots, lifecycle and audit history |
| agent_conversations | Per-user JSONB agent memory |
| agent_turns | Request idempotency ledger and cached result |

Schema migration and catalogue seeding are performed separately. SQLAlchemy session ownership, foreign keys, uniqueness constraints and database-level locks support consistency beyond application checks.

## 8. Interfaces

### REST API

All commerce and Genie endpoints except health, signup/login and the explicitly enabled evaluation-token endpoint require a bearer token.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/`, `/api/health`, `/api/health/db` | Service and database health |
| POST | `/api/auth/signup`, `/api/auth/login` | Account token |
| POST | `/api/eval/token` | Synthetic evaluation user |
| GET / PATCH | `/api/profile` | Read or update saved profile |
| GET / POST | `/api/restaurants/search` | Search with structured filters |
| GET | `/api/restaurants/{restaurant_id}/menu` | Restaurant menu |
| GET / DELETE | `/api/cart` | Read / clear current cart |
| POST | `/api/cart/items` | Add item |
| PATCH / DELETE | `/api/cart/items/{dish_id}` | Set quantity / remove item |
| POST | `/api/cart/swap` | Replace cart item |
| POST | `/api/orders/preview` | Obtain checkout preview |
| POST / GET | `/api/orders` | Place approved order / list owned orders |
| GET | `/api/orders/{order_id}` | Track owned order |
| POST | `/api/orders/{order_id}/cancel` | Cancel eligible order |
| GET | `/api/genie/state` | Recover conversation state |
| POST | `/api/genie/chat` | Structured JSON turn response |
| POST | `/api/genie/chat/stream` | SSE turn response |

OpenAPI at `/docs` is the authoritative schema for REST inputs. Domain failures return structured error codes and messages; validation failures reject malformed inputs.

### Remote MCP contract

`/mcp` uses the official Python MCP SDK, stateless Streamable HTTP, JSON structured results and bearer authentication. The tool registry exposes read tools (search_restaurants, get_menu, view_cart, track_order) and write tools (add_to_cart, preview_order, place_order, cancel_order, set_cart_quantity, swap_cart_item, clear_cart). Inputs and outputs use typed schemas and commerce exceptions become tool errors. The Genie client calls this same interface over HTTP, rather than bypassing it to call the underlying services for mutations.

Tool descriptions communicate approval policy to external agents; the backend enforces the token and stage prerequisites. An external client is responsible for displaying the preview and collecting actual user approval, not merely simulating a confirmation click.

### Streaming

The frontend posts a UUID request ID, message and optional approval reference to the chat streaming endpoint. The server emits `tool_call`, `tool_result`, `final` or `error` events and heartbeat comments, with final structured state suitable for UI updates. Streaming describes progress, not token-by-token generation. The non-streaming endpoint uses the same execution path.

## 9. Evaluation and observability

The harness runs the supplied intents against the live Genie REST endpoint, using independent evaluation profiles and matching tool/order evidence against the original catalogue. It drives selections and approval steps where appropriate; detects no-premature-order behavior, required food, preview, price, diet and allergen constraints, and other scenario-specific requirements. It records case checks, violations, errors, model usage, latency and tool traces. It does not count an empty cart as a successful food order.

Testing layers include deterministic policy/unit tests, PostgreSQL integration, real MCP transport and isolation, controlled-planner conversation regressions, evaluator tests, frontend tests and real-provider end-to-end company evaluations. Model-dependent evals complement rather than replace deterministic tests.

The final result is **33/40 (82.5%) task success and 0 recorded constraint violations**, with six failures and one not-evaluable case. Refer to [EVALUATION.md](EVALUATION.md) for actual failure details, model usage and caveats. Optional LangSmith tracing helps inspect intent-planner behavior; the local harness records aggregate metrics even without LangSmith.

## 10. Deployment and trade-offs

The frontend is deployed separately from the Dockerized backend. PostgreSQL is persistent; the container includes the original catalogue and applies migrations and seed import at startup. The internal MCP base URL uses loopback, avoiding public-network round trips for Genie tools on the same service. External MCP clients connect to the public HTTPS endpoint.

Key trade-offs:

- Structured planning is cheaper and more auditable than allowing arbitrary model tool execution, but intent extraction can still be wrong.
- Grounded vocabulary works for this dataset without maintaining a vector service; a larger catalogue could need indexed or hybrid retrieval.
- User-level locks simplify same-user consistency but serialize concurrent turns; interruption/recovery and horizontally scaled simulator operations need further production testing.
- SSE improves progress visibility, but network, model and tool latency remain material.
- The system does not prove the user is medically safe from allergens; it enforces only declared catalogue metadata.
- Provider quotas, fallbacks and availability affect repeatability. Unknown pricing is not treated as zero cost.
- Evaluation results reflect the supplied 40 scenarios, not all possible real-world traffic.

## 11. Bonus feature and planned voice extension

**Implemented bonus: Hinglish text input.** Mixed-language requests flow through the same structured planner, semantic grounding and deterministic constraints, without creating a second commerce pipeline. Replies and tool labels need not be localized uniformly; no separate Hinglish benchmark has been measured.

**Planned after this release: voice input and voice output.** The proposed feature branch should add speech-to-text before the existing text chat API and text-to-speech after the final reply. Keep visible transcripts editable, preserve text fallback, and do not automatically turn a transcription into an order approval. The existing approval controls and backend requirements must remain authoritative. Speech-provider choice, audio permissions, error recovery, speech privacy, Hinglish accuracy and E2E safety tests are future work; no voice capability is claimed in the current release.