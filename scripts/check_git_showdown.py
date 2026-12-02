import subprocess

res = subprocess.run(
    ["git", "log", "-S", "showdownTbody", "-p", "--max-count=2"],
    capture_output=True,
    text=True,
    cwd="."
)
print("Git log output length:", len(res.stdout))
print(res.stdout[:2500])
