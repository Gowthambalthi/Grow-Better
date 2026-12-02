import subprocess

res = subprocess.run(
    ["git", "show", "d2a413e3244d504637e3c9e3dd81ebf958b9d79a:public/board.html"],
    capture_output=True,
    text=True,
    cwd="."
)
orig_html = res.stdout
print("Original board.html length:", len(orig_html))
with open("data/orig_board.html", "w", encoding="utf-8") as f:
    f.write(orig_html)
print("Saved to data/orig_board.html")
