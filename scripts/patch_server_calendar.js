const fs = require('fs');
let s = fs.readFileSync('Server.js', 'utf8');

// Add upcoming_corporate_calendar.json loading
const targetStr = "const leanWire = cleanWireList.slice(0, 75).map(item => ({";
const replacementStr = `
    // Load next 30 days corporate calendar events
    let calendarList = [];
    try {
      const calPath = path.join(__dirname, 'data', 'news', 'upcoming_corporate_calendar.json');
      if (fs.existsSync(calPath)) {
        calendarList = JSON.parse(fs.readFileSync(calPath, 'utf8'));
      }
    } catch (_) {}

    const leanWire = cleanWireList.slice(0, 75).map(item => ({`;

if (!s.includes('const calPath = path.join(__dirname, \'data\', \'news\', \'upcoming_corporate_calendar.json\');')) {
  s = s.replace(targetStr, replacementStr);
  s = s.replace('allFilings: leanWire,', 'allFilings: [...leanWire, ...calendarList],\n      corporateCalendar: calendarList,');
  fs.writeFileSync('Server.js', s, 'utf8');
  console.log('Patched Server.js with upcoming corporate calendar');
} else {
  console.log('Server.js already includes upcoming corporate calendar');
}
