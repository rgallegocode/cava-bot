"""Cava Bot daily bulletin: the agent researches the market with its tools, writes the report and sends it to Telegram.

Usage: python daily_bulletin.py   (DRY_RUN=1 prints it instead of sending it)
"""
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from agent import build_agent
from telegram_client import send_telegram
from tools.market_data import format_portfolio_block

# The LLM writes this marker where the price block goes; main() replaces it with numbers formatted in Python,
# so prices, decimal separators and currency symbols never depend on the model
PORTFOLIO_PLACEHOLDER = "[[CARTERA]]"
SPANISH_WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

# The bulletin is published in Spanish for a Spanish-speaking Telegram audience: the section titles below are part
# of the product, so they stay in Spanish while the instructions to the agent are in English.

# Shared by both tasks: how to gather the data and how to write it
_COMMON_RULES = """
Do NOT use web_search or visit_webpage unless get_financial_news returns an error: they waste steps on paywalled pages.

STEP 2 - Write the message and return it with final_answer. Do not gather more data, even if the news is weak:
work with what you have. Keep your Thought to one short line and the code to a single final_answer('''...''') call
with a triple-quoted string (no variables, no print): your whole output (Thought + code + message) is hard-capped
at 1,000 tokens, and a message cut off by that cap breaks the run, so stay within the length limit below.

RULES:
- The price block is inserted automatically: write the line [[CARTERA]] exactly where it goes and NEVER write the
  prices yourself, and do not repeat the price changes of the three assets in the text: the block already shows them
  (say "suben", "caen" or "Bitcoin lidera" instead).
- English "billion" is "mil millones" in Spanish: write "$5.78 billion" as "5,78 mil millones de dólares", keeping
  the same digits (never "5,78 M$" or "5.78000 M$").
- Every number must come from the tool results. If a quote failed, omit it; never estimate it.
- Every line must be useful to an investor in MSCI World, emerging markets and Bitcoin. Only report news that appears
  in the tool results. The news section gives the reader the big picture, so it can include macro, central bank,
  trade and geopolitical news that shapes the markets; skip lifestyle, celebrity and local politics. If no headline
  explains a big move, say so in one line instead of guessing the cause.
- NEVER invent cause and effect. Only add "→ asset" to a news item when the article itself mentions that market or
  asset; otherwise give the fact alone. Never claim a sector or theme (tech, AI, oil...) drove a move unless a
  headline says so.
- Your tone must match the numbers: if the three assets went up, it was a good day ("nos hemos librado de sus
  maldades") even if the news sounds gloomy. Do not call a move smaller than 0.2% a rise or a fall.
- If no news is relevant, say "Sin noticias que muevan tu cartera" in one line: that is useful information too.
- Dates: use today's date given at the top of this task. Never write "mañana" or "hoy" for an event without checking
  its date against today's.
- No generic filler ("los mercados estarán atentos", "volatilidad", "habrá que ver"), no investment disclaimer.
- Do not add any asset, index, currency or commodity other than the three in the snapshot.
- Telegram simple Markdown: *bold* only, no tables, no headings with #. Keep the whole message under 1,700 characters
  (the price block is added afterwards and does not count). Most of them belong to the news: keep the other sections short.
"""

# The news is where the reader gets the big picture: a headline alone is not enough to understand it
_NEWS_ITEM_FORMAT = """4-5 news items, most important first. Each item: an emoji, a *bold* headline
   of a few words, then 1-2 sentences with the context taken from the article description: what happened, the key figure
   and why it matters for the markets. Add "→ asset" only if the article mentions it."""

# Monday to Friday: the markets are open, so the report covers what moved and why
WEEKDAY_BULLETIN_TASK = """
Write today's market report for your Telegram followers: retail investors in euros who read it in 2 minutes before
the open and want to know what moved their assets, why, and what to watch. The report MUST be written in Spanish.

STEP 1 - Gather all the data in ONE single code block, printing every result:
- get_weather("Málaga")
- get_market_snapshot()
- assess_market_trend("IWDA.AS"), assess_market_trend("EMIM.AS") and assess_market_trend("BTC-EUR")
- get_financial_news(query='bolsa OR "Wall Street" OR BCE OR "Reserva Federal" OR inflación OR bitcoin', language="es")
- get_financial_news(query='stocks OR "Federal Reserve" OR ECB OR "emerging markets" OR bitcoin', language="en")
- get_upcoming_events(days=7)
""" + _COMMON_RULES + """
MANDATORY MESSAGE STRUCTURE:

☀️ El tiempo en Málaga: one short line with the real temperature and sky.

🎯 *La clave del día*: 1 sentence with THE main driver of the markets in the last 24h, ONLY if a headline
   explains it; otherwise state the move plainly (e.g. "Día plano: nada relevante movió tu cartera").

[[CARTERA]]

📰 *Resumen de las últimas 24h*: """ + _NEWS_ITEM_FORMAT + """

😈 *Las Maldades del Mercado*: 1 sentence on the worst of the day using your signature term ("maldades").
   If the day was good for the three assets, say clearly "hoy nos hemos librado de sus maldades".

🔮 *Tendencia y qué vigilar*:
   - One short line per asset (MSCI World, Emergentes, Bitcoin) with 🐂 / 🐻 / ⚖️ according to assess_market_trend
     and its distance from the 52-week high, e.g. "🐂 MSCI World: alcista, -1,4 % desde máximos".
   - 🚨 *Señal*: ONLY if assess_market_trend reports NEW SIGNALS, one line per signal in plain Spanish
     (e.g. "Bitcoin ha perdido su media de 200 sesiones"). It is the most important line: never skip a signal.
     If there are none, omit this line.
   - 👀 Qué vigilar: the events from get_upcoming_events with their day; if there are none, a catalyst from the news
     with an explicit date, or omit this line.

Return the whole message as a single string with final_answer.
"""

