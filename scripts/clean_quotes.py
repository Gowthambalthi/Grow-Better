with open('src/scalping-app.jsx', 'r', encoding='utf-8') as f:
    text = f.read()

# Replace any literal backslash-quote with plain quote
text = text.replace('\\"', '"')

with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
    f.write(text)

print("Quotes cleaned successfully!")
