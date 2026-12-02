txt = open('data/volumelens_dump/assets/useChartSidePanel-WOV5hm6R.js', 'r', encoding='utf-8').read()
for s in ['AI ON', 'AI Mentor', 'AI Analysis', 'AI Market Eye', 'DeepView', 'Start AI Mentor', 'Run AI Analysis', 'Opens 9:15 AM IST', 'Run DeepView']:
    print(f"'{s}': {s in txt}")
