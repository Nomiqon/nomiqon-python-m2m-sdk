"""
Nomiqon Python SDK
==================
Machine-to-Machine (M2M) micro-payments on Solana for autonomous AI Agents.

Quick start
-----------
Install::

    pip install nomiqon-sdk          # from PyPI (once published)
    pip install -e .                 # from source

Send a payment::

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

Handle errors::

    from nomiqon_sdk.exceptions import (
        NomiqonAuthError,
        NomiqonInsufficientFundsError,
        NomiqonRateLimitError,
        NomiqonError,
    )

    try:
        receipt = client.send_payment_with_retry(request, max_attempts=3)
    except NomiqonAuthError:
        print("Invalid credentials — check NOMIQON_PROJECT_ID and NOMIQON_SECRET_KEY.")
    except NomiqonInsufficientFundsError:
        print("Top up the agent wallet and retry.")
    except NomiqonError as exc:
        print(f"Payment failed: {exc}")
"""

from .client import NomiqonClient
from .exceptions import (
    NomiqonAPIError,
    NomiqonAuthError,
    NomiqonConnectionError,
    NomiqonError,
    NomiqonInsufficientFundsError,
    NomiqonParseError,
    NomiqonRateLimitError,
    NomiqonServerError,
    NomiqonTimeoutError,
    NomiqonValidationError,
)
from .models import OracleDataPoint, PaymentReceipt, PaymentRequest

__version__ = "0.1.0"
__author__ = "Nomiqon"
__license__ = "MIT"

__all__ = [
    # Client
    "NomiqonClient",
    # Models
    "PaymentRequest",
    "PaymentReceipt",
    "OracleDataPoint",
    # Exceptions — base
    "NomiqonError",
    "NomiqonAPIError",
    # Exceptions — HTTP
    "NomiqonAuthError",
    "NomiqonInsufficientFundsError",
    "NomiqonValidationError",
    "NomiqonRateLimitError",
    "NomiqonServerError",
    # Exceptions — transport
    "NomiqonTimeoutError",
    "NomiqonConnectionError",
    # Exceptions — parse
    "NomiqonParseError",
    # Metadata
    "__version__",
]
