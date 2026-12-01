import pandas as pd
import yfinance as yf
from smolagents import tool

# Signals are what changed recently, so the reader learns about a cross the week it happens, not months later
SIGNAL_LOOKBACK = 5  # sessions
DRAWDOWN_LEVELS = (-10, -20)  # correction and bear-market thresholds, in % from the 52-week high


def recent_signals(close: pd.Series, lookback: int = SIGNAL_LOOKBACK) -> list[str]:
    """Events of the last `lookback` sessions: price crossing the SMA50/SMA200, a new golden/death cross or the
    drawdown breaking -10%/-20%. Compares today with `lookback` sessions ago, so it needs no stored state."""
    if len(close) < 200 + lookback:
        return []
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()
    drawdown = (close / close.cummax() - 1) * 100
    now, then = -1, -1 - lookback
    signals = []
    for label, sma in (("SMA200", sma200), ("SMA50", sma50)):
        if (close.iloc[then] > sma.iloc[then]) != (close.iloc[now] > sma.iloc[now]):
            direction = "above" if close.iloc[now] > sma.iloc[now] else "below"
            signals.append(f"price crossed {direction} the {label}")
    if (sma50.iloc[then] > sma200.iloc[then]) != (sma50.iloc[now] > sma200.iloc[now]):
        signals.append("new golden cross" if sma50.iloc[now] > sma200.iloc[now] else "new death cross")
    for level in DRAWDOWN_LEVELS:
        if drawdown.iloc[then] > level >= drawdown.iloc[now]:
            signals.append(f"fell more than {abs(level)}% from the 52-week high")
        elif drawdown.iloc[then] <= level < drawdown.iloc[now]:
            signals.append(f"recovered above {level}% from the 52-week high")
    return signals


@tool
def assess_market_trend(ticker: str = "URTH") -> str:
    """Classifies an asset as Bull or Bear market using technical data: last close vs. its 50-day and 200-day simple moving averages, golden/death cross and distance from the 52-week high. Also reports NEW SIGNALS of the last 5 sessions (SMA crosses, golden/death cross, drawdown past -10%/-20%).
    Args:
        ticker: Yahoo Finance ticker symbol to analyse, e.g. 'IWDA.AS' (MSCI World in EUR), 'EMIM.AS' (emerging markets in EUR), '^GSPC' (S&P 500), 'BTC-EUR'. Defaults to 'URTH'.
    """
    try:
        close = yf.Ticker(ticker).history(period="1y")["Close"]
    except Exception as e:
        return f"Error fetching price history for {ticker}: {e}"
    if len(close) < 200:
        return f"Not enough history for {ticker} ({len(close)} sessions) to compute the SMA200."

    last = close.iloc[-1]
    sma50 = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    high_52w = close.max()
    drawdown = (last - high_52w) / high_52w * 100

    # Bull: price and SMA50 above the SMA200, and not down 20% or more from the 52-week high
    if last > sma200 and sma50 > sma200 and drawdown > -20:
        regime = "🐂 BULL MARKET"
    elif last < sma200 and sma50 < sma200:
        regime = "🐻 BEAR MARKET"
    else:
        regime = "⚖️ MIXED / SIDEWAYS TREND"

    signals = recent_signals(close)
    cross = "golden cross (SMA50 > SMA200)" if sma50 > sma200 else "death cross (SMA50 < SMA200)"
    return (
        f"{ticker}: {regime}. Close {last:,.2f} | SMA50 {sma50:,.2f} | SMA200 {sma200:,.2f} | {cross} | "
        f"{drawdown:+.2f}% from the 52-week high ({high_52w:,.2f}). "
        + (f"NEW SIGNALS (last {SIGNAL_LOOKBACK} sessions): {'; '.join(signals)}." if signals else "No new signals.")
    )
