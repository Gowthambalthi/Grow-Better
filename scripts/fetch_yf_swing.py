import yfinance as yf
import json

symbols = ['KTKBANK', 'DCBBANK', 'FEDERALBNK', 'BHEL', 'HAL', 'PNBHOUSING', 'SHRIRAMFIN', 'MANKIND']
tickers = [f"{s}.NS" for s in symbols]

print("Fetching latest daily/live prices from yfinance for:", tickers)
try:
    data = yf.download(tickers, period='5d', interval='1d', progress=False)
    closes = data['Close']
    print("\nLatest Closes:")
    print(closes.tail(3))
except Exception as e:
    print("Error fetching yfinance:", e)
