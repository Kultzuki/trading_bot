"""
cli.py
------
Command-line interface for the Binance Futures Testnet trading bot.

Built with Typer for argument parsing and Rich for all terminal output.
Never prints raw Python tracebacks — every error is rendered in a styled
Rich panel.

Entry point
-----------
    python cli.py --help
    python cli.py order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001
    python cli.py ping
    python cli.py balance

Commands
--------
``order``    Place a BUY or SELL order (MARKET or LIMIT) after confirmation.
``ping``     Verify connectivity to the Binance Futures Testnet.
``balance``  Display current futures account balances.
"""

from __future__ import annotations

import sys
from typing import Optional

import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from bot.client import BinanceClient, BotException
from bot.logging_config import setup_logging
from bot.orders import place_order

# ---------------------------------------------------------------------------
# App & console setup
# ---------------------------------------------------------------------------

app = typer.Typer(
    name="trading-bot",
    help="[bold cyan]Binance Futures Testnet[/] trading bot CLI.",
    add_completion=False,
    rich_markup_mode="rich",
)

# stdout console — for all user-facing output (tables, confirmations, results)
console = Console()

# stderr console — for error panels (keeps stdout clean for piping)
err_console = Console(stderr=True)

# ---------------------------------------------------------------------------
# Shared client — initialised once in _startup(), reused by all commands
# ---------------------------------------------------------------------------

_client: BinanceClient | None = None


# ---------------------------------------------------------------------------
# Lifecycle callback
# ---------------------------------------------------------------------------


@app.callback()
def _startup(ctx: typer.Context) -> None:
    """
    Run once before any sub-command executes.

    Initialises the logging system (file + console handlers) and constructs a
    shared ``BinanceClient`` instance stored in a module-level variable so
    that every sub-command can call it without re-authenticating.

    If credentials are missing the error is displayed in a red panel and the
    process exits with code 1.
    """
    global _client

    setup_logging()

    # Allow --help to work even without valid credentials.
    if ctx.invoked_subcommand is None:
        return

    try:
        _client = BinanceClient()
    except BotException as exc:
        _print_error("Initialisation Failed", str(exc))
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# Helpers — Rich output primitives
# ---------------------------------------------------------------------------


def _print_error(title: str, message: str) -> None:
    """
    Render a red error panel to stderr.

    Parameters
    ----------
    title : str
        Bold panel heading, e.g. ``"Validation Error"``.
    message : str
        Body text describing what went wrong.
    """
    err_console.print(
        Panel(
            Text(message, style="bold white"),
            title=f"[bold red]✗ {title}[/]",
            border_style="red",
            padding=(1, 2),
        )
    )


def _print_success(title: str, message: str) -> None:
    """
    Render a green success panel to stdout.

    Parameters
    ----------
    title : str
        Bold panel heading, e.g. ``"Order Placed"``.
    message : str
        Body text with a brief success description.
    """
    console.print(
        Panel(
            Text(message, style="bold white"),
            title=f"[bold green]✓ {title}[/]",
            border_style="green",
            padding=(1, 2),
        )
    )


def _make_kv_table(title: str, rows: list[tuple[str, str]], color: str = "cyan") -> Table:
    """
    Build a two-column Rich table (Field | Value) suitable for order summaries
    and results.

    Parameters
    ----------
    title : str
        Table caption shown above the grid.
    rows : list[tuple[str, str]]
        Ordered ``(field_name, value)`` pairs.
    color : str, optional
        Accent colour for the header and border.  Defaults to ``"cyan"``.

    Returns
    -------
    Table
        A configured Rich ``Table`` instance ready to be printed.
    """
    table = Table(
        title=f"[bold {color}]{title}[/]",
        box=box.ROUNDED,
        border_style=color,
        header_style=f"bold {color}",
        show_lines=True,
        min_width=44,
    )
    table.add_column("Field", style="bold white", no_wrap=True)
    table.add_column("Value", style="bright_white")
    for field, value in rows:
        table.add_row(field, str(value))
    return table


# ---------------------------------------------------------------------------
# Command: order
# ---------------------------------------------------------------------------


