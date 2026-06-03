# RM Copilot — Agentic AI for Banking CRM

> An AI co-pilot for bank **Relationship Managers (RMs)**. The RM types a request in plain
> English; the agent **plans**, calls **tools** to retrieve & reason over real data, identifies
> high-value customers, **scores conversion propensity with explanations**, recommends products,
> and drafts **compliance-checked** personalized WhatsApp outreach — all with a **live, visible
> reasoning trace** and **human-in-the-loop** approval.

Primary use case (from the brief):
> *“Find high-value customers likely to convert for a personal loan this month and generate
> personalized WhatsApp messages.”*

---

## ✨ Why this is genuinely *agentic* (not hardcoded)

- The LLM **decomposes the task and decides which tools to call** in a function-calling loop.
- It **cannot fabricate customer data** — the system prompt forbids it and data only enters via
  tools (DB-backed). Every score and message is grounded in real, retrieved facts.
- Every step (**plan → tool call → observation → decision → final**) is streamed to the UI as a
  structured trace event, so the reasoning is visible and auditable.
- A cross-cutting **LLM Decision Layer** handles the small judgment calls (intent
  disambiguation, empty-result retries, tool-error recovery, tone/method selection) instead of
  brittle `if/else`.
- A **provider fallback chain** (Gemini → Groq → Ollama) plus a **deterministic, still-tool-driven
  offline plan** means the demo works even with no API key and never returns a canned answer.

---

## 🏗 Architecture

```mermaid
flowchart TB
    subgraph FE["Frontend — React + TS + Vite + Tailwind"]
        CP[ChatPanel] --- AT[AgentTrace · live timeline]
        AT --- RES[Results · CustomerTable + MessageCard + ComplianceBadge]
    end

    subgraph API["Flask API"]
        CHAT["/api/chat · SSE stream"]
        CUST["/api/customers · /products · /health"]
    end

    subgraph AGENT["Agent core"]
        ORCH[Orchestrator · plan→act→observe→reason loop]
        TRACE[TraceEmitter]
        REG[Tool Registry · 6 tools]
        subgraph LLM["LLM layer"]
            FB[FallbackLLM · retry + provider chain]
            DEC[Decision Layer · decider.py]
            P1[Gemini] & P2[Groq] & P3[Ollama]
        end
    end

    subgraph SVC["Services — pure business logic"]
        CSVC[customer] & TSVC[transaction] & SSVC[scoring · heuristic/ML]
        PSVC[product] & MSVC[messaging] & XSVC[compliance]
    end

    DB[(SQLite · SQLAlchemy)]
    ML[(model.pkl · scikit-learn)]

    CP -->|POST message| CHAT --> ORCH
    ORCH --> TRACE -->|SSE events| AT
    ORCH --> REG --> SVC --> DB
    ORCH --> FB --> P1 & P2 & P3
    FB --- DEC
    SSVC --> ML
    CUST --> SVC
```

**Strict layering:** `routes → agent/services → tools → db/scorer/llm`. Routes never touch the DB
directly; tools wrap services; the agent orchestrates tools.

---

## 🔄 Execution flow (one query, end-to-end)

```mermaid
sequenceDiagram
    participant RM
    participant UI as Frontend (SSE)
    participant API as Flask /api/chat
    participant ORC as Orchestrator
    participant DEC as Decision Layer
    participant LLM as FallbackLLM
    participant TOOL as Tools → Services → DB

    RM->>UI: "Find personal-loan prospects & message them"
    UI->>API: POST /api/chat
    API->>ORC: run(message, history)
    ORC->>DEC: disambiguate(intent)
    DEC-->>ORC: {objective: acquire, product: Personal Loan}
    ORC-->>UI: trace: plan
    loop until final answer (max_steps)
        ORC->>LLM: chat(messages, tools)
        LLM-->>ORC: tool_call(query_customers,…)
        ORC-->>UI: trace: tool_call
        ORC->>TOOL: execute(query_customers)
        TOOL-->>ORC: customers[]
        ORC-->>UI: trace: observation
        Note over ORC,DEC: empty result? → Decision Layer decides a retry
    end
    ORC->>TOOL: generate_outreach_message → compliance_check
    ORC-->>UI: trace: final {customers, messages, compliance}
    UI-->>RM: ranked customers + scores + compliant drafts
```

