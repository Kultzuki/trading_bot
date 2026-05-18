"""
bot.client
----------
Provides ``BinanceClient``, a thin but robust wrapper around the
python-binance ``Client`` targeted at the Binance Futures **Testnet**.

Responsibilities
~~~~~~~~~~~~~~~~
* Load API credentials from the environment (via python-dotenv).
* Initialise the upstream client with the correct Testnet futures URL.
* Expose ``place_order()`` which logs every outgoing request, the raw API
  response, and full error detail before raising ``BotException`` on failure.
* Never print anything directly — all output goes through the logger obtained
  from ``logging_config.get_logger``.

Custom exceptions
~~~~~~~~~~~~~~~~~
``BotException``
    Raised instead of leaking raw Binance / network exceptions so the CLI
    layer has a single, clean error type to catch.
"""

from __future__ import annotations

import os
from typing import Any

from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceRequestException
from dotenv import load_dotenv

from bot.logging_config import get_logger

# ---------------------------------------------------------------------------
# Environment setup
# ---------------------------------------------------------------------------

# Load .env at module import time so os.environ is populated before anything
# else in this module runs.
load_dotenv()

# ---------------------------------------------------------------------------
# Module-level logger (name becomes "bot.client" in the log hierarchy)
# ---------------------------------------------------------------------------

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Binance Futures Testnet REST base URL.
TESTNET_BASE_URL: str = "https://testnet.binancefuture.com"

#: Valid order side strings accepted by the Binance API.
VALID_SIDES: frozenset[str] = frozenset({"BUY", "SELL"})

#: Valid order type strings accepted by the Binance Futures API.
VALID_ORDER_TYPES: frozenset[str] = frozenset(
    {"MARKET", "LIMIT", "STOP", "STOP_MARKET", "TAKE_PROFIT", "TAKE_PROFIT_MARKET"}
)


# ---------------------------------------------------------------------------
# Custom exception
# ---------------------------------------------------------------------------


