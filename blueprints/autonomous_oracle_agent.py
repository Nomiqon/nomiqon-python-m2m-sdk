"""
Nomiqon SDK — Autonomous Oracle Agent
=======================================
Continuous execution agent that collects on-chain price data from multiple
oracle providers and dynamically routes 0.001 USDC settlement payments to
each provider's registered wallet address at runtime.

Each oracle feed entry carries its own ``provider_wallet`` — the settlement
destination for that specific data provider.  The agent resolves the correct
recipient address at the moment the collection succeeds, enabling true
multi-vendor autonomous spending without any hardcoded wallet references.

The agent operates a configurable work loop:
  1. Executes a data collection cycle, selecting a provider at random.
  2. On successful collection, reads the provider's registered wallet from
     the collection result and dispatches a Nomiqon M2M settlement payment.
  3. Accumulates a per-provider payment ledger for the full session.
  4. Emits a structured settlement report on loop termination.

The data collection layer is intentionally decoupled from the settlement
layer.  Swap ``_collect_oracle_price_tick`` with any upstream data source —
Pyth Network price accounts, Switchboard aggregators, LLM inference
endpoints, or proprietary signal feeds — without altering the settlement
pipeline.

Environment
-----------
    NOMIQON_PROJECT_ID        required  — project identifier (proj_live_…)
    NOMIQON_SECRET_KEY        required  — secret bearer token (sk_live_…)
    AGENT_LOOP_ITERATIONS     optional  default=5
    TASK_RETRY_LIMIT          optional  default=3
    PAYMENT_RETRY_LIMIT       optional  default=2
    REQUEST_TIMEOUT           optional  default=15

Execution
---------
    python blueprints/autonomous_oracle_agent.py
"""

from __future__ import annotations

import logging
import os
import random
import sys
import time
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv

from nomiqon_sdk import NomiqonClient, OracleDataPoint, PaymentRequest
from nomiqon_sdk.models import PaymentReceipt
from nomiqon_sdk.exceptions import (
    NomiqonAuthError,
    NomiqonError,
    NomiqonInsufficientFundsError,
    NomiqonRateLimitError,
)

# ---------------------------------------------------------------------------
# Service identity
# ---------------------------------------------------------------------------

_SERVICE = "nomiqon.agent.oracle"
_PAYMENT_AMOUNT: float = 0.001
_PAYMENT_CURRENCY: str = "USDC"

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
        log.critical("[CONFIG_ERROR] Missing required environment variable: %s", name)
        sys.exit(1)
    return value


def _optional(name: str, default: str) -> str:
    return os.getenv(name, default).strip() or default


_PROJECT_ID: str = _require("NOMIQON_PROJECT_ID")
_SECRET_KEY: str = _require("NOMIQON_SECRET_KEY")

AGENT_LOOP_ITERATIONS: int = int(_optional("AGENT_LOOP_ITERATIONS", "5"))
TASK_RETRY_LIMIT: int = int(_optional("TASK_RETRY_LIMIT", "3"))
PAYMENT_MAX_ATTEMPTS: int = int(_optional("PAYMENT_RETRY_LIMIT", "2"))
REQUEST_TIMEOUT: float = float(_optional("REQUEST_TIMEOUT", "15"))


# ---------------------------------------------------------------------------
# Oracle feed registry
#
# Each entry declares:
#   source          — feed identifier for the on-chain memo
#   asset           — quoted asset ticker
#   price_usd       — mid-price (replace with live RPC read in production)
#   provider        — human-readable provider name
#   provider_wallet — Solana wallet to receive the per-query settlement fee
#
# The agent resolves the payment destination dynamically from the collection
# result, enabling routing to different vendor wallets within a single loop.
# ---------------------------------------------------------------------------

