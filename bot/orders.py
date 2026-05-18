"""
bot.orders
----------
High-level order orchestration layer for the Binance Futures Testnet bot.

This module sits between the CLI and the raw ``BinanceClient``.  It:

1. Validates all user-supplied parameters via ``validate_order_input()``.
2. Delegates the actual API call to ``BinanceClient.place_order()``.
3. Normalises the raw API response into a clean, predictable ``OrderResult``
   dict so the CLI never has to reason about missing or renamed fields.

Public API
~~~~~~~~~~
``place_order(client, symbol, side, order_type, quantity, price)``
    The single entry point.  Validates → submits → returns a clean dict.

All other symbols in this module are private implementation details.
"""

from __future__ import annotations

from typing import Any

from bot.client import BinanceClient, BotException
from bot.logging_config import get_logger
from bot.validators import validate_exchange_filters, validate_order_input

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Sentinel for missing API response fields
# ---------------------------------------------------------------------------

_MISSING = "N/A"

# ---------------------------------------------------------------------------
# Result type alias (plain dict — keeps it simple for the CLI to consume)
# ---------------------------------------------------------------------------

#: Keys guaranteed to be present in the dict returned by ``place_order()``.
_RESULT_KEYS = (
    "orderId",
    "symbol",
    "side",
    "type",
    "status",
    "executedQty",
    "limitPrice",   # the price we requested (LIMIT orders only; else "N/A")
    "avgPrice",     # actual fill price from the exchange
)


# ---------------------------------------------------------------------------
# Public function
# ---------------------------------------------------------------------------


