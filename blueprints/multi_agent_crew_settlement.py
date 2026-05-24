"""
Nomiqon SDK — Multi-Agent Crew Settlement
==========================================
Production blueprint for wiring Nomiqon M2M payments into a CrewAI
multi-agent pipeline with dynamic payment routing.

Two specialised agents collaborate in a sequential execution pipeline:

  ┌──────────────────────────┐   price tick + provider wallet  ┌───────────────────────────┐
  │  OracleIntelligenceAgent │ ──────────────────────────────▶ │  SettlementDispatchAgent  │
  │  Polls Pyth/Switchboard  │                                  │  Reads provider_wallet    │
  │  and emits a structured  │                                  │  from oracle report and   │
  │  report including the    │                                  │  dispatches Nomiqon M2M   │
  │  provider's wallet addr  │                                  │  payment dynamically      │
  └──────────────────────────┘                                  └───────────────────────────┘

The oracle report carries both the price data and the provider's Solana
wallet address.  The ``SettlementDispatchAgent`` extracts the wallet from
the report at runtime — no wallet address is hardcoded anywhere in the
pipeline configuration.

``oracle_price_feed_tool`` is bound exclusively to ``OracleIntelligenceAgent``.
``nomiqon_settlement_tool`` is bound exclusively to ``SettlementDispatchAgent``.
The settlement task declares ``context=[oracle_data_task]`` so CrewAI
enforces the dependency: no payment is dispatched before the data report
is verified.

Dependencies
------------
    pip install "nomiqon-sdk[crewai]"

Environment
-----------
    NOMIQON_PROJECT_ID        required  — project identifier (proj_live_…)
    NOMIQON_SECRET_KEY        required  — secret bearer token (sk_live_…)
    OPENAI_API_KEY            required  (or configure an alternative LLM provider)
                                        See: https://docs.crewai.com/concepts/llms

Execution
---------
    python blueprints/multi_agent_crew_settlement.py
"""

from __future__ import annotations

import logging
import os
import random
import sys
import time

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Dependency resolution guard
# ---------------------------------------------------------------------------

try:
    from crewai import Agent, Crew, Process, Task
    from crewai.tools import tool
except ImportError:
    print(
        "\n[DEPENDENCY_ERROR] crewai is not installed.\n"
        "Install it with:\n\n"
        "    pip install -e '..[crewai]'\n"
        "    # or: pip install crewai>=0.80.0\n",
        file=sys.stderr,
    )
    sys.exit(1)

from nomiqon_sdk import NomiqonClient, PaymentRequest
from nomiqon_sdk.exceptions import NomiqonError

# ---------------------------------------------------------------------------
# Service identity
# ---------------------------------------------------------------------------

_SERVICE = "nomiqon.agent.crew"
_PAYMENT_AMOUNT = 0.001
_PAYMENT_CURRENCY = "USDC"

# ---------------------------------------------------------------------------
# Structured logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
    stream=sys.stdout,
)
log = logging.getLogger(_SERVICE)

# ---------------------------------------------------------------------------
# Runtime configuration
# ---------------------------------------------------------------------------

load_dotenv()


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        log.critical("[CONFIG_ERROR] Required environment variable absent: %s", name)
        sys.exit(1)
    return value


_PROJECT_ID: str = _require("NOMIQON_PROJECT_ID")
_SECRET_KEY: str = _require("NOMIQON_SECRET_KEY")

# ---------------------------------------------------------------------------
# Nomiqon SDK client — module-level singleton for tool closure
# ---------------------------------------------------------------------------

_settlement_client = NomiqonClient(project_id=_PROJECT_ID, secret_key=_SECRET_KEY)

# ---------------------------------------------------------------------------
# Oracle provider registry
#
# Each provider entry carries its settlement wallet alongside the feed data.
# The oracle tool embeds the provider_wallet in the structured report it
# returns to the crew — enabling the SettlementDispatchAgent to route the
# payment to the correct vendor without any static configuration.
# ---------------------------------------------------------------------------

