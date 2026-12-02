
import pandas as pd
import yfinance as yf
from crewai.tools import BaseTool
from pydantic import BaseModel, Field


class StockDataInput(BaseModel):
    ticker: str = Field(
        ...,
        description="Stock ticker symbol, e.g. AAPL, NVDA, MSFT."
    )


class GetStockDataTool(BaseTool):
    name: str = "Get Stock Data"

    description: str = (
        "Retrieve one year of historical stock prices and volume, "
        "calculate SMA, RSI, MACD, returns and volume metrics, "
        "and retrieve recent financial news."
    )

    args_schema: type[BaseModel] = StockDataInput

    def _run(self, ticker: str) -> str:

        stock = yf.Ticker(ticker)

        # 1. Retrieve historical daily stock data
        history = stock.history(
            period="1y",
            interval="1d"
        )

        if history.empty:
            return f"No historical data available for {ticker}."

        close = history["Close"]
        volume = history["Volume"]

        company_name = stock.info.get("longName", ticker)

        # 2. Simple Moving Averages
        sma_20 = close.rolling(window=20).mean()
        sma_50 = close.rolling(window=50).mean()
        sma_200 = close.rolling(window=200).mean()

        # 3. Relative Strength Index (RSI)
        delta = close.diff()

        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        avg_gain = gain.ewm(
            alpha=1/14,
            min_periods=14,
            adjust=False
        ).mean()

        avg_loss = loss.ewm(
            alpha=1/14,
            min_periods=14,
            adjust=False
        ).mean()

        rs = avg_gain / avg_loss.replace(0, float("nan"))

        rsi = 100 - (100 / (1 + rs))

        rsi = rsi.mask(
            (avg_loss == 0) & (avg_gain > 0),
            100
        )

        # 4. MACD (12, 26, 9)
        ema_12 = close.ewm(
            span=12,
            adjust=False
        ).mean()

        ema_26 = close.ewm(
            span=26,
            adjust=False
        ).mean()

        macd = ema_12 - ema_26

        signal = macd.ewm(
            span=9,
            adjust=False
        ).mean()

        histogram = macd - signal

        # 5. Latest available market values
        latest_close = close.iloc[-1]
        previous_close = close.iloc[-2]

        daily_change = (
            (latest_close - previous_close)
            / previous_close
        ) * 100

        total_return = (
            (latest_close - close.iloc[0])
            / close.iloc[0]
        ) * 100

        latest_date = history.index[-1].strftime("%Y-%m-%d")

        # 6. Latest technical indicator values
        latest_sma20 = sma_20.iloc[-1]
        latest_sma50 = sma_50.iloc[-1]
        latest_sma200 = sma_200.iloc[-1]

        latest_rsi = rsi.iloc[-1]

        latest_macd = macd.iloc[-1]
        latest_signal = signal.iloc[-1]
        latest_histogram = histogram.iloc[-1]

        # 7. Volume analysis
        latest_volume = volume.iloc[-1]
        avg_volume_20 = volume.rolling(20).mean().iloc[-1]

        if avg_volume_20 and avg_volume_20 != 0:
            volume_ratio = latest_volume / avg_volume_20
        else:
            volume_ratio = float("nan")

        # 8. Price range reference levels
        support_20 = history["Low"].tail(20).min()
        resistance_20 = history["High"].tail(20).max()

        support_52w = history["Low"].min()
        resistance_52w = history["High"].max()

        # 9. Recent news
        try:
            news = stock.news[:8]
            headlines = []

            for item in news:
                title = item.get("content", {}).get("title", "")

                if title:
                    headlines.append(f"- {title}")

            news_text = "\n".join(headlines)

            if not news_text:
                news_text = "No recent headlines available."

        except Exception as error:
            news_text = f"News retrieval failed: {error}"

        # 10. Construct structured output
        report = f"""
STOCK DATA REPORT
=================

Company: {company_name}
Ticker: {ticker}
Latest observation date: {latest_date}

PRICE INFORMATION
-----------------
Latest closing price: {latest_close:.2f}
Previous closing price: {previous_close:.2f}
Daily change: {daily_change:.2f}%
One-year price return: {total_return:.2f}%

MOVING AVERAGES
---------------
SMA 20: {latest_sma20:.2f}
SMA 50: {latest_sma50:.2f}
SMA 200: {latest_sma200:.2f}

RELATIVE STRENGTH INDEX
----------------------
RSI 14: {latest_rsi:.2f}

MACD
----
MACD: {latest_macd:.4f}
Signal Line: {latest_signal:.4f}
Histogram: {latest_histogram:.4f}

VOLUME ANALYSIS
---------------
Latest volume: {latest_volume:,.0f}
20-day average volume: {avg_volume_20:,.0f}
Volume / Average Volume Ratio: {volume_ratio:.2f}

PRICE RANGE REFERENCE LEVELS
----------------------------
20-day lowest price: {support_20:.2f}
20-day highest price: {resistance_20:.2f}
52-week lowest price: {support_52w:.2f}
52-week highest price: {resistance_52w:.2f}

RECENT NEWS
-----------
{news_text}

DATA INFORMATION
----------------
Historical observations: {len(history)}
Retrieved using Yahoo Finance.
Indicators are calculated from retrieved historical data.
Price range levels are reference extremes, not confirmed support
or resistance levels.
"""

        return report
