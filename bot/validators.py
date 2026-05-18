"""
bot.validators
--------------
Pure input validation for trading parameters.

All validation is done **locally** — no network calls, no Binance client
required.  Each individual validator raises ``ValueError`` with a clear,
human-readable message on failure.  The top-level ``validate_order_input()``
aggregates all checks and is the only function the rest of the codebase needs
to call.

Design rules
~~~~~~~~~~~~
* Raise ``ValueError`` — never return ``False`` for an invalid value.
* Normalise inputs in place (uppercase symbol/side/order_type) so callers
  get back clean values via the returned ``OrderParams`` dataclass.
* Log every validation step at DEBUG, warnings at WARNING.
* Never print directly — all output goes through the module-level logger.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bot.logging_config import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Accepted order side values (after normalisation to uppercase).
VALID_SIDES: frozenset[str] = frozenset({"BUY", "SELL"})

#: Accepted order type values (after normalisation to uppercase).
VALID_ORDER_TYPES: frozenset[str] = frozenset({"MARKET", "LIMIT"})

#: Pairs that don't end with USDT still work but trigger a WARNING.
PREFERRED_QUOTE: str = "USDT"


# ---------------------------------------------------------------------------
# Result container
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderParams:
    """
    Immutable container for a validated and normalised set of order parameters.

    Returned by ``validate_order_input()`` so the caller has clean, typed
    values instead of having to re-normalise the raw strings themselves.

    Attributes
    ----------
    symbol : str
        Uppercased trading pair, e.g. ``"BTCUSDT"``.
    side : str
        Uppercase order direction — ``"BUY"`` or ``"SELL"``.
    order_type : str
        Uppercase order type — ``"MARKET"`` or ``"LIMIT"``.
    quantity : float
        Validated positive quantity.
    price : float or None
        Validated positive price for LIMIT orders; ``None`` for MARKET orders.
    """

    symbol: str
    side: str
    order_type: str
    quantity: float
    price: float | None


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def validate_order_input(
    symbol: str,
    side: str,
    order_type: str,
    quantity: float,
    price: float | None = None,
) -> OrderParams:
    """
    Validate and normalise all parameters required to place an order.

    Runs each individual validator in sequence.  The first failure raises
    ``ValueError`` immediately — subsequent parameters are not checked.  On
    success, returns an ``OrderParams`` instance with all values normalised
    (strings uppercased, etc.) so the caller can use them directly without
    further processing.

    Parameters
    ----------
    symbol : str
        Raw trading pair string, e.g. ``"btcusdt"`` or ``"BTCUSDT"``.
        Normalised to uppercase internally.  Non-empty required.
    side : str
        Order direction.  Must be ``"BUY"`` or ``"SELL"`` after
        case-normalisation.
    order_type : str
        Order type.  Must be ``"MARKET"`` or ``"LIMIT"`` after
        case-normalisation.
    quantity : float
        Asset quantity to trade.  Must be a positive, non-zero number.
    price : float or None, optional
        Limit price.  Required (and must be positive) when
        ``order_type == "LIMIT"``.  Silently accepted but ignored when
        ``order_type == "MARKET"`` — a DEBUG log is emitted in that case.

    Returns
    -------
    OrderParams
        Frozen dataclass containing the validated and normalised parameters.

    Raises
    ------
    ValueError
        With a descriptive message for any of the following:

        * ``symbol`` is empty or whitespace-only.
        * ``side`` is not ``"BUY"`` or ``"SELL"``.
        * ``order_type`` is not ``"MARKET"`` or ``"LIMIT"``.
        * ``quantity`` is zero, negative, or not a real number.
        * ``price`` is ``None`` when ``order_type == "LIMIT"``.
        * ``price`` is zero or negative when provided.

    Examples
    --------
    >>> params = validate_order_input("btcusdt", "buy", "market", 0.001)
    >>> params.symbol
    'BTCUSDT'
    >>> params.side
    'BUY'
    >>> params.price is None
    True
    """
    logger.debug(
        "Validating order input | symbol=%r  side=%r  type=%r  qty=%r  price=%r",
        symbol, side, order_type, quantity, price,
    )

    clean_symbol = validate_symbol(symbol)
    clean_side = validate_side(side)
    clean_order_type = validate_order_type(order_type)
    clean_quantity = validate_quantity(quantity)
    clean_price = validate_price(price, clean_order_type)

    params = OrderParams(
        symbol=clean_symbol,
        side=clean_side,
        order_type=clean_order_type,
        quantity=clean_quantity,
        price=clean_price,
    )

    logger.debug("Validation passed | %s", params)
    return params


# ---------------------------------------------------------------------------
# Individual validators
# ---------------------------------------------------------------------------


def validate_symbol(symbol: str) -> str:
    """
    Validate and normalise a trading pair symbol.

    Strips surrounding whitespace and converts to uppercase.  Raises
    ``ValueError`` if the result is empty.  Logs a ``WARNING`` (but does
    **not** raise) when the symbol does not end with ``"USDT"``, since
    non-USDT pairs are technically valid on Binance Futures but are outside
    the bot's primary use case.

    Parameters
    ----------
    symbol : str
        Raw symbol string provided by the user, e.g. ``"btcusdt"``.

    Returns
    -------
    str
        Uppercased, stripped symbol, e.g. ``"BTCUSDT"``.

    Raises
    ------
    ValueError
        If ``symbol`` is empty or contains only whitespace.
    """
    if not isinstance(symbol, str):
        raise ValueError(
            f"Symbol must be a string, got {type(symbol).__name__!r}."
        )

    clean = symbol.strip().upper()

    if not clean:
        raise ValueError(
            "Symbol must not be empty. "
            "Provide a valid trading pair such as 'BTCUSDT'."
        )

    if not clean.endswith(PREFERRED_QUOTE):
        logger.warning(
            "Symbol %r does not end with '%s'. "
            "This is allowed but outside the bot's primary use case. "
            "Ensure this is intentional.",
            clean,
            PREFERRED_QUOTE,
        )

    logger.debug("Symbol validated: %r → %r", symbol, clean)
    return clean


def validate_side(side: str) -> str:
    """
    Validate and normalise an order side string.

    Strips and uppercases the input, then checks it against the set of
    accepted values ``{"BUY", "SELL"}``.

    Parameters
    ----------
    side : str
        Raw side string, e.g. ``"buy"``, ``"SELL"``.

    Returns
    -------
    str
        Normalised side — either ``"BUY"`` or ``"SELL"``.

    Raises
    ------
    ValueError
        If ``side`` is not ``"BUY"`` or ``"SELL"`` after normalisation.
    """
    if not isinstance(side, str):
        raise ValueError(
            f"Side must be a string, got {type(side).__name__!r}."
        )

    clean = side.strip().upper()

    if clean not in VALID_SIDES:
        raise ValueError(
            f"Invalid side {side!r}. "
            f"Must be one of {sorted(VALID_SIDES)} (case-insensitive)."
        )

    logger.debug("Side validated: %r → %r", side, clean)
    return clean


def validate_order_type(order_type: str) -> str:
    """
    Validate and normalise an order type string.

    Strips and uppercases the input, then checks it against the set of
    accepted values ``{"MARKET", "LIMIT"}``.

    Parameters
    ----------
    order_type : str
        Raw order type string, e.g. ``"market"``, ``"LIMIT"``.

    Returns
    -------
    str
        Normalised order type — either ``"MARKET"`` or ``"LIMIT"``.

    Raises
    ------
    ValueError
        If ``order_type`` is not ``"MARKET"`` or ``"LIMIT"`` after
        normalisation.
    """
    if not isinstance(order_type, str):
        raise ValueError(
            f"Order type must be a string, got {type(order_type).__name__!r}."
        )

    clean = order_type.strip().upper()

    if clean not in VALID_ORDER_TYPES:
        raise ValueError(
            f"Invalid order type {order_type!r}. "
            f"Must be one of {sorted(VALID_ORDER_TYPES)} (case-insensitive)."
        )

    logger.debug("Order type validated: %r → %r", order_type, clean)
    return clean


def validate_quantity(quantity: float) -> float:
    """
    Validate that ``quantity`` is a positive, non-zero real number.

    Parameters
    ----------
    quantity : float
        Proposed order quantity supplied by the user.

    Returns
    -------
    float
        The validated quantity, unchanged.

    Raises
    ------
    ValueError
        * If ``quantity`` is not a real number (int/float).
        * If ``quantity`` is zero.
        * If ``quantity`` is negative.
    """
    if not isinstance(quantity, (int, float)) or isinstance(quantity, bool):
        raise ValueError(
            f"Quantity must be a number, got {type(quantity).__name__!r}."
        )

    if quantity <= 0:
        raise ValueError(
            f"Quantity must be greater than zero, got {quantity!r}. "
            "Provide a positive number such as 0.001."
        )

    logger.debug("Quantity validated: %r", quantity)
    return float(quantity)


def validate_price(price: float | None, order_type: str) -> float | None:
    """
    Validate a limit price against the order type.

    Rules:

    * ``LIMIT`` orders — ``price`` **must** be provided and must be a
      strictly positive number.
    * ``MARKET`` orders — ``price`` is **optional**; if supplied it is
      accepted but a ``DEBUG`` log notes that it will be ignored by the
      exchange.

    Parameters
    ----------
    price : float or None
        Proposed limit price, or ``None`` for market orders.
    order_type : str
        Normalised order type — ``"MARKET"`` or ``"LIMIT"``.  Must already
        be validated and uppercased (i.e. the output of
        ``validate_order_type()``).

    Returns
    -------
    float or None
        The validated price as a ``float``, or ``None`` for market orders.

    Raises
    ------
    ValueError
        * If ``order_type == "LIMIT"`` and ``price`` is ``None``.
        * If ``price`` is provided but is not a real number.
        * If ``price`` is provided but is zero or negative.
    """
    if order_type == "LIMIT":
        if price is None:
            raise ValueError(
                "A price is required for LIMIT orders. "
                "Provide a positive number, e.g. --price 65000."
            )

        if not isinstance(price, (int, float)) or isinstance(price, bool):
            raise ValueError(
                f"Price must be a number, got {type(price).__name__!r}."
            )

        if price <= 0:
            raise ValueError(
                f"Price must be greater than zero for a LIMIT order, got {price!r}."
            )

        logger.debug("Price validated for LIMIT order: %r", price)
        return float(price)

    # MARKET order
    if price is not None:
        logger.debug(
            "Price %r was supplied for a MARKET order — it will be ignored by the exchange.",
            price,
        )

    return None


# ---------------------------------------------------------------------------
# Exchange filter validation (requires a live client)
# ---------------------------------------------------------------------------


def validate_exchange_filters(
    client: Any,
    symbol: str,
    quantity: float,
    price: float | None = None,
) -> None:
    """
    Check ``quantity`` and ``price`` against the exchange's LOT_SIZE and
    PRICE_FILTER rules for ``symbol``.

    Binance Futures returns ``APIError(code=-1111): Precision is over the
    maximum defined`` when either value has more decimal places than the
    exchange permits.  This function catches that *before* the order is sent.

    Only ``LOT_SIZE`` (quantity step) and ``PRICE_FILTER`` (price tick) are
    validated — ``MIN_NOTIONAL`` is intentionally omitted to keep the
    implementation focused.

    Parameters
    ----------
    client : BinanceClient
        A live ``BinanceClient`` instance.  Accepts the ``raw`` property
        (underlying python-binance ``Client``) or the wrapper directly.
    symbol : str
        Uppercased trading pair, e.g. ``"BTCUSDT"``.
    quantity : float
        The quantity to validate against LOT_SIZE.
    price : float or None
        The price to validate against PRICE_FILTER, or ``None`` to skip
        price checks (MARKET orders).

    Raises
    ------
    ValueError
        If ``quantity`` violates LOT_SIZE stepSize or minQty, or if
        ``price`` violates PRICE_FILTER tickSize — with a clear message
        showing the allowed precision.
    BotException
        If the exchange-info request itself fails (network/API error).
    """
    from decimal import Decimal, ROUND_DOWN

    # Accept both BinanceClient wrapper and the raw underlying client.
    raw_client = getattr(client, "raw", client)

    logger.debug("Fetching exchange filters for %s …", symbol)

    try:
        info = raw_client.futures_exchange_info()
    except Exception as exc:
        from bot.client import BotException
        raise BotException(
            f"Could not fetch exchange info for filter validation: {exc}",
            original=exc,
        ) from exc

    # Find the symbol's filter list
    symbol_info = next(
        (s for s in info.get("symbols", []) if s["symbol"] == symbol),
        None,
    )
    if symbol_info is None:
        raise ValueError(
            f"Symbol {symbol!r} not found in exchange info. "
            "Check the symbol name and try again."
        )

    filters = {f["filterType"]: f for f in symbol_info.get("filters", [])}

    # --- LOT_SIZE (quantity) ---
    lot = filters.get("LOT_SIZE")
    if lot:
        step_size = Decimal(lot["stepSize"])
        min_qty   = Decimal(lot["minQty"])
        max_qty   = Decimal(lot["maxQty"])
        qty_dec   = Decimal(str(quantity))

        if qty_dec < min_qty:
            raise ValueError(
                f"Quantity {quantity} is below the minimum allowed "
                f"({lot['minQty']}) for {symbol}."
            )
        if qty_dec > max_qty:
            raise ValueError(
                f"Quantity {quantity} exceeds the maximum allowed "
                f"({lot['maxQty']}) for {symbol}."
            )
        # Check step precision: (qty - minQty) must be a whole multiple of stepSize
        remainder = (qty_dec - min_qty) % step_size
        if remainder != Decimal("0"):
            # Work out how many decimal places stepSize uses
            precision = abs(step_size.normalize().as_tuple().exponent)
            corrected = (qty_dec - min_qty).quantize(step_size, rounding=ROUND_DOWN) + min_qty
            raise ValueError(
                f"Quantity {quantity} does not match the step size "
                f"{lot['stepSize']} for {symbol}. "
                f"Try {float(corrected):.{precision}f} instead."
            )
        logger.debug("LOT_SIZE check passed for qty=%s (step=%s)", quantity, step_size)

    # --- PRICE_FILTER (price tick) ---
    if price is not None:
        pf = filters.get("PRICE_FILTER")
        if pf:
            tick_size  = Decimal(pf["tickSize"])
            min_price  = Decimal(pf["minPrice"])
            max_price  = Decimal(pf["maxPrice"])
            price_dec  = Decimal(str(price))

            if price_dec < min_price:
                raise ValueError(
                    f"Price {price} is below the minimum allowed "
                    f"({pf['minPrice']}) for {symbol}."
                )
            if max_price > 0 and price_dec > max_price:
                raise ValueError(
                    f"Price {price} exceeds the maximum allowed "
                    f"({pf['maxPrice']}) for {symbol}."
                )
            # Binance spec: (price - minPrice) % tickSize == 0
            remainder = (price_dec - min_price) % tick_size
            if remainder != Decimal("0"):
                precision = abs(tick_size.normalize().as_tuple().exponent)
                corrected = (price_dec - min_price).quantize(tick_size, rounding=ROUND_DOWN) + min_price
                raise ValueError(
                    f"Price {price} does not match the tick size "
                    f"{pf['tickSize']} for {symbol}. "
                    f"Try {float(corrected):.{precision}f} instead."
                )
            logger.debug(
                "PRICE_FILTER check passed for price=%s (tick=%s)", price, tick_size
            )

