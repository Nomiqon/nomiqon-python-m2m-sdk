"""
Nomiqon SDK — Pydantic data models
====================================
All data crossing the SDK boundary is validated through these models.

* ``PaymentRequest``  — validated input; constructed by the caller.
* ``PaymentReceipt``  — immutable output; constructed from the API response.
* ``OracleDataPoint`` — structured oracle tick model used by the oracle agent
  blueprint (not part of the payment API contract, but exported for convenience).
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# Solana address validation
# Base-58 alphabet excludes: 0 (zero), O (capital-o), I (capital-i), l (lower-L)
# Valid Solana addresses are 32–44 characters from this alphabet.
# ---------------------------------------------------------------------------

_BASE58_ALPHABET = r"[1-9A-HJ-NP-Za-km-z]"
_SOLANA_ADDRESS_RE = re.compile(rf"^{_BASE58_ALPHABET}{{32,44}}$")


def _is_valid_solana_address(value: str) -> bool:
    return bool(_SOLANA_ADDRESS_RE.match(value))


# ---------------------------------------------------------------------------
# PaymentRequest
# ---------------------------------------------------------------------------


class PaymentRequest(BaseModel):
    """
    Validated payment request.

    Construct this object before calling ``NomiqonClient.send_payment``.
    Pydantic will raise a ``ValidationError`` immediately if any field is
    invalid, preventing a wasted API round-trip.

    Parameters
    ----------
    recipient_wallet : str
        Base-58 Solana wallet address of the payment recipient (32–44 chars).
    amount : float
        Amount to transfer.  Must be > 0 and have at most 6 decimal places
        (USDC precision on Solana).
    currency : "USDC"
        Token symbol.  Only ``"USDC"`` is supported in the current API version.
    memo : str | None
        Optional on-chain memo string.  Maximum 32 characters.  Use this to
        embed a task ID or reference for audit trail purposes.

    Examples
    --------
    >>> req = PaymentRequest(
    ...     recipient_wallet="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgHkv",
    ...     amount=0.001,
    ...     currency="USDC",
    ...     memo="agent-task:001",
    ... )
    >>> req.to_api_payload()
    {'recipient_wallet': '7xKX...', 'amount': 0.001, 'currency': 'USDC', 'memo': 'agent-task:001'}
    """

    recipient_wallet: str = Field(
        ...,
        description="Base-58 Solana wallet address of the payment recipient.",
    )
    amount: float = Field(
        ...,
        gt=0,
        description="Payment amount. Must be > 0.",
    )
    currency: Literal["USDC"] = Field(
        default="USDC",
        description="Token symbol. Currently only USDC is supported.",
    )
    memo: str | None = Field(
        default=None,
        max_length=32,
        description="Optional on-chain memo (max 32 characters).",
    )

    # ------------------------------------------------------------------
    # Field validators
    # ------------------------------------------------------------------

    @field_validator("recipient_wallet")
    @classmethod
    def validate_solana_address(cls, value: str) -> str:
        value = value.strip()
        if not _is_valid_solana_address(value):
            raise ValueError(
                f"Invalid Solana wallet address: {value!r}. "
                "Expected 32–44 base-58 characters "
                "(alphabet excludes: 0, O, I, l)."
            )
        return value

    @field_validator("amount")
    @classmethod
    def validate_amount_precision(cls, value: float) -> float:
        # USDC on Solana has 6 decimal places (1 USDC = 1_000_000 micro-lamports).
        # Reject values with more than 6 dp to surface precision errors early.
        if round(value, 6) != round(value, 9):
            raise ValueError(
                f"Amount {value} has more than 6 decimal places. "
                "USDC on Solana supports at most 6 decimal places."
            )
        return value

    # ------------------------------------------------------------------
    # Serialisation helpers
    # ------------------------------------------------------------------

    def to_api_payload(self) -> dict[str, Any]:
        """
        Return the JSON-serialisable dict expected by the Nomiqon API.

        The ``memo`` key is omitted entirely when ``None`` (the API treats its
        absence and an empty string differently on some networks).
        """
        payload: dict[str, Any] = {
            "recipient_wallet": self.recipient_wallet,
            "amount": self.amount,
            "currency": self.currency,
        }
        if self.memo is not None:
            payload["memo"] = self.memo
        return payload


# ---------------------------------------------------------------------------
# PaymentReceipt
# ---------------------------------------------------------------------------


class PaymentReceipt(BaseModel):
    """
    Immutable record of a confirmed Nomiqon payment.

    Returned by ``NomiqonClient.send_payment`` on success.  All fields are
    sourced directly from the Nomiqon API response.

    Attributes
    ----------
    transaction_signature : str
        Base-58 Solana transaction signature.
        Verify on `Solscan <https://solscan.io>`_ or
        `SolanaFM <https://solana.fm>`_.
    amount : float
        Amount that was transferred.
    currency : str
        Token that was transferred (e.g. ``"USDC"``).
    recipient_wallet : str
        Recipient wallet address confirmed by the API.
    status : str
        Transaction status as reported by Nomiqon
        (``"confirmed"``, ``"finalized"``, or ``"pending"``).
    """

    transaction_signature: str
    amount: float
    currency: str
    recipient_wallet: str
    status: str

    model_config = {"frozen": True}


# ---------------------------------------------------------------------------
# OracleDataPoint  (used by examples/02_ai_oracle_m2m.py)
# ---------------------------------------------------------------------------


class OracleDataPoint(BaseModel):
    """
    A single price tick returned by a simulated on-chain oracle feed.

    In a production integration this would be populated from a real oracle
    (e.g. Pyth Network, Switchboard) or an external REST price feed.

    Attributes
    ----------
    source : str
        Identifier of the oracle feed (e.g. ``"pyth-sol-usd"``).
    asset : str
        Ticker symbol of the quoted asset (e.g. ``"SOL"``).
    price_usd : float
        Mid-price of the asset in USD at time of fetch.
    """

    source: str
    asset: str
    price_usd: float = Field(..., gt=0)

    model_config = {"frozen": True}