class BotException(Exception):
    """
    Raised by ``BinanceClient`` methods to signal any recoverable or
    unrecoverable failure (API errors, network issues, bad credentials, etc.).

    The CLI layer catches this single type and renders an appropriate Rich
    error panel without worrying about underlying library internals.

    Attributes
    ----------
    message : str
        Human-readable description of what went wrong.
    original : Exception or None
        The underlying exception that triggered this one, if any.
    """

    def __init__(self, message: str, original: Exception | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.original = original

    def __str__(self) -> str:  # noqa: D105
        if self.original is not None:
            return f"{self.message} | caused by: {type(self.original).__name__}: {self.original}"
        return self.message


# ---------------------------------------------------------------------------
# BinanceClient
# ---------------------------------------------------------------------------


class BinanceClient:
    """
    Authenticated wrapper around ``binance.client.Client`` for the Binance
    Futures Testnet.

    Usage
    -----
    >>> client = BinanceClient()          # reads credentials from .env
    >>> client.ping()                     # verify connectivity
    >>> response = client.place_order(
    ...     symbol="BTCUSDT",
    ...     side="BUY",
    ...     order_type="MARKET",
    ...     quantity=0.001,
    ... )

    Parameters
    ----------
    api_key : str or None, optional
        Overrides the ``BINANCE_API_KEY`` environment variable.  Useful for
        testing with injected credentials.
    api_secret : str or None, optional
        Overrides the ``BINANCE_API_SECRET`` environment variable.

    Raises
    ------
    BotException
        If credentials are missing from both arguments and the environment.
    """

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
    ) -> None:
        logger.debug("Initialising BinanceClient for Futures Testnet.")

        # Resolve credentials (explicit args take priority over env vars).
        resolved_key, resolved_secret = _load_credentials(
            override_key=api_key,
            override_secret=api_secret,
        )

        try:
            # ``testnet=True`` sets ``self.testnet = True`` on BaseClient.
            # ``_create_futures_api_uri`` (called by every futures_* method)
            # checks that flag and substitutes ``FUTURES_TESTNET_URL`` =
            # 'https://testnet.binancefuture.com/fapi' in place of the live
            # URL.  This was verified against the installed library source:
            #
            #   def _create_futures_api_uri(self, path, version=1):
            #       url = self.FUTURES_TESTNET_URL if self.testnet else self.FUTURES_URL
            #       return url + "/" + options[version] + "/" + path
            #
            # No post-init URL patching is needed or safe — instance-level
            # attribute overwrites on FUTURES_URL are never read by the call
            # path above and were silently doing nothing.
            self._client = Client(
                api_key=resolved_key,
                api_secret=resolved_secret,
                testnet=True,
                ping=False,          # skip startup ping; we call it explicitly
                requests_params={"timeout": 10},  # prevent indefinite hangs
            )

            logger.info(
                "BinanceClient initialised — routing to FUTURES_TESTNET_URL: %s",
                self._client.FUTURES_TESTNET_URL,
            )
        except Exception as exc:
            logger.debug("Exception traceback for init failure:", exc_info=True)
            logger.error("Failed to initialise the Binance client: %s", exc)
            raise BotException(
                "Could not create Binance client. Check your credentials and network.",
                original=exc,
            ) from exc

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def ping(self) -> bool:
        """
        Send a lightweight server-time request to the Testnet to verify that
        the connection is alive.

        Returns
        -------
        bool
            ``True`` if the server responds successfully.

        Raises
        ------
        BotException
            If the ping request fails due to a network or API error.
        """
        logger.debug("Pinging Binance Futures Testnet …")
        try:
            self._client.futures_ping()
            logger.info("Ping successful — Testnet is reachable.")
            return True
        except (BinanceAPIException, BinanceRequestException) as exc:
            logger.debug("Ping failed traceback:", exc_info=True)
            logger.error("Ping failed: %s", exc)
            raise BotException("Testnet ping failed.", original=exc) from exc
        except Exception as exc:
            logger.debug("Unexpected ping error traceback:", exc_info=True)
            logger.error("Unexpected error during ping: %s", exc)
            raise BotException(
                "Unexpected error while pinging Testnet.", original=exc
            ) from exc

    def get_account_balance(self) -> list[dict[str, Any]]:
        """
        Fetch the current futures account balance for all assets.

        Returns
        -------
        list[dict]
            A list of asset balance dictionaries as returned by the Binance
            Futures API (fields include ``asset``, ``balance``,
            ``availableBalance``, ``unrealizedProfit``).

        Raises
        ------
        BotException
            On any API or network failure.
        """
        logger.debug("Fetching futures account balance …")
        try:
            balances: list[dict[str, Any]] = self._client.futures_account_balance()
            logger.info(
                "Account balance fetched — %d asset(s) returned.", len(balances)
            )
            logger.debug("Raw balance response: %s", balances)
            return balances
        except (BinanceAPIException, BinanceRequestException) as exc:
            logger.debug("Balance fetch failed traceback:", exc_info=True)
            logger.error("Failed to fetch account balance: %s", exc)
            raise BotException("Could not retrieve account balance.", original=exc) from exc
        except Exception as exc:
            logger.debug("Unexpected balance error traceback:", exc_info=True)
            logger.error("Unexpected error while fetching balance: %s", exc)
            raise BotException(
                "Unexpected error while fetching balance.", original=exc
            ) from exc

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        price: float | None = None,
        time_in_force: str = "GTC",
    ) -> dict[str, Any]:
        """
        Submit a Binance Futures order and return the raw API response.

        Logs the full outgoing request parameters at INFO level before sending,
        logs the raw response at DEBUG level on success, and logs the complete
        error detail at ERROR level before raising ``BotException`` on failure.
        Nothing is printed directly to stdout/stderr.

        Parameters
        ----------
        symbol : str
            Trading pair, e.g. ``"BTCUSDT"``.  Normalised to uppercase
            internally.
        side : str
            Order direction — ``"BUY"`` or ``"SELL"`` (case-insensitive).
        order_type : str
            Binance order type: ``"MARKET"``, ``"LIMIT"``, ``"STOP"``,
            ``"STOP_MARKET"``, ``"TAKE_PROFIT"``, or
            ``"TAKE_PROFIT_MARKET"`` (case-insensitive).
        quantity : float
            Asset quantity to trade.  Must satisfy the symbol's ``LOT_SIZE``
            filter (validated upstream by ``validators.py``).
        price : float or None, optional
            Limit price.  Required for ``LIMIT`` orders; ignored for
            ``MARKET`` orders.  Defaults to ``None``.
        time_in_force : str, optional
            Order duration policy used for LIMIT orders: ``"GTC"`` (Good
            Till Cancelled, default), ``"IOC"`` (Immediate Or Cancel), or
            ``"FOK"`` (Fill Or Kill).  Ignored for MARKET orders.

        Returns
        -------
        dict
            Raw order response from the Binance Futures API, containing at
            minimum ``orderId``, ``symbol``, ``status``, ``side``,
            ``origQty``, and ``executedQty``.

        Raises
        ------
        BotException
            * If ``side`` or ``order_type`` values are invalid.
            * If a LIMIT order is requested but ``price`` is ``None``.
            * If the Binance API rejects the order (wraps
              ``BinanceAPIException``).
            * On any network failure (wraps ``BinanceRequestException`` or
              other ``Exception``).
        """
        # ------------------------------------------------------------------
        # Normalise inputs
        # ------------------------------------------------------------------
        symbol = symbol.upper().strip()
        side = side.upper().strip()
        order_type = order_type.upper().strip()

        # ------------------------------------------------------------------
        # Pre-flight validation (fast-fail before touching the network)
        # ------------------------------------------------------------------
        if side not in VALID_SIDES:
            msg = f"Invalid side '{side}'. Must be one of {sorted(VALID_SIDES)}."
            logger.error(msg)
            raise BotException(msg)

        if order_type not in VALID_ORDER_TYPES:
            msg = (
                f"Invalid order_type '{order_type}'. "
                f"Must be one of {sorted(VALID_ORDER_TYPES)}."
            )
            logger.error(msg)
            raise BotException(msg)

        if order_type == "LIMIT" and price is None:
            msg = "A 'price' is required for LIMIT orders."
            logger.error(msg)
            raise BotException(msg)

        # ------------------------------------------------------------------
        # Log outgoing request (INFO so it always appears in the audit trail)
        # ------------------------------------------------------------------
        logger.info(
            "Placing order | symbol=%s  side=%s  type=%s  qty=%s  price=%s  tif=%s",
            symbol,
            side,
            order_type,
            quantity,
            price if price is not None else "N/A",
            time_in_force if order_type == "LIMIT" else "N/A",
        )

        # ------------------------------------------------------------------
        # Build the keyword-argument dict for the API call
        # ------------------------------------------------------------------
        kwargs: dict[str, Any] = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "quantity": quantity,
        }

        if order_type == "LIMIT":
            kwargs["price"] = price
            kwargs["timeInForce"] = time_in_force

        # ------------------------------------------------------------------
        # Submit order
        # ------------------------------------------------------------------
        try:
            response: dict[str, Any] = self._client.futures_create_order(**kwargs)

            # Log the full raw response at DEBUG (avoids noise at INFO level
            # in production while still being capturable with debug logging).
            logger.debug("Raw API response: %s", response)

            logger.info(
                "Order accepted | orderId=%s  status=%s  executedQty=%s",
                response.get("orderId"),
                response.get("status"),
                response.get("executedQty"),
            )

            return response

        except BinanceAPIException as exc:
            logger.debug("Binance API error traceback:", exc_info=True)
            logger.error(
                "Binance API error | code=%s  msg=%s | request kwargs=%s",
                exc.status_code,
                exc.message,
                kwargs,
            )
            raise BotException(
                f"Binance API error {exc.status_code}: {exc.message}",
                original=exc,
            ) from exc

        except BinanceRequestException as exc:
            logger.debug("Network/request error traceback:", exc_info=True)
            logger.error(
                "Network/request error | msg=%s | request kwargs=%s",
                exc.message,
                kwargs,
            )
            raise BotException(
                f"Network error while placing order: {exc.message}",
                original=exc,
            ) from exc

        except Exception as exc:
            logger.debug("Unexpected order error traceback:", exc_info=True)
            logger.error(
                "Unexpected error while placing order | %s | request kwargs=%s",
                exc,
                kwargs,
            )
            raise BotException(
                f"Unexpected error while placing order: {exc}",
                original=exc,
            ) from exc

    # ------------------------------------------------------------------
    # Property — expose underlying client for callers that need raw access
    # ------------------------------------------------------------------

    @property
    def raw(self) -> Client:
        """
        Return the underlying python-binance ``Client`` instance.

        Intended for advanced callers (e.g. ``validators.py``) that need to
        call exchange-info endpoints not wrapped by ``BinanceClient``.

        Returns
        -------
        Client
            The configured python-binance Client pointing at the Testnet.
        """
        return self._client


