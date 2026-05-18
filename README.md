# Binance Futures Testnet Trading Bot

A Python CLI trading bot for the **Binance Futures Testnet**. It accepts order parameters from the command line, validates them locally, shows a pre-submission summary, asks for confirmation, and then submits the order via the Binance Futures API. All activity is logged to a rotating file and to the terminal. No real money is ever at risk — the bot is hard-coded to the Testnet only.

---

## Project Structure

```
trading/
├── bot/
│   ├── __init__.py          # Package exports
│   ├── client.py            # BinanceClient wrapper + BotException
│   ├── orders.py            # Validate → submit → normalise result
│   ├── validators.py        # Local + exchange filter validation
│   └── logging_config.py   # Rotating file + console logging setup
├── cli.py                   # Typer CLI entry point
├── pyproject.toml           # Package metadata + console_scripts entry point
├── .env.example             # Credential template
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Clone the repository

```bash
git clone <repo-url>
cd trading
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
```

```bash
# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure credentials

```bash
cp .env.example .env
```

Open `.env` and fill in your Testnet keys:

```env
BINANCE_API_KEY=your_testnet_api_key_here
BINANCE_API_SECRET=your_testnet_api_secret_here
```

> **Never commit `.env` to version control.**

### 5. Get Testnet API keys

1. Go to [https://testnet.binancefuture.com](https://testnet.binancefuture.com)
2. Log in with a GitHub account (no KYC required).
3. Navigate to **API Management** in the top-right menu.
4. Click **Create API** — copy both the key and secret immediately (the secret is shown only once).
5. Paste them into your `.env` file.

### 6. Get Testnet funds

Fresh Testnet accounts start with 0 USDT. MARKET orders will fail with an
"insufficient balance" error until you add virtual funds:

1. Log in to [https://testnet.binancefuture.com](https://testnet.binancefuture.com)
2. Click **Assets** (top navigation bar) → **Futures**
3. Click **Get USDT** or use the faucet button on the dashboard to credit virtual USDT.
4. Verify the balance was credited:

```bash
python cli.py balance
```

You only need to do this once per Testnet account.

---

## Running the Bot

### Verify connectivity first

```bash
python cli.py ping
```

### Check account balance

```bash
python cli.py balance
```

### Place a MARKET BUY order

```bash
python cli.py order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001
```

### Place a LIMIT SELL order

```bash
python cli.py order --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.001 --price 70000
```

### Get help on any command

```bash
python cli.py --help
python cli.py order --help
```

### Alternative: use the installed entry point

After running `pip install -e .` the `trading-bot` command becomes available
directly on your PATH:

```bash
trading-bot order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001
```

---

## Expected Output

### Pre-submission summary

Before sending any order the bot prints a table of the parameters you supplied and asks for confirmation:

```
╭──────────────────── Order Summary ────────────────────╮
│ Field      │ Value                                     │
│────────────│───────────────────────────────────────────│
│ Symbol     │ BTCUSDT                                   │
│ Side       │ BUY                                       │
│ Type       │ MARKET                                    │
│ Quantity   │ 0.001                                     │
│ Price      │ MARKET (best available)                   │
╰───────────────────────────────────────────────────────╯

  Place this order? [y/N]:
```

Typing `n` (or pressing Enter) cancels without touching the API.

### Successful order result

After confirmation and a successful API call:

```
╭──────────────────── Order Result ─────────────────────╮
│ Field         │ Value                                  │
│───────────────│────────────────────────────────────────│
│ Order ID      │ 3427896512                             │
│ Symbol        │ BTCUSDT                                │
│ Side          │ BUY                                    │
│ Type          │ MARKET                                 │
│ Status        │ FILLED                                 │
│ Executed Qty  │ 0.001                                  │
│ Avg Price     │ 67842.30                               │
╰───────────────────────────────────────────────────────╯

╭─ ✓ Order Placed Successfully ─╮
│  Order 3427896512 | FILLED    │
╰───────────────────────────────╯
```

### Validation error (no API call made)

```
╭─ ✗ Validation Error ────────────────────────────────────────────╮
│  A price is required for LIMIT orders. Provide a positive        │
│  number, e.g. --price 65000.                                     │
╰──────────────────────────────────────────────────────────────────╯
```

### API / network error

```
╭─ ✗ API Error ─────────────────────────────────────────────╮
│  Binance API error -2019: Margin is insufficient.          │
╰────────────────────────────────────────────────────────────╯
```

Raw Python tracebacks are never shown to the user.

---

## Logging

| Destination | Level | Format |
|---|---|---|
| `trading_bot.log` (project root) | `DEBUG` and above | `YYYY-MM-DD HH:MM:SS \| LEVEL \| module \| message` |
| Terminal (stderr) | `INFO` and above | `LEVEL \| message` |

The file rotates automatically when it reaches **5 MB**; up to **3 backup files** are kept (`trading_bot.log.1`, `trading_bot.log.2`, `trading_bot.log.3`).

**What gets logged:**

- Every validated order request (symbol, side, type, quantity, price) before submission
- The raw JSON response from the Binance API on success
- Order result summary (orderId, status, executedQty, avgPrice)
- Full error details including HTTP status code and Binance error message on any API failure
- Full exception tracebacks at `DEBUG` level (file only, not shown on console)
- Client initialisation, ping results, and credential load status

---

## Assumptions

1. **Testnet only.** The Binance Futures Testnet base URL (`https://testnet.binancefuture.com`) is hard-coded in `bot/client.py`. There is no flag to switch to production — this is intentional.
2. **USDT-margined perpetuals.** The bot targets USDT-margined futures pairs. Non-USDT symbols are accepted but trigger a warning log.
3. **Two order types.** Only `MARKET` and `LIMIT` are supported through the CLI. The underlying `BinanceClient.place_order()` also accepts `STOP`, `STOP_MARKET`, `TAKE_PROFIT`, and `TAKE_PROFIT_MARKET` if called directly from code.
4. **Exchange filter validation is partial.** `LOT_SIZE` (quantity step size, min/max) and `PRICE_FILTER` (tick size, min/max price) are validated against the exchange before submission. `MIN_NOTIONAL` is not checked — Binance will reject orders below notional and the bot surfaces the error message cleanly.
5. **10-second request timeout.** All API calls enforce a 10-second timeout. A `BotException` is raised if the Testnet does not respond within this window.
6. **Credentials in `.env`.** The bot uses `python-dotenv` to load credentials at import time. Credentials can also be passed directly to `BinanceClient(api_key=..., api_secret=...)` in code (e.g. for tests).
7. **Python 3.10+ required.** The codebase uses `X | Y` union syntax and other features available in Python 3.10 and above.
