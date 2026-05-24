"""
Nomiqon SDK — NomiqonClient
============================
Primary interface to the Nomiqon M2M payment API.

Nomiqon uses a two-part credential system modelled after enterprise B2B SaaS
platforms (Stripe, Supabase, Resend):

* ``project_id``  — public organisational identifier (``proj_live_…``).
  Included in every request as the ``X-Project-ID`` header.
* ``secret_key``  — secure bearer token (``sk_live_…``).
  Signs every request via ``Authorization: Bearer <secret_key>``.

Typical usage (context manager — recommended)::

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
        print(receipt.transaction_signature)

Usage without context manager::

    client = NomiqonClient(
        project_id="proj_live_xxxxxxxxxxxx",
        secret_key="sk_live_xxxxxxxxxxxx",
    )
    try:
        receipt = client.send_payment_with_retry(request, max_attempts=3)
    finally:
        client.close()
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import httpx

from .exceptions import (
    NomiqonAPIError,
    NomiqonAuthError,
    NomiqonConnectionError,
    NomiqonInsufficientFundsError,
    NomiqonParseError,
    NomiqonRateLimitError,
    NomiqonServerError,
    NomiqonTimeoutError,
    NomiqonValidationError,
)
from .models import PaymentReceipt, PaymentRequest

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DEFAULT_BASE_URL = "https://api.nomiqon.com/v1"
_DEFAULT_TIMEOUT = 15.0
_DEFAULT_MAX_RETRIES = 3
_DEFAULT_BACKOFF_FACTOR = 1.0

# HTTP status code → typed exception class
_HTTP_STATUS_TO_EXC: dict[int, type[NomiqonAPIError]] = {
    401: NomiqonAuthError,
    403: NomiqonAuthError,
    402: NomiqonInsufficientFundsError,
    422: NomiqonValidationError,
    429: NomiqonRateLimitError,
}

# Exception types that are safe to retry (transient failures)
_RETRYABLE_EXCEPTIONS = (
    NomiqonTimeoutError,
    NomiqonConnectionError,
    NomiqonServerError,
)


# ---------------------------------------------------------------------------
# NomiqonClient
# ---------------------------------------------------------------------------


class NomiqonClient:
    """
    Synchronous HTTP client for the Nomiqon M2M payment API.

    Manages connection pooling via a single ``httpx.Client`` instance for the
    lifetime of the object.  Always use as a context manager or call
    ``close()`` explicitly to release the underlying connection pool.

    Nomiqon uses a two-part credential model:

    * ``project_id`` identifies your organisation / project.  Sent as the
      ``X-Project-ID`` request header.  Treat it as a non-secret identifier
      analogous to a Stripe publishable key or a Supabase project URL.
    * ``secret_key`` authenticates and authorises the request.  Sent as the
      ``Authorization: Bearer`` token.  Treat it as a secret — load from
      an environment variable or secrets manager, never hard-code.

    Parameters
    ----------
    project_id : str
        Your Nomiqon project identifier (``proj_live_…`` / ``proj_test_…``).
        Generate one at https://app.nomiqon.com/dashboard → Settings.
    secret_key : str
        Your Nomiqon secret key (``sk_live_…`` / ``sk_test_…``).
        Generate one at https://app.nomiqon.com/dashboard → API Keys.
    base_url : str
        API base URL.  Override for staging or self-hosted deployments.
        Default: ``"https://api.nomiqon.com/v1"``.
    timeout : float
        Default request timeout in seconds applied to every API call.
        Default: ``15.0``.
    """

    def __init__(
        self,
        project_id: str,
        secret_key: str,
        base_url: str = _DEFAULT_BASE_URL,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        if not project_id or not project_id.strip():
            raise ValueError(
                "project_id must be a non-empty string (e.g. 'proj_live_...'). "
                "Obtain one at https://app.nomiqon.com/dashboard → Settings."
            )
        if not secret_key or not secret_key.strip():
            raise ValueError(
                "secret_key must be a non-empty string (e.g. 'sk_live_...'). "
                "Obtain one at https://app.nomiqon.com/dashboard → API Keys."
            )
        self._project_id: str = project_id.strip()
        self._secret_key: str = secret_key.strip()
        self._base_url: str = base_url.rstrip("/")
        self._timeout: float = timeout
        self._http: httpx.Client | None = None

    # ------------------------------------------------------------------
    # Context-manager protocol
    # ------------------------------------------------------------------

    def __enter__(self) -> NomiqonClient:
        self._http = httpx.Client(timeout=self._timeout)
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        """Release the underlying HTTP connection pool."""
        if self._http is not None:
            self._http.close()
            self._http = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def _client(self) -> httpx.Client:
        """Return the active ``httpx.Client``, creating one lazily if needed."""
        if self._http is None:
            self._http = httpx.Client(timeout=self._timeout)
        return self._http

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._secret_key}",
            "X-Project-ID": self._project_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _extract_api_error_message(self, response: httpx.Response) -> str:
        """
        Pull a readable message from a non-2xx response body.

        Tries to parse JSON first (looking for ``"error"`` or ``"message"``
        keys), then falls back to raw text, then to ``"HTTP <status>"``.
        Never raises.
        """
        try:
            body: dict[str, Any] = response.json()
            return str(body.get("error") or body.get("message") or body)
        except (json.JSONDecodeError, ValueError):
            return response.text.strip() or f"HTTP {response.status_code}"

    def _raise_for_status(self, response: httpx.Response) -> None:
        """
        Map a non-2xx HTTP response to the appropriate typed SDK exception.

        Called unconditionally after every API response; returns silently for
        2xx responses.

        Raises
        ------
        NomiqonAuthError
            401 / 403
        NomiqonInsufficientFundsError
            402
        NomiqonValidationError
            422
        NomiqonRateLimitError
            429  (populates ``retry_after`` from the ``Retry-After`` header)
        NomiqonServerError
            5xx
        NomiqonAPIError
            Any other non-2xx status not covered above
        """
        if not response.is_error:
            return

        status = response.status_code
        api_message = self._extract_api_error_message(response)

        log.error(
            "Nomiqon API error  status=%d  message=%r  url=%s",
            status, api_message, str(response.url),
        )

        if status == 429:
            raw_retry = response.headers.get("Retry-After", "")
            retry_after = int(raw_retry) if raw_retry.isdigit() else None
            raise NomiqonRateLimitError(status, api_message, retry_after=retry_after)

        exc_class = _HTTP_STATUS_TO_EXC.get(status)
        if exc_class is not None:
            raise exc_class(status, api_message)

        if status >= 500:
            raise NomiqonServerError(status, api_message)

        raise NomiqonAPIError(status, api_message)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def send_payment(self, request: PaymentRequest) -> PaymentReceipt:
        """
        Send a single M2M micro-payment to the Nomiqon API.

        Makes exactly one HTTP call.  Use ``send_payment_with_retry`` for
        automatic retry on transient failures.

        Parameters
        ----------
        request : PaymentRequest
            A validated ``PaymentRequest`` object.  Pydantic validates all
            fields at construction time, so by the time this method is called
            the payload is guaranteed to be well-formed.

        Returns
        -------
        PaymentReceipt
            Confirmed payment receipt containing ``transaction_signature``,
            ``amount``, ``currency``, ``recipient_wallet``, and ``status``.

        Raises
        ------
        NomiqonAuthError
            Invalid or expired credentials (HTTP 401 / 403).
        NomiqonInsufficientFundsError
            Agent wallet has insufficient USDC balance (HTTP 402).
        NomiqonValidationError
            Malformed request rejected by the server (HTTP 422).
        NomiqonRateLimitError
            Request rate limit exceeded (HTTP 429).
            Check ``exc.retry_after`` for the suggested wait time.
        NomiqonServerError
            Nomiqon server-side error (HTTP 5xx).
        NomiqonTimeoutError
            Request timed out before a response was received.
        NomiqonConnectionError
            Could not establish a connection to the Nomiqon API.
        NomiqonParseError
            Server returned 2xx but body was not valid JSON or was missing
            required fields.
        """
        endpoint = f"{self._base_url}/transactions/send"
        payload = request.to_api_payload()

        log.info(
            "Sending payment  amount=%.6f %s  recipient=%s  memo=%s",
            request.amount,
            request.currency,
            request.recipient_wallet,
            request.memo,
        )
        log.debug("POST %s  payload=%s", endpoint, payload)

        # ---- HTTP call --------------------------------------------------
        try:
            response = self._client.post(
                endpoint,
                json=payload,
                headers=self._headers,
            )
        except httpx.TimeoutException as exc:
            log.error(
                "Request timed out after %.0f s  url=%s  error=%s",
                self._timeout, endpoint, exc,
            )
            raise NomiqonTimeoutError(
                f"Nomiqon API request timed out after {self._timeout:.0f} s: {exc}"
            ) from exc
        except httpx.ConnectError as exc:
            log.error("Connection to Nomiqon API failed  url=%s  error=%s", endpoint, exc)
            raise NomiqonConnectionError(
                f"Could not connect to Nomiqon API at {endpoint}: {exc}"
            ) from exc
        except httpx.RequestError as exc:
            log.error(
                "Transport-level error during request  url=%s  error=%s", endpoint, exc
            )
            raise NomiqonConnectionError(
                f"Transport error while calling Nomiqon API: {exc}"
            ) from exc

        # ---- HTTP-level error handling ----------------------------------
        self._raise_for_status(response)  # raises typed exception on non-2xx

        # ---- Parse success response -------------------------------------
        try:
            data: dict[str, Any] = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            log.error(
                "Non-JSON 2xx response  status=%d  raw=%r  error=%s",
                response.status_code, response.text, exc,
            )
            raise NomiqonParseError(
                f"Expected JSON from {endpoint}, received: {response.text!r}"
            ) from exc

        # Normalise field name: API may return either key during rollout
        transaction_signature: str = (
            data.get("transaction_signature")
            or data.get("transaction_id")
            or "unknown"
        )
        status: str = data.get("status", "unknown")

        log.info(
            "Payment confirmed  transaction_signature=%s  status=%s",
            transaction_signature, status,
        )

        return PaymentReceipt(
            transaction_signature=transaction_signature,
            amount=float(data.get("amount", request.amount)),
            currency=str(data.get("currency", request.currency)),
            recipient_wallet=str(data.get("recipient_wallet", request.recipient_wallet)),
            status=status,
        )

    def send_payment_with_retry(
        self,
        request: PaymentRequest,
        max_attempts: int = _DEFAULT_MAX_RETRIES,
        backoff_factor: float = _DEFAULT_BACKOFF_FACTOR,
    ) -> PaymentReceipt:
        """
        Send a payment with automatic retry on transient failures.

        **Retried exceptions** (linear back-off applied):
        ``NomiqonTimeoutError``, ``NomiqonConnectionError``, ``NomiqonServerError``.

        **Non-retried exceptions** (propagate immediately):
        ``NomiqonAuthError``, ``NomiqonInsufficientFundsError``,
        ``NomiqonValidationError``, ``NomiqonRateLimitError``,
        ``NomiqonParseError``.

        Parameters
        ----------
        request : PaymentRequest
            Payment to send.
        max_attempts : int
            Total number of attempts (including the first).  Default: ``3``.
        backoff_factor : float
            Multiplied by the attempt number to compute the sleep duration
            between retries.  Default ``1.0`` → sleeps 1 s, 2 s, 3 s, …

        Returns
        -------
        PaymentReceipt
            On the first successful attempt.

        Raises
        ------
        The last retryable exception if all attempts are exhausted.
        Any non-retryable ``NomiqonError`` on the first failure.
        """
        last_exc: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                return self.send_payment(request)
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < max_attempts:
                    wait = backoff_factor * attempt
                    log.warning(
                        "Payment attempt %d/%d failed (%s) — retrying in %.1f s: %s",
                        attempt, max_attempts, type(exc).__name__, wait, exc,
                    )
                    time.sleep(wait)
                else:
                    log.error(
                        "All %d payment attempts exhausted. Last error: %s",
                        max_attempts, exc,
                    )
            except Exception:
                raise  # auth errors, validation errors, etc. — do not retry

        assert last_exc is not None, "Loop exited without success or exception"
        raise last_exc
