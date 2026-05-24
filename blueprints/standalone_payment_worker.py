"""
Nomiqon SDK — Standalone Payment Worker
========================================
Single-shot settlement worker for autonomous M2M payment dispatch.

Initialises a ``NomiqonClient`` with the two-part Nomiqon credential system,
constructs a validated ``PaymentRequest`` targeting a dynamically specified
recipient wallet, and executes one USDC transfer on Solana via the Nomiqon API.

The recipient wallet is supplied at runtime as a positional CLI argument,
making this worker suitable for embedding in event-driven pipelines,
serverless functions, or orchestration systems that determine the payment
destination at dispatch time.

Environment
-----------
    NOMIQON_PROJECT_ID    required  — project identifier (proj_live_…)
    NOMIQON_SECRET_KEY    required  — secret bearer token (sk_live_…)

Usage
-----
    python blueprints/standalone_payment_worker.py <recipient_wallet>

    # Example:
    python blueprints/standalone_payment_worker.py 7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgHkv
"""

from __future__ import annotations

import logging
import os
import sys

from dotenv import load_dotenv

from nomiqon_sdk import NomiqonClient, PaymentRequest
from nomiqon_sdk.exceptions import (
    NomiqonAuthError,
    NomiqonError,
    NomiqonInsufficientFundsError,
    NomiqonRateLimitError,
    NomiqonValidationError,
)

# ---------------------------------------------------------------------------
# Service identity
# ---------------------------------------------------------------------------

_SERVICE = "nomiqon.worker.payment"
_PAYMENT_AMOUNT = 0.001
_PAYMENT_CURRENCY = "USDC"

# ---------------------------------------------------------------------------
# Structured logging — ISO-8601, service-qualified name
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

_PROJECT_ID = os.getenv("NOMIQON_PROJECT_ID", "").strip()
_SECRET_KEY = os.getenv("NOMIQON_SECRET_KEY", "").strip()

if not _PROJECT_ID or not _SECRET_KEY:
    log.critical(
        "[CONFIG_ERROR] Required credentials absent. "
        "Set NOMIQON_PROJECT_ID and NOMIQON_SECRET_KEY in .env."
    )
    sys.exit(1)

if len(sys.argv) < 2:
    log.critical(
        "[CONFIG_ERROR] Missing recipient wallet argument. "
        "Usage: python blueprints/standalone_payment_worker.py <recipient_wallet>"
    )
    sys.exit(1)

_RECIPIENT_WALLET = sys.argv[1].strip()


# ---------------------------------------------------------------------------
# Worker entrypoint
# ---------------------------------------------------------------------------


def initialize_settlement_worker() -> None:
    """
    Bootstrap and execute the standalone payment worker.

    Constructs a single ``PaymentRequest`` targeting the runtime-specified
    recipient wallet and dispatches it through ``NomiqonClient``.  Exits
    with a non-zero status code on any non-retryable failure so that
    orchestration layers (systemd, Kubernetes Job, AWS Lambda) can detect
    and surface the fault.
    """
    log.info(
        "[WORKER_INIT] service=%s  amount=%.6f %s  recipient=%s",
        _SERVICE, _PAYMENT_AMOUNT, _PAYMENT_CURRENCY, _RECIPIENT_WALLET,
    )

    request = PaymentRequest(
        recipient_wallet=_RECIPIENT_WALLET,
        amount=_PAYMENT_AMOUNT,
        currency=_PAYMENT_CURRENCY,
        memo="worker:standalone-settlement",
    )

    try:
        with NomiqonClient(project_id=_PROJECT_ID, secret_key=_SECRET_KEY) as client:
            receipt = client.send_payment(request)

    except NomiqonAuthError as exc:
        log.critical(
            "[AUTH_FAILURE] status=%d  message=%r  action=rotate_credentials",
            exc.status_code, exc.api_message,
        )
        sys.exit(1)

    except NomiqonInsufficientFundsError as exc:
        log.error(
            "[FUND_INSUFFICIENT] status=%d  message=%r  action=top_up_wallet",
            exc.status_code, exc.api_message,
        )
        sys.exit(1)

    except NomiqonValidationError as exc:
        log.error(
            "[PAYLOAD_REJECTED] status=%d  message=%r",
            exc.status_code, exc.api_message,
        )
        sys.exit(1)

    except NomiqonRateLimitError as exc:
        log.warning(
            "[RATE_LIMITED] retry_after=%s s",
            exc.retry_after if exc.retry_after is not None else "unspecified",
        )
        sys.exit(1)

    except NomiqonError as exc:
        log.error("[SETTLEMENT_FAILURE] error=%s", exc)
        sys.exit(1)

    log.info("━" * 64)
    log.info(
        "[SETTLEMENT_SUCCESS] transaction_signature=%s  amount=%.6f %s  status=%s",
        receipt.transaction_signature,
        receipt.amount,
        receipt.currency,
        receipt.status,
    )
    log.info(
        "[ON_CHAIN_AUDIT] recipient=%s  explorer=https://solscan.io/tx/%s",
        receipt.recipient_wallet,
        receipt.transaction_signature,
    )
    log.info("━" * 64)


if __name__ == "__main__":
    initialize_settlement_worker()
