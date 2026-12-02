import yfinance as yf

symbols = ['KTKBANK', 'DCBBANK', 'FEDERALBNK', 'BHEL', 'HAL', 'PNBHOUSING', 'SHRIRAMFIN', 'MANKIND', 'BOSCH-HCIL', 'SOLARA', 'EIMCOELECO', 'INDHOTEL']
tickers = [f"{s}.NS" for s in symbols]

data = yf.download(tickers, period='7d', interval='1d', progress=False)['Close']
print(data.to_string())
