# Let's check git history of index-BoKXV38K.js to see what Pa was originally!
import subprocess
try:
    res = subprocess.run(['git', 'diff', 'HEAD~10', '--', 'data/volumelens_dump/assets/index-BoKXV38K.js'], capture_output=True, text=True)
    print('Git diff on index-BoKXV38K.js (first 1000 chars):')
    print(res.stdout[:1000])
except Exception as e:
    print('Error:', e)