def place_order(
    client: BinanceClient,
    symbol: str,
    side: str,
    order_type: str,
    quantity: float,
    price: float | None = None,
) -> dict[str, Any]:
    """
    Validate inputs, submit a Binance Futures order, and return a normalised
    result dict.

    Workflow
    --------
    1. ``validate_order_input()`` — raises ``ValueError`` on bad params.
    2. Log the validated order summary at ``INFO``.
    3. ``client.place_order()`` — raises ``BotException`` on API/network failure.
    4. ``_extract_result()`` — maps the raw response to a clean dict; any
       missing field defaults to ``"N/A"``.
    5. Log the result summary at ``INFO``.

    Parameters
    ----------
    client : BinanceClient
        An authenticated ``BinanceClient`` instance (from ``bot.client``).
    symbol : str
        Trading pair, e.g. ``"btcusdt"`` — normalised to uppercase internally.
    side : str
        Order direction: ``"BUY"`` or ``"SELL"`` (case-insensitive).
    order_type : str
        ``"MARKET"`` or ``"LIMIT"`` (case-insensitive).
    quantity : float
        Asset quantity to trade.  Must be strictly positive.
    price : float or None, optional
        Limit price.  Required for ``LIMIT`` orders; pass ``None`` (default)
        for ``MARKET`` orders.

    Returns
    -------
    dict[str, Any]
        A clean result dict with the following keys, all guaranteed present:

        ============  =======================================================
        ``orderId``   Integer order ID assigned by Binance, or ``"N/A"``.
        ``symbol``    Trading pair string, e.g. ``"BTCUSDT"``.
        ``side``      ``"BUY"`` or ``"SELL"``.
        ``type``      ``"MARKET"`` or ``"LIMIT"``.
        ``status``    Order status string, e.g. ``"FILLED"`` or ``"NEW"``.
        ``executedQty`` Quantity that has been filled so far.
        ``avgPrice``  Average fill price; ``"0"`` for unfilled limit orders.
        ============  =======================================================

    Raises
    ------
    ValueError
        If any parameter fails validation (propagated directly from
        ``validate_order_input()`` with a descriptive message).
    BotException
        If the Binance API rejects the order or a network error occurs
        (propagated from ``BinanceClient.place_order()``).
    """
    # ------------------------------------------------------------------
    # Step 1 — Validate and normalise inputs (local, no network)
    # ------------------------------------------------------------------
    logger.debug(
        "Received order request | symbol=%r  side=%r  type=%r  qty=%r  price=%r",
        symbol, side, order_type, quantity, price,
    )

    # validate_order_input raises ValueError with a clear message on failure.
    params = validate_order_input(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
    )

    # ------------------------------------------------------------------
    # Step 2 — Exchange filter validation (LOT_SIZE + PRICE_FILTER)
    # Catches -1111 precision errors before the order hits the network.
    # ------------------------------------------------------------------
    validate_exchange_filters(
        client=client,
        symbol=params.symbol,
        quantity=params.quantity,
        price=params.price,
    )

    # ------------------------------------------------------------------
    # Step 3 — Log summary of what is about to be sent
    # ------------------------------------------------------------------
    logger.info(
        "Submitting order | symbol=%s  side=%s  type=%s  qty=%s  price=%s",
        params.symbol,
        params.side,
        params.order_type,
        params.quantity,
        params.price if params.price is not None else "MARKET",
    )

    # ------------------------------------------------------------------
    # Step 4 — Submit the order via BinanceClient
    # ------------------------------------------------------------------
    raw_response: dict[str, Any] = client.place_order(
        symbol=params.symbol,
        side=params.side,
        order_type=params.order_type,
        quantity=params.quantity,
        price=params.price,
    )

    # ------------------------------------------------------------------
    # Step 5 — Normalise the response
    # ------------------------------------------------------------------
    result = _extract_result(
        raw_response, params.symbol, params.side, params.order_type, params.price
    )

    # ------------------------------------------------------------------
    # Step 6 — Log the result
    # ------------------------------------------------------------------
    logger.info(
        "Order result | orderId=%s  status=%s  executedQty=%s  avgPrice=%s",
        result["orderId"],
        result["status"],
        result["executedQty"],
        result["avgPrice"],
    )

    return result


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _extract_result(
    raw: dict[str, Any],
    symbol: str,
    side: str,
    order_type: str,
    limit_price: float | None = None,
) -> dict[str, Any]:
    """
    Map a raw Binance API order response to the bot's clean result schema.

    Every field is extracted with a safe ``.get()`` call; fields absent from
    the response fall back to ``"N/A"``.

    ``limitPrice`` vs ``avgPrice``
        ``limitPrice`` is the price *we sent* — only set for LIMIT orders.
        ``avgPrice`` is the exchange's reported fill price — for MARKET
        orders this is the real execution price; Binance returns ``"0"`` for
        unfilled LIMIT orders, which we surface as-is.

    Parameters
    ----------
    raw : dict[str, Any]
        The unmodified response dict from ``BinanceClient.place_order()``.
    symbol : str
        Normalised symbol (used as fallback if absent from ``raw``).
    side : str
        Normalised side (used as fallback if absent from ``raw``).
    order_type : str
        Normalised order type (used as fallback if absent from ``raw``).
    limit_price : float or None, optional
        The limit price we submitted, or ``None`` for MARKET orders.

    Returns
    -------
    dict[str, Any]
        A dict containing exactly the keys listed in ``_RESULT_KEYS``, with
        every missing value replaced by ``"N/A"``.
    """
    return {
        "orderId":     raw.get("orderId",     _MISSING),
        "symbol":      raw.get("symbol",      symbol),
        "side":        raw.get("side",        side),
        "type":        raw.get("type",        order_type),
        "status":      raw.get("status",      _MISSING),
        "executedQty": raw.get("executedQty", _MISSING),
        "limitPrice":  str(limit_price) if limit_price is not None else _MISSING,
        "avgPrice":    raw.get("avgPrice",    raw.get("price", _MISSING)),
    }


def _log_raw_response(raw: dict[str, Any]) -> None:
    """
    Emit the full raw API response at DEBUG level.

    Kept as a standalone helper so it can be toggled or mocked in tests
    without touching ``place_order()`` itself.

    Parameters
    ----------
    raw : dict[str, Any]
        The unmodified response dict from the Binance API.
    """
    logger.debug("Full raw API response: %s", raw)
