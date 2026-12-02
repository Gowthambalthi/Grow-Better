import pickle

with open('data/nse_bhav/delivery_daily.pkl', 'rb') as f:
    d = pickle.load(f)

# Inspect keys
sample_keys = list(d.keys())[:10]
print("Sample keys:", sample_keys)
first_key = sample_keys[0]
print("First value:", d[first_key])
