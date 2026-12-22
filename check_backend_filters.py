from backend_py.engine.full_app_endpoints import api_custom_scanner_filters

f_data = api_custom_scanner_filters()
ids = []
for cat, lst in f_data['filters'].items():
    for f in lst:
        ids.append(f['id'])
print("Total filter IDs in backend:", len(ids))
print("Sample filter IDs:", ids)
for check in ['breakout_detected', 'volume_ratio', 'price_change_pct', 'price_near_52w_high', 'volume_surge', 'near_52w_high']:
    print(check, "in backend filters:", check in ids)