---

## 🔧 Tool design & usage (the 6 tools)

Each tool has a **Pydantic input schema** (its contract), is registered in `registry.py`, exposed
to the LLM as a JSON function spec, and backed by a **service**. Tool errors are caught by the
registry and returned as structured observations so the agent can recover.

| Tool | Args | Returns | When the agent calls it |
|---|---|---|---|
| `query_customers` | segment, min/max income, city, min_balance, holds/excludes_product, min_credit_score, limit | Ranked compact customer summaries | First — to shortlist candidates |
| `get_transactions` | customer_id, months, category | Txns + aggregates (salary trend, EMI/income, idle-balance, **loan-intent** signal, top categories) | To read behavior before scoring |
| `score_conversion_propensity` | customer_id, product_category, method | `score 0–100`, band, **signed factors w/ explanations**, eligibility | To rank & explain propensity |
| `recommend_products` | customer_id, goal, method | Ranked NBO list w/ eligibility + fit + propensity | Next-best-offer / cross-sell |
| `generate_outreach_message` | customer_id, product, tone, max_length, language | Grounded WhatsApp draft + **facts_used** | To draft outreach |
| `compliance_check` | message_text, product | `pass`, structured violations, suggested_fix | Always after drafting (revise loop) |

A meaningful multi-tool chain is therefore forced:
`query → transactions → score → (recommend) → generate → compliance`.

---

## 🧠 Propensity scoring — explainable by design

Two engines behind one `Scorer` interface (`SCORER=heuristic|ml`), returning the **same shape** so
the UI/agent are identical:

```json
{ "score": 72.5, "band": "High", "eligible": true, "method": "heuristic",
  "factors": [ {"name":"loan_intent","contribution":16,"direction":"positive",
                "explanation":"Recent large discretionary purchase suggests a financing need."} ] }
```

- **Heuristic (default):** transparent weighted features — salary trend, idle balance, EMI load,
  tenure, credit band, recent discretionary spend, already-holds suppression, segment fit. Each
  feature emits a signed contribution + a human "why". Eligibility failure → hard zero.
- **ML (optional):** `python -m ml.train` builds a feature frame from the DB, trains a standardized
  **LogisticRegression** on the hidden `converted` label (ROC-AUC ≈ 0.79), and emits
  `coefficient × feature` contributions in the *same* factor shape.

---

## 🛡 Compliance guardrails (a BFSI differentiator)

`compliance_service.py` runs a deterministic rule engine and returns structured violations:

- ❌ Guaranteed-return / “assured” / “risk-free” claims
- ❌ Rate quoted without APR / “p.a.” / “T&C apply”
- ❌ False urgency (“act now or lose forever”)
- ✅ Mandatory opt-out line (“Reply STOP to opt out”)
- ✅ No raw sensitive PII (account/card/PAN-like)
- ✅ Sane WhatsApp length/format

The agent calls `compliance_check` after drafting; on failure it revises and re-checks — a visible
closed-loop correction in the trace.

---

## 🚀 Setup & run

### Prerequisites
- Python 3.11+, Node 18+
- *(optional)* a **free** Gemini API key — https://aistudio.google.com/app/apikey

> **No key?** Everything still runs in **offline deterministic mode**: the agent executes the real
> tool chain (query → score → generate → compliance) with a fixed orchestration. Outputs are still
> data-driven, never hardcoded. Add a key for full conversational agentic reasoning.

### 1) Backend
```bash
cd backend
python -m venv .venv && .venv\Scripts\activate      # Windows
# source .venv/bin/activate                          # macOS/Linux
pip install -r requirements.txt

copy .env.example .env        # then add GEMINI_API_KEY (optional)
python -m db.seed             # build the synthetic DB (~1.2k customers, ~115k txns)
python -m ml.train            # optional: train the ML scorer → ml/model.pkl
python run.py                 # serves http://localhost:5000
```

### 2) Frontend
```bash
cd frontend
npm install
npm run dev                   # serves http://localhost:5173 (proxies /api → :5000)
```

