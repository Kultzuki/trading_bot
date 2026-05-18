"""
bot package
-----------
Exposes the core components of the Binance Futures Testnet trading bot:
client, orders, validators, and logging configuration.
"""

from bot.client import BinanceClient, BotException, get_client
from bot.orders import place_order
from bot.validators import (
    OrderParams,
    validate_exchange_filters,
    validate_order_input,
    validate_price,
    validate_quantity,
    validate_side,
    validate_symbol,
)

__all__ = [
    # Client
    "BinanceClient",
    "BotException",
    "get_client",
    # Orders
    "place_order",
    # Validators
    "OrderParams",
    "validate_order_input",
    "validate_symbol",
    "validate_side",
    "validate_quantity",
    "validate_price",
]