# Saturday and Sunday: stock markets are closed, so the report looks ahead to Monday's open
WEEKEND_BULLETIN_TASK = """
Today is the weekend and stock markets are closed. Write a short report for your Telegram followers: retail investors
in euros who want to know which of this weekend's news can move their assets when the markets open on Monday.
The report MUST be written in Spanish.

STEP 1 - Gather all the data in ONE single code block, printing every result:
- get_weather("Málaga")
- get_market_snapshot()
- get_financial_news(query='Fed OR BCE OR aranceles OR China OR geopolítica OR petróleo OR resultados OR bitcoin', language="es")
- get_financial_news(query='"Federal Reserve" OR ECB OR tariffs OR China OR geopolitics OR "oil prices" OR earnings OR bitcoin', language="en")
- get_upcoming_events(days=7)
""" + _COMMON_RULES + """
- The ETFs (MSCI World, Emergentes) show Friday's close: refer to them as the weekly balance, never as today's move.
  Bitcoin trades 24/7, so its day change is real.

MANDATORY MESSAGE STRUCTURE:

☀️ El tiempo en Málaga: one short line with the real temperature and sky.

🗓️ *Lo que puede mover la bolsa el lunes*: """ + _NEWS_ITEM_FORMAT + """
   If nothing relevant happened, say so in one line: a calm weekend is useful information too.

[[CARTERA]]

😈 *Las Maldades del Mercado*: 1 sentence on the main risk for Monday using your signature term ("maldades").
   If there is no clear threat, say "este fin de semana nos hemos librado de sus maldades".

👀 *Qué vigilar esta semana*: the events from get_upcoming_events with their day, plus at most one catalyst from the
   news with an explicit date; if there are none, omit this section.

Return the whole message as a single string with final_answer.
"""


def bulletin_task(today: date) -> str:
    """Weekday market report from Monday to Friday, a look-ahead to Monday's open on Saturday and Sunday.

    The task starts with today's date: without it the model guesses, and wrote "mañana" for an event happening that day.
    """
    header = f"Today is {SPANISH_WEEKDAYS[today.weekday()]} {today:%d/%m/%Y} (Spain)."
    if today.weekday() == 0:
        header += (
            " The ETF closes are from last Friday: never describe their changes as today's or yesterday's move,"
            " and the news window covers the whole weekend."
        )
    template = WEEKEND_BULLETIN_TASK if today.weekday() >= 5 else WEEKDAY_BULLETIN_TASK
    return header + "\n" + template


def insert_portfolio_block(message: str, block: str) -> str:
    """Puts the Python-built price block where the LLM left the placeholder, or after the first paragraph."""
    if PORTFOLIO_PLACEHOLDER in message:
        return message.replace(PORTFOLIO_PLACEHOLDER, block, 1).replace(PORTFOLIO_PLACEHOLDER, "")
    paragraphs = message.split("\n\n")
    paragraphs.insert(1, block)
    return "\n\n".join(paragraphs)


def main():
    print("\n--- Starting Cava Agent ---")
    # Retries on 429/503 are handled by the model wrapper (agent.RateLimitedLiteLLMModel)
    # The bulletin is read in Spain, so its day of the week decides the kind of report
    today = datetime.now(ZoneInfo("Europe/Madrid")).date()
    bulletin = str(build_agent().run(bulletin_task(today)))
    # When the agent runs out of steps and the fallback LLM call also fails, smolagents returns the error as the answer
    if bulletin.startswith("Error in generating final LLM output"):
        raise RuntimeError(bulletin)
    bulletin = insert_portfolio_block(bulletin, format_portfolio_block(today))
    if os.environ.get("DRY_RUN") == "1":
        print(bulletin)
    else:
        send_telegram(bulletin)
    print("--- Done ---\n")


if __name__ == "__main__":
    main()
