const fs = require('fs');
const readline = require('readline');

const rl = readline.createInterface({
  input: fs.createReadStream('C:/Users/goutham/.gemini/antigravity/brain/60e630c7-bafb-4d61-92c8-2fad85ffbb1b/.system_generated/logs/transcript_full.jsonl')
});

rl.on('line', line => {
  if (line.includes('"step_index":2127') || line.includes('"step_index":2129') || line.includes('"step_index":1553')) {
    try {
      const obj = JSON.parse(line);
      fs.appendFileSync('scripts/recovered_steps.txt', '\n===STEP ' + obj.step_index + '===\n' + (obj.content || ''));
    } catch (_) {}
  }
});

rl.on('close', () => {
  console.log('Extraction complete');
});
