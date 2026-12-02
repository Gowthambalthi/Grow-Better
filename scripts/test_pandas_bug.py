import pandas as pd
import numpy as np

# Create sample df with 2 symbols
df = pd.DataFrame({
    'SYMBOL': ['A', 'A', 'A', 'B', 'B', 'B'],
    'CLOSE': [10, 12, 14, 100, 105, 110]
}, index=[10, 20, 30, 40, 50, 60]) # non-trivial index

res_bad = df.groupby('SYMBOL')['CLOSE'].rolling(2).mean().reset_index(drop=True)
print("Bad assignment target:")
print(res_bad)
print("If assigned to df:")
df['SMA_BAD'] = res_bad
print(df)