_ORACLE_FEEDS: list[dict[str, Any]] = [
    {
        "source": "pyth-sol-usd",
        "asset": "SOL",
        "price_usd": 182.45,
        "provider": "Pyth Network",
        "provider_wallet": "HEvSKofvBgfaexv23kMabbYqxasxU3mQ4ibBMEmJWHny",
    },
    {
        "source": "pyth-btc-usd",
        "asset": "BTC",
        "price_usd": 64_123.77,
        "provider": "Pyth Network",
        "provider_wallet": "HEvSKofvBgfaexv23kMabbYqxasxU3mQ4ibBMEmJWHny",
    },
    {
        "source": "switchboard-eth-usd",
        "asset": "ETH",
        "price_usd": 3_412.09,
        "provider": "Switchboard",
        "provider_wallet": "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWgR9U1",
    },
    {
        "source": "chainlink-usdc-usd",
        "asset": "USDC",
        "price_usd": 0.9998,
        "provider": "Chainlink",
        "provider_wallet": "3h1zGmCwsRJnVk5BuRNMLsPaQu1y2aqXqXUS4C1uB5Kf",
    },
]


@dataclass
class CollectionResult:
    cycle_id: str
    success: bool
    data: OracleDataPoint | None = None
    provider: str | None = None
    provider_wallet: str | None = None
    error: str | None = None


def _collect_oracle_price_tick(cycle_id: str) -> CollectionResult:
    """
    Collect one price tick from the oracle feed registry.

    Selects a provider at random, simulating a real-world multi-source
    aggregation strategy.  The ``provider_wallet`` field of the returned
    result carries the correct settlement destination for that specific
    provider, which the payment loop uses as the dynamic recipient address.

    A 15 % transient failure rate models real-world RPC degradation and
    exercises the retry path in ``_execute_collection_cycle``.
    """
    log.info("[METRIC_COLLECTION] cycle=%s  feed=pyth-network  status=polling", cycle_id)
    time.sleep(0.3)

    if random.random() < 0.15:
        return CollectionResult(
            cycle_id=cycle_id,
            success=False,
            error="upstream_rpc_timeout",
        )

    raw = random.choice(_ORACLE_FEEDS)
    tick = OracleDataPoint(
        source=raw["source"],
        asset=raw["asset"],
        price_usd=raw["price_usd"],
    )
    log.info(
        "[METRIC_COLLECTION] cycle=%s  source=%s  asset=%s  price_usd=%.6f  provider=%s  status=received",
        cycle_id, tick.source, tick.asset, tick.price_usd, raw["provider"],
    )
    return CollectionResult(
        cycle_id=cycle_id,
        success=True,
        data=tick,
        provider=raw["provider"],
        provider_wallet=raw["provider_wallet"],
    )


def _execute_collection_cycle(cycle_id: str) -> CollectionResult:
    """
    Execute a data collection cycle with linear back-off retry.

    Retry schedule: 0.5 s × attempt_number.
    """
    for attempt in range(1, TASK_RETRY_LIMIT + 1):
        result = _collect_oracle_price_tick(cycle_id)
        if result.success:
            return result
        log.warning(
            "[COLLECTION_RETRY] cycle=%s  attempt=%d/%d  reason=%s",
            cycle_id, attempt, TASK_RETRY_LIMIT, result.error,
        )
        if attempt < TASK_RETRY_LIMIT:
            time.sleep(0.5 * attempt)

    return CollectionResult(
        cycle_id=cycle_id,
        success=False,
        error=f"collection_exhausted_after_{TASK_RETRY_LIMIT}_attempts",
    )


# ---------------------------------------------------------------------------
# Agent execution loop
# ---------------------------------------------------------------------------


