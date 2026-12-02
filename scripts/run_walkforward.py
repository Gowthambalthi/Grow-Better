import sys, time
from backend_py.engine import walkforward as wf

wf.STATE.update({"running": False})
r = wf.start_run()
print("start", r, flush=True)
deadline = time.time() + 3600
while time.time() < deadline:
    time.sleep(5)
    if not wf.STATE["running"]:
        break
print("DONE", wf.STATE, flush=True)
