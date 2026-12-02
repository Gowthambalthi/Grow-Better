import re

files = [
    'data/volumelens_dump/assets/OrderFlow-79MJWPzI.js',
    'data/volumelens_dump/assets/OrderFlowV2-C698SF2D.js',
    'data/volumelens_dump/assets/DrawingToolbar-Dv-pDbmb.js',
    'data/volumelens_dump/assets/useChartSidePanel-WOV5hm6R.js'
]

classes = set()
for f in files:
    try:
        content = open(f, 'r', encoding='utf-8').read()
        found = re.findall(r'className:\s*"([^"]+)"', content)
        for c in found:
            for part in c.split():
                classes.add(part)
    except Exception as e:
        print(f, e)

tw_prefixes = ('text-', 'bg-', 'p-', 'px-', 'py-', 'm-', 'mx-', 'my-', 'mt-', 'mb-', 'ml-', 'mr-',
               'flex', 'grid', 'border', 'rounded', 'w-', 'h-', 'font-', 'items-', 'justify-',
               'gap-', 'top-', 'left-', 'right-', 'bottom-', 'z-', 'min-', 'max-', 'hover:',
               'active:', 'focus:', 'cursor-', 'transition', 'select-', 'overflow-', 'relative',
               'absolute', 'fixed', 'inset-', 'hidden', 'block', 'inline', 'tabular-nums',
               'whitespace-', 'leading-', 'tracking-', 'space-', 'duration-', 'animate-')

custom = [c for c in sorted(classes) if not any(c.startswith(p) for p in tw_prefixes)]
print(f"Total custom classes: {len(custom)}")
print("Custom classes:", custom)
