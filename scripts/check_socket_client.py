with open('data/volumelens_dump/assets/socket-BnI8VOnR.js', 'r', encoding='utf-8') as f:
    sock_text = f.read()

print('--- socket-BnI8VOnR.js ---')
print(sock_text[:1500])

with open('data/volumelens_dump/assets/useLiveQuotes-z0KDSvEx.js', 'r', encoding='utf-8') as f:
    quotes_text = f.read()

print('\n--- useLiveQuotes-z0KDSvEx.js ---')
print(quotes_text[:1500])
