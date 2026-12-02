import subprocess

res = subprocess.run(
    ["git", "log", "-S", "showdownHead", "-p", "--max-count=1"],
    capture_output=True,
    text=True,
    cwd="."
)
lines = res.stdout.split('\n')
for i, line in enumerate(lines):
    if 'showdownHead' in line or 'showdownTbody' in line:
        print('\n'.join(lines[max(0, i-30):min(len(lines), i+30)]))
        break
