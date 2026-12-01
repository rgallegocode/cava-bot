"""The data that makes the bulletin useful: the Python-built price block, trend signals, news sources and calendar."""
from datetime import date

from conftest import FakeResponse, FakeTicker

from tools import economic_calendar, market_data, market_trend, news


class EuroTicker(FakeTicker):
    fast_info = {"currency": "EUR"}


def _euro_tickers(monkeypatch, closes):
    monkeypatch.setattr(market_data.yf, "Ticker", lambda ticker: EuroTicker(closes))


# FakeTicker's last close is Tuesday 2026-10-20
def test_portfolio_block_uses_spanish_format_and_euros(monkeypatch):
    _euro_tickers(monkeypatch, [1000.0, 1010.0, 1020.0, 1030.0, 1040.0, 1234.5])

    block = market_data.format_portfolio_block(date(2026, 10, 21))
    lines = block.splitlines()

    assert lines[0] == "📊 *Cartera Cava*"
    assert lines[1] == "• MSCI World: 1.234,50 € | día: +18,70 % | semana: +23,45 % 📈"
    assert [line.split(":")[0] for line in lines[1:]] == ["• MSCI World", "• Emergentes", "• Bitcoin"]


def test_portfolio_block_marks_tiny_moves_as_flat(monkeypatch):
    _euro_tickers(monkeypatch, [100.0, 100.1])

    assert market_data.format_portfolio_block(date(2026, 10, 21)).splitlines()[1].endswith("➖")


def test_portfolio_block_labels_an_old_close_with_its_session(monkeypatch):
    # On Monday 26/10 the latest close is still Tuesday 20/10: it must not be presented as "día"
    _euro_tickers(monkeypatch, [100.0, 99.0])

    line = market_data.format_portfolio_block(date(2026, 10, 26)).splitlines()[1]

    assert "sesión mar 20/10: -1,00 %" in line
    assert "día:" not in line


def test_portfolio_block_on_saturday_shows_the_week_and_on_sunday_only_bitcoin(monkeypatch):
    _euro_tickers(monkeypatch, [100.0, 101.0, 102.0, 103.0, 104.0, 110.0])

    saturday = market_data.format_portfolio_block(date(2026, 10, 24)).splitlines()
    sunday = market_data.format_portfolio_block(date(2026, 10, 25)).splitlines()

    assert saturday[0] == "📊 *Balance de la semana*"
    assert saturday[1] == "• MSCI World: 110,00 € | semana: +10,00 % 📈"
    assert len(sunday) == 3 and sunday[1].startswith("• Bitcoin:")
    assert "sin cambios desde el cierre del viernes" in sunday[2]


def test_portfolio_block_survives_a_failed_quote(monkeypatch):
    _euro_tickers(monkeypatch, [])

    assert "• MSCI World: sin datos hoy" in market_data.format_portfolio_block(date(2026, 10, 21))


def test_trend_reports_a_recent_cross_above_the_sma200(fake_ticker):
    closes = [200 - i * 0.2 for i in range(245)] + [220.0] * 5  # long decline, then a jump in the last week
    fake_ticker(market_trend, closes)

    result = market_trend.assess_market_trend(ticker="BTC-EUR")

    assert "NEW SIGNALS" in result
    assert "price crossed above the SMA200" in result


def test_trend_reports_a_drawdown_past_ten_percent(fake_ticker):
    closes = [100.0 + i for i in range(200)] + [299.0] * 45 + [260.0] * 5
    fake_ticker(market_trend, closes)

    assert "fell more than 10% from the 52-week high" in market_trend.assess_market_trend(ticker="X")


def test_trend_without_changes_has_no_signals(fake_ticker):
    fake_ticker(market_trend, [100 + i * 0.5 for i in range(250)])

    assert "No new signals." in market_trend.assess_market_trend(ticker="X")


def test_news_searches_the_financial_press_first_and_falls_back(monkeypatch):
    monkeypatch.setenv("NEWS_API_KEY", "test")
    calls = []

    def fake_get(url, params, timeout):
        calls.append(dict(params))
        articles = [] if "domains" in params else [{"title": "Headline", "description": "d", "source": {"name": "X"}}]
        return FakeResponse({"status": "ok", "articles": articles})

    monkeypatch.setattr(news.requests, "get", fake_get)

    result = news.get_financial_news(query="bitcoin", language="es")

    assert calls[0]["domains"] == news.TRUSTED_DOMAINS["es"]
    assert "domains" not in calls[1]
    assert "Headline" in result


def test_calendar_returns_only_the_coming_events(tmp_path):
    calendar = tmp_path / "calendar.yaml"
    calendar.write_text(
        "events:\n"
        "  - {date: 2026-12-17, name: BCE}\n"
        "  - {date: 2026-12-09, name: Fed}\n"
        "  - {date: 2026-11-01, name: Pasado}\n"
        "  - {date: 2027-01-27, name: Lejano}\n",
        encoding="utf-8",
    )

    events = economic_calendar.upcoming_events(date(2026, 12, 9), days=10, path=calendar)

    assert events == [(date(2026, 12, 9), "Fed"), (date(2026, 12, 17), "BCE")]


def test_bundled_calendar_is_valid():
    assert economic_calendar.upcoming_events(date(2026, 12, 1), days=400)
