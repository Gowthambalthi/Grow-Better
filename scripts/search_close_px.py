import os

for root, dirs, files in os.walk('backend_py'):
    for f in files:
        if f.endswith('.py'):
            p = os.path.join(root, f)
            with open(p, 'r', encoding='utf-8') as fp:
                content = fp.read()
            if '"close": px' in content or "'close': px" in content:
                print('Found in', p)
