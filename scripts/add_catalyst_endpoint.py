with open('Server.js', 'r', encoding='utf-8') as f:
    text = f.read()

target = "app.get('/api/options/history', (req, res) => {"
endpoint_code = """app.get('/api/options/catalyst-verdict', (req, res) => {
  res.set({
    'Cache-Control': 'no-store, no-cache, must-revalidate',
    'Pragma': 'no-cache'
  });
  try {
    const verdictPath = path.join(__dirname, 'data', 'options', 'heavyweight_catalyst_verdict.json');
    if (fs.existsSync(verdictPath)) {
      return res.json(JSON.parse(fs.readFileSync(verdictPath, 'utf8')));
    }
    return res.json({ ok: false, error: 'Verdict not yet generated' });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err.message });
  }
});

app.get('/api/options/history', (req, res) => {"""

if 'api/options/catalyst-verdict' not in text:
    text = text.replace(target, endpoint_code)
    sync_old = "execPy('python scripts/daily_920_strangle_engine.py', (err2) => {"
    sync_new = "execPy('python scripts/daily_920_strangle_engine.py', (err2) => {\n      execPy('python scripts/heavyweight_catalyst_engine.py', () => {});"
    text = text.replace(sync_old, sync_new)
    with open('Server.js', 'w', encoding='utf-8') as f:
        f.write(text)
    print('Added /api/options/catalyst-verdict to Server.js')
else:
    print('Endpoint already present')
