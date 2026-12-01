from datetime import date

import pandas as pd
import yfinance as yf
from smolagents import tool

# Euro-denominated UCITS ETFs (Euronext Amsterdam) and Bitcoin in euros: the bulletin reader invests in EUR, so the
# daily change must not include the EUR/USD move that US-listed ETFs (URTH, VWO) would add
DEFAULT_ASSETS = {
    "MSCI World": "IWDA.AS",
    "Emergentes": "EMIM.AS",
    "Bitcoin": "BTC-EUR",
}
CRYPTO_TICKERS = {"BTC-EUR"}  # trade 24/7, so they have a fresh close every day, weekends included

# A daily move smaller than this is noise: it gets a neutral marker instead of 📈/📉
NOISE_THRESHOLD = 0.2
SPANISH_WEEKDAYS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _currency(asset) -> str:
    """Quote currency of the asset (e.g. 'USD'), so the LLM never has to guess it."""
    try:
        return " " + asset.fast_info["currency"]
    except Exception:
        return ""


def _quote_line(name: str, ticker: str, period: str = "5d") -> str:
    """Returns one line with the latest close and the change vs. the previous close."""
    try:
        asset = yf.Ticker(ticker)
        history = asset.history(period=period)
        if history.empty:
            return f"- {name} ({ticker}): no data. Is the ticker valid?"
        last_close = history["Close"].iloc[-1]
        price = f"{last_close:,.2f}{_currency(asset)}"
        if len(history) >= 2:
            prev_close = history["Close"].iloc[-2]
            change = ((last_close - prev_close) / prev_close) * 100
            line = f"- {name} ({ticker}): {price} ({change:+.2f}% vs. previous close)"
        else:
            # Only one session available (weekend/holiday)
            line = f"- {name} ({ticker}): {price} (market closed / no change)"
        if len(history) >= 3:
            first_close = history["Close"].iloc[0]
            period_change = ((last_close - first_close) / first_close) * 100
            line += f" | {period_change:+.2f}% over {period}"
        return line + f" | date: {history.index[-1].date()}"
    except Exception as e:
        return f"- {name} ({ticker}): error fetching data ({e})"


@tool
def get_asset_quote(ticker: str, period: str = "5d") -> str:
    """Gets the latest closing price of a stock, ETF, index or crypto from Yahoo Finance, its change vs. the previous close and its change over the requested period.
    Args:
        ticker: Yahoo Finance ticker symbol, e.g. 'AAPL', 'URTH', '^GSPC' (S&P 500), '^IBEX', 'BTC-USD', 'EURUSD=X'.
        period: History window to compute the period change: '5d', '1mo', '3mo', '6mo', '1y', 'ytd'. Defaults to '5d'.
    """
    return _quote_line(ticker, ticker, period)


def fetch_snapshot(ticker: str) -> dict | None:
    """Latest close, change vs. the previous close, change vs. one week earlier and the close date (None if no data).

    Raises on network errors so callers decide how to report them.
    """
    asset = yf.Ticker(ticker)
    history = asset.history(period="1mo")
    if history.empty:
        return None
    closes = history["Close"]
    last_close = closes.iloc[-1]
    data = {
        "price": float(last_close),
        "currency": _currency(asset).strip(),
        "day": None,
        "week": None,
        "date": closes.index[-1].date(),
    }
    if len(closes) >= 2:
        data["day"] = float((last_close / closes.iloc[-2] - 1) * 100)
    # Last close at least 7 calendar days before the latest one: a true week for ETFs and for 24/7 Bitcoin alike
    week_ago = closes[closes.index <= closes.index[-1] - pd.Timedelta(days=7)]
    if not week_ago.empty:
        data["week"] = float((last_close / week_ago.iloc[-1] - 1) * 100)
    return data


def _snapshot_line(name: str, ticker: str) -> str:
    """One line with the latest close, the change vs. the previous close and the change vs. one week earlier."""
    try:
        data = fetch_snapshot(ticker)
    except Exception as e:
        return f"- {name} ({ticker}): error fetching data ({e})"
    if data is None:
        return f"- {name} ({ticker}): no data"
    currency = f" {data['currency']}" if data["currency"] else ""
    line = f"- {name} ({ticker}): {data['price']:,.2f}{currency}"
    if data["day"] is not None:
        line += f" | day: {data['day']:+.2f}%"
    if data["week"] is not None:
        line += f" | week: {data['week']:+.2f}%"
    return line + f" | close date: {data['date']}"


def _es_number(value: float, decimals: int = 2) -> str:
    """Spanish number format: 1.234,56"""
    return f"{value:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _es_percent(value: float) -> str:
    return ("+" if value >= 0 else "") + _es_number(value) + " %"


def _trend_emoji(change: float | None) -> str:
    if change is None or abs(change) < NOISE_THRESHOLD:
        return "➖"
    return "📈" if change > 0 else "📉"


def _session_label(close_date: date, today: date) -> str:
    """'día' when the close is from today or yesterday; otherwise the session date, e.g. 'sesión vie 27/11' on a Monday."""
    if (today - close_date).days <= 1:
        return "día"
    return f"sesión {SPANISH_WEEKDAYS[close_date.weekday()]} {close_date:%d/%m}"


def _portfolio_line(name: str, data: dict, today: date, show_day: bool, emoji_on: str) -> str:
    symbol = "€" if data["currency"] == "EUR" else data["currency"]
    parts = [f"• {name}: {_es_number(data['price'])} {symbol}".rstrip()]
    if show_day and data["day"] is not None:
        parts.append(f"{_session_label(data['date'], today)}: {_es_percent(data['day'])}")
    if data["week"] is not None:
        parts.append(f"semana: {_es_percent(data['week'])}")
    return " | ".join(parts) + " " + _trend_emoji(data[emoji_on])


def format_portfolio_block(today: date) -> str:
    """The bulletin's price block, built in Python so the numbers and their format never depend on the LLM.

    Weekdays: price, day and week change. Saturday: the weekly balance (ETFs show Friday's close, so no day change).
    Sunday: only Bitcoin, since the ETFs have not moved since Saturday's bulletin.
    """
    weekday = today.weekday()
    lines = ["📊 *Cartera Cava*" if weekday < 5 else "📊 *Balance de la semana*"]
    for name, ticker in DEFAULT_ASSETS.items():
        crypto = ticker in CRYPTO_TICKERS
        if weekday == 6 and not crypto:
            continue
        try:
            data = fetch_snapshot(ticker)
        except Exception:
            data = None
        if data is None:
            lines.append(f"• {name}: sin datos hoy")
            continue
        show_day = weekday < 5 or crypto
        lines.append(_portfolio_line(name, data, today, show_day, "day" if show_day else "week"))
    if weekday == 6:
        lines.append("_ETFs sin cambios desde el cierre del viernes._")
    return "\n".join(lines)


@tool
def get_market_snapshot() -> str:
    """Gets the latest close, the daily change and the 1-week change of Cava Bot's reference assets, all in EUR: MSCI World (IWDA.AS), Emerging Markets (EMIM.AS) and Bitcoin (BTC-EUR). Use it for the daily market report.
    """
    lines = [_snapshot_line(name, ticker) for name, ticker in DEFAULT_ASSETS.items()]
    return "📊 REAL MARKET DATA:\n" + "\n".join(lines)
