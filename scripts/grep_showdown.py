import subprocess

res = subprocess.run(
    ["git", "grep", "-n", "showdownTbody"],
    capture_output=True,
    text=True,
    cwd="."
)
print("git grep showdownTbody:")
print(res.stdout)
