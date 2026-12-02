with open('common/market/angelMultiFeedManager.js', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i, l in enumerate(lines):
    if 'console.log([angelMultiFeedManager]' in l:
        lines[i] = "      console.log('[angelMultiFeedManager] Subscribed ' + newTokens.length + ' stock tokens to WebSocket 2:', newTokens.slice(0, 10));\n"
        break

with open('common/market/angelMultiFeedManager.js', 'w', encoding='utf-8') as f:
    lines = f.writelines(lines)

print('Fixed.')
