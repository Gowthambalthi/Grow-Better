import pandas as pd

df = pd.DataFrame({
    'SYMBOL': ['A', 'A', 'A', 'B', 'B', 'B'],
    'CLOSE': [10.0, 12.0, 14.0, 100.0, 105.0, 110.0]
}, index=[10, 20, 30, 40, 50, 60])

df['SMA_CORRECT'] = df.groupby('SYMBOL')['CLOSE'].transform(lambda s: s.rolling(2, min_periods=1).mean())
print(df)