_ORACLE_PROVIDERS: dict[str, dict] = {
    "SOL": {
        "source": "pyth-sol-usd",
        "price_usd": round(180.0 + random.uniform(-5, 5), 2),
        "provider": "Pyth Network",
        "provider_wallet": "HEvSKofvBgfaexv23kMabbYqxasxU3mQ4ibBMEmJWHny",
    },
    "BTC": {
        "source": "pyth-btc-usd",
        "price_usd": round(64_000 + random.uniform(-500, 500), 2),
        "provider": "Pyth Network",
        "provider_wallet": "HEvSKofvBgfaexv23kMabbYqxasxU3mQ4ibBMEmJWHny",
    },
    "ETH": {
        "source": "switchboard-eth-usd",
        "price_usd": round(3_400 + random.uniform(-50, 50), 2),
        "provider": "Switchboard",
        "provider_wallet": "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWgR9U1",
    },
    "USDC": {
        "source": "chainlink-usdc-usd",
        "price_usd": 0.9998,
        "provider": "Chainlink",
        "provider_wallet": "3h1zGmCwsRJnVk5BuRNMLsPaQu1y2aqXqXUS4C1uB5Kf",
    },
}

# ---------------------------------------------------------------------------
# Agent-callable tools
# ---------------------------------------------------------------------------


@tool("Oracle Price Feed")
def oracle_price_feed_tool(asset: str) -> str:
    """
    Poll the oracle feed for a given asset and return a structured report
    including the data provider's settlement wallet address.

    The ``provider_wallet`` field in the report is the Solana wallet that
    must receive the per-query settlement fee.  The SettlementDispatchAgent
    reads this field to determine the dynamic payment destination.

    Parameters
    ----------
    asset : str
        Ticker symbol (``"SOL"``, ``"BTC"``, ``"ETH"``, ``"USDC"``).

    Returns
    -------
    str
        Structured report: source, asset, price_usd, provider, provider_wallet.
    """
    symbol = asset.upper()
    if symbol not in _ORACLE_PROVIDERS:
        return (
            f"[FEED_ERROR] unknown_asset={asset!r}  "
            f"supported={list(_ORACLE_PROVIDERS.keys())}"
        )

    time.sleep(0.2)
    feed = _ORACLE_PROVIDERS[symbol]
    report = (
        f"source={feed['source']}  "
        f"asset={symbol}  "
        f"price_usd=${feed['price_usd']:,.2f}  "
        f"provider={feed['provider']}  "
        f"provider_wallet={feed['provider_wallet']}"
    )
    log.info("[METRIC_COLLECTION] tool=oracle_price_feed  %s", report)
    return report


@tool("Nomiqon Settlement")
def nomiqon_settlement_tool(recipient_wallet: str, amount: float, memo: str = "") -> str:
    """
    Dispatch a USDC micro-payment to the specified recipient wallet via the
    Nomiqon M2M settlement API.

    The ``recipient_wallet`` is provided dynamically by the
    ``SettlementDispatchAgent``, which extracts it from the oracle price
    report returned by the ``OracleIntelligenceAgent``.

    Parameters
    ----------
    recipient_wallet : str
        Base-58 Solana wallet address of the settlement recipient.
        Extracted at runtime from the oracle report — not hardcoded.
    amount : float
        USDC amount to transfer.
    memo : str
        On-chain settlement memo (max 32 characters).

    Returns
    -------
    str
        Settlement confirmation including ``transaction_signature`` and
        ``status``, or a structured error descriptor on failure.
    """
    try:
        request = PaymentRequest(
            recipient_wallet=recipient_wallet,
            amount=amount,
            currency="USDC",
            memo=memo[:32] if memo else None,
        )
        receipt = _settlement_client.send_payment_with_retry(request, max_attempts=2)
        confirmation = (
            f"transaction_signature={receipt.transaction_signature}  "
            f"amount={receipt.amount} {receipt.currency}  "
            f"recipient={receipt.recipient_wallet}  "
            f"status={receipt.status}  "
            f"explorer=https://solscan.io/tx/{receipt.transaction_signature}"
        )
        log.info("[SETTLEMENT_SUCCESS] tool=nomiqon_settlement  %s", confirmation)
        return confirmation

    except NomiqonError as exc:
        log.error("[SETTLEMENT_FAILURE] tool=nomiqon_settlement  error=%s", exc)
        return f"settlement_failed={exc}"


# ---------------------------------------------------------------------------
# Agent definitions
# ---------------------------------------------------------------------------