Open **http://localhost:5173**, click an example prompt, and watch the agent work.

### Tests
```bash
cd backend && python -m pytest -q     # 19 tests: tools, scoring, compliance
```

### Logs — see exactly what the backend is doing
Every action is logged in **plain English** to both the console and a rotating file at
`backend/logs/rm_copilot.log`. You don't need to read the code to follow along — a typical run reads
like a story:

```
info | Agent        | The agent received a new request: "Find personal loan prospects..."
info | Customers    | Searching the customer database. Conditions: {'min_credit_score': 700} ...
info | Customers    | The search matched 214 customer(s); returning the top 8. Highest-balance match: ...
info | Agent        | 🔧 The agent decided to score how likely a customer is to convert ...
info | Scoring      | Result for Dharmajan Lall: score 66/100 (High likelihood). Main reason: Excellent credit score (797).
info | Compliance   | Compliance check PASSED — the message follows the banking communication rules.
info | Agent        | 🎉 The agent finished. It identified 8 customer(s) and drafted 3 message(s).
```

Set the verbosity with `LOG_LEVEL` in `.env`: `DEBUG` (everything, incl. low-level detail),
`INFO` (default), or `WARNING` (problems only).

---

## ⚙️ Configuration (`backend/.env`)

| Var | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | Primary provider |
| `LLM_FALLBACK_CHAIN` | `gemini,groq,ollama` | Ordered resilience chain |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | — | Free-tier keys |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local offline provider |
| `SCORER` | `heuristic` | `heuristic` or `ml` |
| `MAX_AGENT_STEPS` | `12` | Tool-loop safety cap |
| `MAX_LLM_RETRIES` | `2` | Per-provider retry budget |
| `DB_PATH` | `rm_copilot.db` | SQLite file |

---

## 🧩 Extensibility guide

- **Add a tool:** create a `Tool` subclass with a Pydantic args model, register it in
  `registry.build_default_registry`. It's auto-exposed to the LLM — no orchestrator change.
- **Swap the LLM:** implement `LLMProvider.chat` for your SDK, add it to the provider factory in
  `fallback.py`, set `LLM_PROVIDER`. Tool-call normalization keeps the orchestrator agnostic.
- **Swap the scorer:** implement `Scorer.score` (same factor shape), wire it into
  `scoring_service.get_scorer`. UI is unchanged.
- **Swap the DB:** change `DB_PATH`/`DB_URL` to Postgres — SQLAlchemy models are portable.
- **Add a compliance rule:** add a pattern in `compliance_service.py`; tests document expected
  behavior.

---

## ⚖️ Trade-offs & limitations

| Choice | Trade-off |
|---|---|
| **Synthetic data** (Faker) | No real PII; the "hot prospect" signal is engineered so results are obviously sensible — but the agent still must *discover* them via tools. |
| **Heuristic default scorer** | Interpretability over learned accuracy; ML is provided as the extensibility path. |
| **SQLite** | Zero-config; swap to Postgres for concurrency/scale. |
| **SSE (not WebSocket)** | One-way simplicity is enough for a trace stream. |
| **In-memory sessions** | Simple; documented SQLite/Redis swap for durability. |
| **Simulated WhatsApp send** | Real delivery = Twilio / WhatsApp Business API (paid). |
| **Free-tier LLMs** | Rate limits/latency mitigated by retry + provider fallback + caching of the deterministic plan. |
| **Single RM, no auth** | No RBAC/multi-tenant (production extension). |

---

## 📁 Repository structure

See [`PLAN.md`](./PLAN.md) §3 for the full tree. Top level:

```
backend/   Flask API · agent (orchestrator, llm, tools) · services · models · db · ml · tests
frontend/  React + TS + Vite + Tailwind (ChatPanel · AgentTrace · CustomerTable · MessageCard)
PLAN.md    the implementation plan this repo follows
demo-script.md   5–10 min video script (≥3 use cases + architecture trade-offs)
```

---

## 🎬 Demo

See [`demo-script.md`](./demo-script.md) for the scripted walkthrough of the primary use case plus
next-best-offer, cross-sell, and a multi-turn context follow-up.
