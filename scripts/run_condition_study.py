import time
from backend_py.engine import condition_study as cs

t0 = time.time()
cs.run_foreground()
print("DONE", round(time.time() - t0, 1), cs.STATE, flush=True)
