with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    code = f.read()

old_grid = '''      className: "top5-catalyst-row",
      style: {
        display: "grid",
        gridTemplateColumns: "repeat(8, minmax(0, 1fr))",
        gridAutoFlow: "column",
        gap: "10px",
        width: "100%",
        marginBottom: "24px",
        boxSizing: "border-box"
      }'''

new_grid = '''      className: "top5-catalyst-row",
      style: {
        display: "grid",
        gridTemplateColumns: "repeat(5, minmax(0, 1fr))",
        gap: "12px",
        width: "100%",
        marginBottom: "24px",
        boxSizing: "border-box"
      }'''

if old_grid in code:
    code = code.replace(old_grid, new_grid, 1)
    print("Replaced grid")
else:
    print("old_grid not matched")

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.write(code)