@app.command()
def order(
    symbol: str = typer.Option(
        ...,
        "--symbol", "-s",
        help="Trading pair, e.g. [bold]BTCUSDT[/]",
        show_default=False,
    ),
    side: str = typer.Option(
        ...,
        "--side",
        help="Order direction: [bold]BUY[/] or [bold]SELL[/]",
        show_default=False,
    ),
    order_type: str = typer.Option(
        ...,
        "--type", "-t",
        help="Order type: [bold]MARKET[/] or [bold]LIMIT[/]",
        show_default=False,
    ),
    quantity: float = typer.Option(
        ...,
        "--quantity", "-q",
        help="Asset quantity to trade (must be > 0)",
        show_default=False,
    ),
    price: Optional[float] = typer.Option(
        None,
        "--price", "-p",
        help="Limit price — required for LIMIT orders, ignored for MARKET",
    ),
) -> None:
    """
    Place a [bold cyan]BUY[/] or [bold red]SELL[/] order on the Binance Futures Testnet.

    Shows a pre-submission summary table and asks for confirmation before
    sending the order.  On success, prints the exchange-returned order details.
    On failure, prints a styled error panel — never a raw Python traceback.

    Examples
    --------
    Market BUY:

        python cli.py order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001

    Limit SELL:

        python cli.py order --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.001 --price 70000
    """
    # ------------------------------------------------------------------
    # 1. Pre-submission summary table
    # ------------------------------------------------------------------
    summary_rows: list[tuple[str, str]] = [
        ("Symbol",     symbol.upper()),
        ("Side",       side.upper()),
        ("Type",       order_type.upper()),
        ("Quantity",   str(quantity)),
        ("Price",      str(price) if price is not None else "MARKET (best available)"),
    ]

    console.print()
    console.print(_make_kv_table("Order Summary", summary_rows, color="cyan"))
    console.print()

    # ------------------------------------------------------------------
    # 2. Confirmation prompt
    # ------------------------------------------------------------------
    confirmed = typer.confirm("  Place this order?", default=False)
    console.print()

    if not confirmed:
        console.print("[yellow]  Order cancelled by user.[/]")
        raise typer.Exit(code=0)

    # ------------------------------------------------------------------
    # 3. Validate inputs (via orders.place_order → validators)
    # ------------------------------------------------------------------
    assert _client is not None  # guaranteed by _startup()

    try:
        result = place_order(
            client=_client,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
        )

    except ValueError as exc:
        # Validation error — clear, human-readable message from validators.py
        _print_error("Validation Error", str(exc))
        raise typer.Exit(code=1)

    except BotException as exc:
        # API / network error — message already built by client.py
        _print_error("API Error", str(exc))
        raise typer.Exit(code=1)

    # ------------------------------------------------------------------
    # 4. Result table
    # ------------------------------------------------------------------
    result_rows: list[tuple[str, str]] = [
        ("Order ID",      str(result["orderId"])),
        ("Symbol",        str(result["symbol"])),
        ("Side",          str(result["side"])),
        ("Type",          str(result["type"])),
        ("Status",        str(result["status"])),
        ("Executed Qty",  str(result["executedQty"])),
    ]

    # For LIMIT orders show both the price we sent and the exchange fill price
    # so the reviewer can see whether the order filled and at what price.
    if result["limitPrice"] != "N/A":
        result_rows.append(("Limit Price",  str(result["limitPrice"])))
        result_rows.append(("Avg Fill Price", str(result["avgPrice"])))
    else:
        result_rows.append(("Avg Price",    str(result["avgPrice"])))

    console.print(_make_kv_table("Order Result", result_rows, color="green"))
    console.print()

    # ------------------------------------------------------------------
    # 5. Success banner
    # ------------------------------------------------------------------
    _print_success(
        "Order Placed Successfully",
        f"Order {result['orderId']} | {result['status']}",
    )


# ---------------------------------------------------------------------------
# Command: ping
# ---------------------------------------------------------------------------


@app.command()
def ping() -> None:
    """
    Verify connectivity to the [bold cyan]Binance Futures Testnet[/].

    Prints a green success panel on success or a red error panel if the
    Testnet is unreachable.
    """
    assert _client is not None

    try:
        _client.ping()
        _print_success("Testnet Reachable", "Successfully connected to https://testnet.binancefuture.com")
    except BotException as exc:
        _print_error("Connection Failed", str(exc))
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# Command: balance
# ---------------------------------------------------------------------------


@app.command()
def balance() -> None:
    """
    Display current [bold cyan]Binance Futures Testnet[/] account balances.

    Renders a Rich table showing each asset with a non-zero balance,
    including total balance, available balance, and unrealised PnL.
    """
    assert _client is not None

    try:
        balances = _client.get_account_balance()
    except BotException as exc:
        _print_error("Balance Fetch Failed", str(exc))
        raise typer.Exit(code=1)

    # Filter to non-zero balances to avoid walls of zeros
    non_zero = [b for b in balances if float(b.get("balance", 0)) != 0]

    if not non_zero:
        console.print("[yellow]  No non-zero balances found in the Testnet account.[/]")
        return

    table = Table(
        title="[bold cyan]Futures Account Balances[/]",
        box=box.ROUNDED,
        border_style="cyan",
        header_style="bold cyan",
        show_lines=True,
    )
    table.add_column("Asset",             style="bold white",  no_wrap=True)
    table.add_column("Total Balance",     style="bright_white", justify="right")
    table.add_column("Available Balance", style="bright_green", justify="right")
    table.add_column("Unrealised PnL",    justify="right")

    for b in non_zero:
        pnl = float(b.get("crossUnPnl", b.get("unrealizedProfit", 0)))
        pnl_str = f"[green]+{pnl:.6f}[/]" if pnl >= 0 else f"[red]{pnl:.6f}[/]"
        table.add_row(
            b.get("asset", "?"),
            b.get("balance", "N/A"),
            b.get("availableBalance", "N/A"),
            pnl_str,
        )

    console.print()
    console.print(table)
    console.print()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app()
