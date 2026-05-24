"""
Nomiqon SDK — exception hierarchy
==================================
Every exception raised by this SDK inherits from ``NomiqonError``, so callers
can choose between fine-grained handling and a single broad catch:

Fine-grained::

    try:
        receipt = client.send_payment(request)
    except NomiqonAuthError:
        logger.critical("Invalid API key — rotate immediately.")
    except NomiqonInsufficientFundsError:
        logger.error("Top up the agent wallet and retry.")
    except NomiqonRateLimitError as exc:
        time.sleep(exc.retry_after or 60)
    except NomiqonTimeoutError:
        # handled by send_payment_with_retry automatically
        ...

Broad catch::

    try:
        receipt = client.send_payment(request)
    except NomiqonError as exc:
        logger.error("Payment failed: %s", exc)
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------


class NomiqonError(Exception):
    """Base class for all exceptions raised by the Nomiqon SDK."""


# ---------------------------------------------------------------------------
# API / HTTP errors  (server returned a non-2xx response)
# ---------------------------------------------------------------------------


class NomiqonAPIError(NomiqonError):
    """
    Raised when the Nomiqon API returns a non-2xx HTTP response.

    Attributes
    ----------
    status_code : int
        HTTP status code returned by the server.
    api_message : str
        Human-readable error description extracted from the response body.
        Falls back to the raw body text or ``"HTTP <status>"`` if the body
        is not valid JSON.
    """

    def __init__(self, status_code: int, api_message: str) -> None:
        self.status_code = status_code
        self.api_message = api_message
        super().__init__(f"HTTP {status_code}: {api_message}")


class NomiqonAuthError(NomiqonAPIError):
    """
    Raised on **401 Unauthorized** or **403 Forbidden**.

    Indicates that ``NOMIQON_SECRET_KEY`` or ``NOMIQON_PROJECT_ID`` is missing, malformed, expired,
    or lacks permission to send payments.  Rotate the key in the dashboard
    and update your environment variable.
    """


class NomiqonInsufficientFundsError(NomiqonAPIError):
    """
    Raised on **402 Payment Required**.

    The agent wallet does not hold enough USDC to cover the requested amount
    plus network fees.  Top up the wallet via the Nomiqon dashboard before
    retrying.
    """


class NomiqonValidationError(NomiqonAPIError):
    """
    Raised on **422 Unprocessable Entity**.

    The request payload was structurally valid JSON but failed server-side
    business-rule validation (e.g. unsupported currency, amount below minimum,
    or blacklisted recipient address).  Inspect ``api_message`` for details.
    """


class NomiqonRateLimitError(NomiqonAPIError):
    """
    Raised on **429 Too Many Requests**.

    Attributes
    ----------
    retry_after : int | None
        Seconds to wait before retrying, parsed from the ``Retry-After``
        response header.  ``None`` if the header was absent.
    """

    def __init__(
        self,
        status_code: int,
        api_message: str,
        retry_after: int | None = None,
    ) -> None:
        self.retry_after = retry_after
        super().__init__(status_code, api_message)

    def __str__(self) -> str:
        base = super().__str__()
        if self.retry_after is not None:
            return f"{base} (retry after {self.retry_after} s)"
        return base


class NomiqonServerError(NomiqonAPIError):
    """
    Raised on **5xx Server Error** responses from the Nomiqon API.

    These are transient by nature and are retried automatically by
    ``NomiqonClient.send_payment_with_retry``.
    """


# ---------------------------------------------------------------------------
# Transport / network errors  (request never reached the server)
# ---------------------------------------------------------------------------


class NomiqonTimeoutError(NomiqonError):
    """
    Raised when an HTTP request to the Nomiqon API times out.

    This includes connect timeout, read timeout, write timeout, and
    connection-pool timeout.  Retried automatically by
    ``send_payment_with_retry``.
    """


class NomiqonConnectionError(NomiqonError):
    """
    Raised when the SDK cannot establish or maintain a connection to the
    Nomiqon API (DNS failure, TCP refused, SSL handshake error, etc.).

    Retried automatically by ``send_payment_with_retry``.
    """


# ---------------------------------------------------------------------------
# Parse error  (server returned 2xx but body was not usable JSON)
# ---------------------------------------------------------------------------


class NomiqonParseError(NomiqonError):
    """
    Raised when the Nomiqon API returns a 2xx response whose body cannot be
    decoded as JSON, or whose JSON object is missing required fields.

    This generally indicates an API contract change or a proxy interception.
    Not retried — file a bug report if this occurs in production.
    """