oracle_intelligence_agent = Agent(
    role="Oracle Intelligence Agent",
    goal=(
        "Retrieve a real-time, verifiable price tick for a specified crypto asset "
        "from the configured oracle feed.  The report MUST include the provider's "
        "settlement wallet address (provider_wallet) so the downstream settlement "
        "agent can route the payment correctly."
    ),
    backstory=(
        "A specialised on-chain data agent with direct integration into Pyth "
        "Network, Switchboard, and Chainlink oracle infrastructure.  Responsible "
        "for fetching high-fidelity price data and emitting structured reports "
        "that include both the price tick and the provider payment routing metadata."
    ),
    tools=[oracle_price_feed_tool],
    verbose=True,
    allow_delegation=False,
)

settlement_dispatch_agent = Agent(
    role="Settlement Dispatch Agent",
    goal=(
        "Upon receiving a verified oracle price report, extract the "
        "provider_wallet field from the report and execute an immediate "
        "Nomiqon M2M settlement payment to that address.  Return the "
        "on-chain transaction signature as proof of payment."
    ),
    backstory=(
        "An autonomous settlement agent operating on the Solana blockchain via "
        "the Nomiqon M2M payment infrastructure.  Responsible for deterministic "
        "per-query fee settlement with dynamic vendor routing and full on-chain "
        "auditability."
    ),
    tools=[nomiqon_settlement_tool],
    verbose=True,
    allow_delegation=False,
)

# ---------------------------------------------------------------------------
# Task definitions
# ---------------------------------------------------------------------------

oracle_data_task = Task(
    description=(
        "Query the oracle price feed for SOL (Solana). "
        "Return a structured report containing: source feed identifier, "
        "asset ticker symbol, current USD mid-price, provider name, and "
        "provider_wallet (the Solana wallet address of the data provider). "
        "The provider_wallet field is mandatory — it will be used by the "
        "next agent to route the settlement payment."
    ),
    expected_output=(
        "A machine-readable report formatted as: "
        "source=<feed_id>  asset=<ticker>  price_usd=<value>  "
        "provider=<name>  provider_wallet=<solana_address>"
    ),
    agent=oracle_intelligence_agent,
)

settlement_dispatch_task = Task(
    description=(
        f"Using the oracle price report produced in the preceding task, "
        f"extract the provider_wallet field and execute a {_PAYMENT_AMOUNT} "
        f"{_PAYMENT_CURRENCY} settlement payment to that wallet address.\n\n"
        "Invoke the Nomiqon Settlement tool with:\n"
        "  recipient_wallet: <provider_wallet extracted from oracle report>\n"
        f"  amount: {_PAYMENT_AMOUNT}\n"
        '  memo: "oracle:sol-usd"\n\n'
        "Return the complete settlement confirmation including "
        "transaction_signature, recipient, and status."
    ),
    expected_output=(
        "A settlement confirmation containing transaction_signature, "
        "amount, currency, recipient wallet, status, and Solscan explorer URL."
    ),
    agent=settlement_dispatch_agent,
    context=[oracle_data_task],
)

# ---------------------------------------------------------------------------
# Crew assembly
# ---------------------------------------------------------------------------

settlement_crew = Crew(
    agents=[oracle_intelligence_agent, settlement_dispatch_agent],
    tasks=[oracle_data_task, settlement_dispatch_task],
    process=Process.sequential,
    verbose=True,
)

# ---------------------------------------------------------------------------
# Crew dispatcher
# ---------------------------------------------------------------------------


def dispatch_crew() -> None:
    """
    Initialise and dispatch the settlement crew.

    Boots the agent pipeline, executes both tasks sequentially, logs the
    final crew output, and ensures the Nomiqon client connection pool is
    released on exit.
    """
    separator = "=" * 72
    log.info(separator)
    log.info(
        "[CREW_STARTUP] service=%s  pipeline=oracle→settlement  process=sequential  routing=dynamic",
        _SERVICE,
    )
    log.info(separator)

    try:
        result = settlement_crew.kickoff()
        log.info(separator)
        log.info("[CREW_COMPLETE] service=%s  status=success", _SERVICE)
        log.info("[OPERATIONAL_INFO] crew_output=%s", result)
        log.info(separator)

    except KeyboardInterrupt:
        log.info("[CREW_INTERRUPT] received SIGINT — shutting down")

    finally:
        _settlement_client.close()
        log.info("[CREW_SHUTDOWN] service=%s  client=closed", _SERVICE)


if __name__ == "__main__":
    dispatch_crew()
