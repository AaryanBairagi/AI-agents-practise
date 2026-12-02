
import yfinance as yf

ticker = "AAPL"

stock = yf.Ticker(ticker)

history = stock.history(
    period="1y",
    interval="1d"
)

print("\nHistorical stock data:")
print(history.tail())

print("\nNumber of records:", len(history))
print("\nAvailable columns:", history.columns.tolist())

if history.empty:
    print("\nERROR: No historical data retrieved!")
else:
    print("\nSUCCESS: Historical data retrieved!")
