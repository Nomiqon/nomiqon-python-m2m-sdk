<div align="center">

<img src=".github/assets/logo.png" alt="Nomiqon Logo" height="90" /><br/>

# Nomiqon Python SDK

### Production Integration Blueprints for M2M Autonomous Spending

**Enterprise-grade Python SDK enabling autonomous AI Agents to execute<br/>Machine-to-Machine (M2M) micro-payments on Solana with full on-chain auditability.**

<br/>

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e?style=flat-square)](LICENSE)
[![Powered by Nomiqon](https://img.shields.io/badge/payments-Nomiqon-4F6DFB?style=flat-square)](https://nomiqon.com)
[![Network: Solana · USDC](https://img.shields.io/badge/network-Solana%20%C2%B7%20USDC-9945FF?style=flat-square)](https://solana.com)

<br/>

[Website](https://nomiqon.com) • [Documentation](https://docs.nomiqon.com) • [Console](https://app.nomiqon.com/dashboard) • [Report Bug](https://github.com/nomiqon/nomiqon-python-m2m-sdk/issues)

</div>

---

## What This Repository Is

The Nomiqon Python SDK ships with a set of **production integration blueprints** — fully operational, deployment-ready agent patterns that demonstrate how autonomous AI systems settle M2M payments on Solana.

These are not tutorials.  Each blueprint is a functional microservice pattern that engineering teams can fork, adapt, and deploy directly into production pipelines.

**Core capabilities:**

- Programmatic USDC transfers on Solana with sub-second settlement confirmation
- Typed exception hierarchy with deterministic retry logic for every failure class
- Pydantic v2 validated request/response models — malformed payloads are rejected at construction, not at the API boundary
- On-chain `transaction_signature` recorded with every settlement for tamper-proof auditability
- Full `NomiqonClient` connection-pool lifecycle management

**Production patterns covered:**

| Blueprint | Pattern |
|---|---|
| `standalone_payment_worker.py` | Single-shot settlement worker — cron, event-driven, serverless |
| `autonomous_oracle_agent.py` | Continuous M2M data-acquisition loop with per-query fee settlement |
| `multi_agent_crew_settlement.py` | Multi-agent CrewAI pipeline with oracle + settlement specialisation |

---

## System Architecture

```
┌───────────────────────────────────────────────────────────────────────┐
│                        Nomiqon Agent Runtime                          │
│                                                                       │
│   ┌──────────────────────┐  data verified  ┌──────────────────────┐  │
│   │   Data Collection    │ ───────────────▶ │   Settlement Layer   │  │
│   │   Worker / Oracle    │                  │   NomiqonClient      │  │
│   │   Intelligence Agent │                  │   send_payment_with_ │  │
│   └──────────────────────┘                  │   retry()            │  │
│           ▲  retry ≤ N                      └──────────┬───────────┘  │
│           └─────────                                   │  retry ≤ N   │
│                                                        ▼  (transient) │
│                                          Nomiqon API / Solana RPC     │
│                                          ──────────────────────────   │
│                                          transaction_signature         │
│                                          0.001 USDC confirmed on-chain │
└───────────────────────────────────────────────────────────────────────┘
```

---

## Repository Layout

```
nomiqon-python-m2m-sdk/
├── setup.py                              # Installable package
├── requirements.txt                      # Pinned runtime dependencies
├── .env.example                          # Credential template
├── .gitignore
├── LICENSE                               # MIT
├── README.md
│
├── nomiqon_sdk/                          # Core SDK package
│   ├── __init__.py                       # Public API surface
│   ├── py.typed                          # PEP 561 inline types marker
│   ├── client.py                         # NomiqonClient — connection management & retry
│   ├── exceptions.py                     # Typed exception hierarchy
│   └── models.py                         # Pydantic v2 request / response models
│
└── blueprints/                           # Production integration blueprints
    ├── standalone_payment_worker.py      # Single-shot settlement worker
    ├── autonomous_oracle_agent.py        # Continuous data-acquisition + settlement loop
    └── multi_agent_crew_settlement.py    # CrewAI multi-agent settlement pipeline
```

---

## Prerequisites

- Python **3.10** or newer
- A [Nomiqon](https://nomiqon.com) account with a **Project ID** and **Secret Key**
- A Nomiqon agent wallet funded with USDC on Solana

---

## Installation

### 1. Clone

```bash
git clone https://github.com/nomiqon/nomiqon-python-m2m-sdk.git
cd nomiqon-python-m2m-sdk
```

### 2. Virtual environment

```bash
python -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate         # Windows PowerShell
```

### 3. Install the SDK

```bash
pip install -e .                  # core SDK
pip install -e ".[crewai]"        # + CrewAI (required for multi_agent_crew_settlement.py)
pip install -e ".[dev]"           # + pytest / mypy / ruff
```

### 4. Configure credentials

```bash
cp .env.example .env
```

```env
NOMIQON_PROJECT_ID=proj_live_xxxxxxxxxxxx
NOMIQON_SECRET_KEY=sk_live_xxxxxxxxxxxx
```

| Variable | Description | Source |
|---|---|---|
| `NOMIQON_PROJECT_ID` | Public project identifier — safe to reference in logs | [Dashboard](https://app.nomiqon.com/dashboard) → Settings → Project ID |
| `NOMIQON_SECRET_KEY` | Secret bearer token — treat like a password, never log | [Dashboard](https://app.nomiqon.com/dashboard) → API Keys → New Secret Key |

Recipient wallet addresses are resolved dynamically at runtime — either passed as a CLI argument (`standalone_payment_worker.py`), embedded in each oracle provider's registry (`autonomous_oracle_agent.py`), or extracted from the oracle report by the settlement agent (`multi_agent_crew_settlement.py`).

---

## Running the Blueprints

```bash
# Single-shot settlement worker
python blueprints/standalone_payment_worker.py

# Continuous autonomous oracle agent (5 cycles by default)
python blueprints/autonomous_oracle_agent.py

# CrewAI multi-agent settlement pipeline (requires OPENAI_API_KEY)
python blueprints/multi_agent_crew_settlement.py
```

---

## Expected Runtime Output

Successful 5-cycle run of `autonomous_oracle_agent.py`:

```
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      ========================================================================
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      [AGENT_STARTUP] service=nomiqon.agent.oracle  cycles=5  amount=0.001000 USDC  recipient=7xKX...
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      [OPERATIONAL_INFO] collection_retries=3  payment_retries=2  timeout=15s
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      ========================================================================
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      [CYCLE_START] cycle=cycle-001  progress=1/5
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      [METRIC_COLLECTION] cycle=cycle-001  feed=pyth-network  status=polling
2026-05-24T12:00:00  nomiqon.agent.oracle  INFO      [METRIC_COLLECTION] cycle=cycle-001  source=pyth-sol-usd  asset=SOL  price_usd=182.450000  status=received
2026-05-24T12:00:01  nomiqon.agent.oracle  INFO      [SETTLEMENT_SUCCESS] cycle=cycle-001  tx=5xYzAbCd1234...  status=confirmed
2026-05-24T12:00:01  nomiqon.agent.oracle  INFO      [CYCLE_START] cycle=cycle-002  progress=2/5
...
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      ========================================================================
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [AGENT_SHUTDOWN] service=nomiqon.agent.oracle
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [SESSION_METRICS] cycles_total=5  settled=5  collection_failures=0  settlement_failures=0  total_usdc=0.005000
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [LEDGER_SUMMARY] 5 confirmed transaction(s):
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [LEDGER_ENTRY] tx=5xYzAbCd1234...  amount=0.001000 USDC  status=confirmed
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [LEDGER_ENTRY] tx=3qRsPqXy5678...  amount=0.001000 USDC  status=confirmed
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [LEDGER_ENTRY] tx=9mNkLwZa9012...  amount=0.001000 USDC  status=confirmed
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [LEDGER_ENTRY] tx=2bVcHdEf3456...  amount=0.001000 USDC  status=confirmed
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      [LEDGER_ENTRY] tx=7tUoIjKl7890...  amount=0.001000 USDC  status=confirmed
2026-05-24T12:00:05  nomiqon.agent.oracle  INFO      ========================================================================
```

---

## SDK Integration

### Install from PyPI

```bash
pip install nomiqon-sdk
```

### Single settlement call

```python
from nomiqon_sdk import NomiqonClient, PaymentRequest

with NomiqonClient(
    project_id="proj_live_xxxxxxxxxxxx",
    secret_key="sk_live_xxxxxxxxxxxx",
) as client:
    receipt = client.send_payment(
        PaymentRequest(
            recipient_wallet="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgHkv",
            amount=0.001,
            currency="USDC",
            memo="agent-task:001",
        )
    )
    print(receipt.transaction_signature)   # base-58 Solana tx signature
    print(receipt.status)                  # "confirmed"
```

### Settlement with retry

```python
receipt = client.send_payment_with_retry(request, max_attempts=3, backoff_factor=1.0)
```

### Nomiqon API contract

```
POST https://api.nomiqon.com/v1/transactions/send
Authorization: Bearer <NOMIQON_SECRET_KEY>
X-Project-ID: <NOMIQON_PROJECT_ID>
Content-Type: application/json

{
  "recipient_wallet": "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgHkv",
  "amount": 0.001,
  "currency": "USDC",
  "memo": "agent-task:001"
}
```

**Response:**

```json
{
  "transaction_signature": "5xYzAbCd1234FgHiJkLmNoPqRsTuVwXyZ...",
  "amount": 0.001,
  "currency": "USDC",
  "recipient_wallet": "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgHkv",
  "status": "confirmed"
}
```

---

## Exception Handling Reference

| Exception | HTTP trigger | Retried by `send_payment_with_retry` |
|---|---|---|
| `NomiqonAuthError` | 401 / 403 — invalid or expired API key | No — requires operator intervention |
| `NomiqonInsufficientFundsError` | 402 — wallet balance too low | No — requires wallet top-up |
| `NomiqonValidationError` | 422 — malformed payload | No — fix the request |
| `NomiqonRateLimitError` | 429 — rate limit exceeded | No — honour `exc.retry_after` |
| `NomiqonServerError` | 5xx — upstream fault | Yes — up to `max_attempts` |
| `NomiqonTimeoutError` | Connect / read / write timeout | Yes — up to `max_attempts` |
| `NomiqonConnectionError` | DNS / TCP / TLS failure | Yes — up to `max_attempts` |
| `NomiqonParseError` | 2xx but non-JSON body | No — indicates API contract change |

---

## Runtime Configuration

| Variable | Default | Blueprint |
|---|---|---|
| `AGENT_LOOP_ITERATIONS` | `5` | `autonomous_oracle_agent.py` |
| `TASK_RETRY_LIMIT` | `3` | `autonomous_oracle_agent.py` |
| `PAYMENT_RETRY_LIMIT` | `2` | `autonomous_oracle_agent.py` |
| `REQUEST_TIMEOUT` | `15` | all blueprints |

---

## Operational Security

- `NOMIQON_SECRET_KEY` must never appear in source control, CI logs, or container images. Load it from a secrets manager (AWS Secrets Manager, HashiCorp Vault, GCP Secret Manager) in any environment beyond local development.
- `NOMIQON_PROJECT_ID` is a non-secret identifier and may appear in logs, but must not be committed to public repositories alongside the secret key.
- Rotate `NOMIQON_SECRET_KEY` immediately if exposure is suspected. New keys are issued in seconds from the [Nomiqon Dashboard](https://app.nomiqon.com/dashboard).
- Configure a **per-transaction spending limit** on the agent wallet in the dashboard to bound autonomous expenditure.
- In containerised deployments, inject credentials via Kubernetes Secrets or AWS Lambda environment variables — not via committed `.env` files.
- The `py.typed` marker and Pydantic v2 validation ensure type checkers (mypy, pyright) can enforce correct API usage at build time, before any runtime cost is incurred.

---

## Adapting a Blueprint to Production

The data-collection function in `autonomous_oracle_agent.py` is the only application-specific boundary:

```python
def _collect_oracle_price_tick(cycle_id: str) -> CollectionResult:
    # Wire directly to Pyth Network, Switchboard, an LLM, or any signal feed
    tick = pyth_client.get_price_no_older_than("SOL/USD", age_sec=5)
    return CollectionResult(
        cycle_id=cycle_id,
        success=True,
        data=OracleDataPoint(source="pyth-mainnet", asset="SOL", price_usd=tick.price),
    )
```

The settlement pipeline — retry logic, payment dispatch, ledger accumulation, and structured reporting — requires no modification.

---

## Contributing

1. Fork the repository and create a feature branch: `git checkout -b feat/your-feature`.
2. Commit using [Conventional Commits](https://www.conventionalcommits.org/): `git commit -m "feat: ..."`.
3. Open a Pull Request with a description of the operational change and any relevant performance or security considerations.

---

## License

[MIT](LICENSE)

---

## Resources

- [Nomiqon API Documentation](https://docs.nomiqon.com)
- [Nomiqon Dashboard](https://app.nomiqon.com/dashboard)
- [Solana Developer Documentation](https://solana.com/developers)
- [Pyth Network Price Feeds](https://pyth.network)
- [httpx Documentation](https://www.python-httpx.org)
- [Solscan Transaction Explorer](https://solscan.io)
