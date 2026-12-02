import urllib.request
import re
import json
import os

url = "https://volumelens.com/stocks/infy/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})

os.makedirs("data/volumelens_dump", exist_ok=True)

try:
    with urllib.request.urlopen(req) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
        with open("data/volumelens_dump/infy.html", "w", encoding="utf-8") as f:
            f.write(html)
        print("Saved data/volumelens_dump/infy.html, length:", len(html))
        
        # Extract title and headings
        titles = re.findall(r"<title>(.*?)</title>", html)
        print("Title:", titles)
        
        # Check script tags
        scripts = re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html)
        print("Scripts:", scripts)
        
        # Check link tags (CSS, etc)
        css = re.findall(r'<link[^>]+href=["\']([^"\']+\.css[^"\']*)["\']', html)
        print("CSS:", css)
        
        # Check Next.js data or inline state
        next_data = re.findall(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html)
        if next_data:
            print("Next.js __NEXT_DATA__ found, length:", len(next_data[0]))
            with open("data/volumelens_dump/infy_next_data.json", "w", encoding="utf-8") as f:
                f.write(next_data[0])

except Exception as e:
    print("Fetch error:", e)