def execute_agent_loop() -> None:
    """
    Run the autonomous oracle agent for the configured number of cycles.

    Execution sequence per cycle:
      1. Collect a price tick from the oracle feed registry (with retry).
      2. Extract the provider wallet from the collection result — this is
         the dynamic payment recipient resolved at runtime.
      3. Dispatch a Nomiqon M2M settlement payment to that provider wallet
         (with retry on transient network faults).
      4. Record the ``PaymentReceipt`` in the session ledger.

    On ``NomiqonAuthError`` or ``NomiqonInsufficientFundsError`` the agent
    terminates immediately — these faults require operator intervention and
    will not resolve through retries.

    On ``NomiqonRateLimitError`` the agent honours the ``Retry-After``
    header and continues.
    """
    separator = "=" * 72
    log.info(separator)
    log.info(
        "[AGENT_STARTUP] service=%s  cycles=%d  amount=%.6f %s  routing=dynamic",
        _SERVICE, AGENT_LOOP_ITERATIONS, _PAYMENT_AMOUNT, _PAYMENT_CURRENCY,
    )
    log.info(
        "[OPERATIONAL_INFO] collection_retries=%d  payment_retries=%d  timeout=%.0fs",
        TASK_RETRY_LIMIT, PAYMENT_MAX_ATTEMPTS, REQUEST_TIMEOUT,
    )
    log.info(separator)

    receipts: list[PaymentReceipt] = []
    failed_collections: list[str] = []
    failed_settlements: list[str] = []

    try:
        with NomiqonClient(
            project_id=_PROJECT_ID,
            secret_key=_SECRET_KEY,
            timeout=REQUEST_TIMEOUT,
        ) as client:
            for i in range(1, AGENT_LOOP_ITERATIONS + 1):
                cycle_id = f"cycle-{i:03d}"
                log.info(
                    "[CYCLE_START] cycle=%s  progress=%d/%d",
                    cycle_id, i, AGENT_LOOP_ITERATIONS,
                )

                result = _execute_collection_cycle(cycle_id)

                if not result.success:
                    log.error(
                        "[COLLECTION_FAILED] cycle=%s  reason=%s  action=skip_settlement",
                        cycle_id, result.error,
                    )
                    failed_collections.append(cycle_id)
                    continue

                # Dynamic wallet routing — recipient resolved from collection result
                assert result.provider_wallet is not None
                log.info(
                    "[PAYMENT_ROUTING] cycle=%s  provider=%s  recipient=%s",
                    cycle_id, result.provider, result.provider_wallet,
                )

                request = PaymentRequest(
                    recipient_wallet=result.provider_wallet,
                    amount=_PAYMENT_AMOUNT,
                    currency=_PAYMENT_CURRENCY,
                    memo=f"oracle:{cycle_id}",
                )

                try:
                    receipt = client.send_payment_with_retry(
                        request, max_attempts=PAYMENT_MAX_ATTEMPTS
                    )
                    receipts.append(receipt)
                    log.info(
                        "[SETTLEMENT_SUCCESS] cycle=%s  provider=%s  tx=%s  status=%s",
                        cycle_id, result.provider, receipt.transaction_signature, receipt.status,
                    )

                except NomiqonAuthError as exc:
                    log.critical(
                        "[AUTH_FAILURE] status=%d  message=%r  action=terminate",
                        exc.status_code, exc.api_message,
                    )
                    sys.exit(1)

                except NomiqonInsufficientFundsError as exc:
                    log.critical(
                        "[FUND_INSUFFICIENT] status=%d  message=%r  action=terminate",
                        exc.status_code, exc.api_message,
                    )
                    sys.exit(1)

                except NomiqonRateLimitError as exc:
                    wait = exc.retry_after or 60
                    log.warning(
                        "[RATE_LIMITED] cycle=%s  retry_after=%d s  action=backoff_continue",
                        cycle_id, wait,
                    )
                    time.sleep(wait)
                    failed_settlements.append(cycle_id)

                except NomiqonError as exc:
                    log.error(
                        "[SETTLEMENT_FAILURE] cycle=%s  error=%s",
                        cycle_id, exc,
                    )
                    failed_settlements.append(cycle_id)

    except KeyboardInterrupt:
        log.info("[AGENT_INTERRUPT] received SIGINT — draining and shutting down")

    # ------------------------------------------------------------------
    # Session settlement report
    # ------------------------------------------------------------------
    total_paid = sum(r.amount for r in receipts)
    log.info(separator)
    log.info("[AGENT_SHUTDOWN] service=%s", _SERVICE)
    log.info(
        "[SESSION_METRICS] cycles_total=%d  settled=%d  collection_failures=%d  settlement_failures=%d  total_usdc=%.6f",
        AGENT_LOOP_ITERATIONS, len(receipts),
        len(failed_collections), len(failed_settlements), total_paid,
    )
    if receipts:
        log.info("[LEDGER_SUMMARY] %d confirmed transaction(s):", len(receipts))
        for r in receipts:
            log.info(
                "[LEDGER_ENTRY] tx=%s  recipient=%s  amount=%.6f %s  status=%s",
                r.transaction_signature, r.recipient_wallet, r.amount, r.currency, r.status,
            )
    log.info(separator)


if __name__ == "__main__":
    execute_agent_loop()
