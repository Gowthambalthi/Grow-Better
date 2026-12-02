with open('news/preMarketCatalysts.js', 'r', encoding='utf-8') as f1, open('common/news/preMarketCatalysts.js', 'r', encoding='utf-8') as f2:
    t1 = f1.read()
    t2 = f2.read()
    print("news/preMarketCatalysts.js length:", len(t1))
    print("common/news/preMarketCatalysts.js length:", len(t2))
    print("Are they identical?", t1 == t2)