# ---------------------------------------------------------------------------
# Module-level helpers (kept private — BinanceClient.__init__ is the entry
# point for external consumers)
# ---------------------------------------------------------------------------


def _load_credentials(
    override_key: str | None = None,
    override_secret: str | None = None,
) -> tuple[str, str]:
    """
    Resolve and validate the Binance API credentials.

    Explicit arguments take priority over environment variables, which allows
    injecting credentials in tests without mutating ``os.environ``.

    Parameters
    ----------
    override_key : str or None, optional
        When provided, used as the API key regardless of the environment.
    override_secret : str or None, optional
        When provided, used as the API secret regardless of the environment.

    Returns
    -------
    tuple[str, str]
        A validated ``(api_key, api_secret)`` pair.

    Raises
    ------
    BotException
        If either credential is missing from both arguments and the
        environment, wrapping an ``EnvironmentError`` for the CLI layer to
        surface clearly.
    """
    api_key = override_key or os.getenv("BINANCE_API_KEY", "").strip()
    api_secret = override_secret or os.getenv("BINANCE_API_SECRET", "").strip()

    missing: list[str] = []
    if not api_key:
        missing.append("BINANCE_API_KEY")
    if not api_secret:
        missing.append("BINANCE_API_SECRET")

    if missing:
        env_error = EnvironmentError(
            f"Missing required environment variable(s): {', '.join(missing)}. "
            "Copy .env.example to .env and fill in your Testnet credentials."
        )
        logger.error("%s", env_error)
        raise BotException(str(env_error), original=env_error)

    logger.debug("API credentials loaded successfully.")
    return api_key, api_secret


# ---------------------------------------------------------------------------
# Legacy functional helpers (kept for backward-compat with __init__.py export)
# ---------------------------------------------------------------------------


def get_client() -> "BinanceClient":
    """
    Convenience factory that constructs and returns a ``BinanceClient``.

    Reads credentials from the environment (via .env).  Prefer instantiating
    ``BinanceClient`` directly for new code; this function exists so that
    the package-level ``from bot import get_client`` export continues to work.

    Returns
    -------
    BinanceClient
        A ready-to-use client wrapping the Binance Futures Testnet.

    Raises
    ------
    BotException
        If credentials are missing or the client cannot be initialised.
    """
    logger.debug("get_client() called — constructing BinanceClient.")
    return BinanceClient()


def ping_testnet(client: "BinanceClient") -> bool:
    """
    Verify connectivity to the Testnet by delegating to ``client.ping()``.

    Kept as a standalone function so that the package-level import
    ``from bot.client import ping_testnet`` remains valid.

    Parameters
    ----------
    client : BinanceClient
        An already-constructed ``BinanceClient`` instance.

    Returns
    -------
    bool
        ``True`` if the Testnet is reachable.

    Raises
    ------
    BotException
        If the ping fails.
    """
    return client.ping()
