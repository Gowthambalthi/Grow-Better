with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

# find all tab definitions in MarketPulse
import re
tabs = re.findall(r'\{id:["\']([^"\']+)["\'],label:["\']([^"\']+)["\']\}', content)
print('Tabs in MarketPulse:', tabs)

# find tab conditional rendering (e.g. b === "..." or activeTab === "...")
render_cases = set(re.findall(r'[a-zA-Z0-9_$]+===["\']([a-zA-Z0-9_\-]+)["\']', content))
print('Render cases:', render_cases)
