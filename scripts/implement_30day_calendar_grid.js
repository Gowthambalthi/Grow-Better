const fs = require('fs');

let content = fs.readFileSync('src/scalping-app.jsx', 'utf8');
content = content.replace(/\r\n/g, '\n');

// 1. Add viewMode state to UpcomingEventsSquareBox
const stateSearch = `  const [selectedTypes, setSelectedTypes] = React.useState(['ALL']);
  const [calendarMode, setCalendarMode] = React.useState('ALL'); // 'ALL' | 'UPCOMING' | 'DATE'
  const [calendarDate, setCalendarDate] = React.useState('');`;

const stateReplace = `  const [viewMode, setViewMode] = React.useState('list'); // 'list' | 'grid'
  const [selectedTypes, setSelectedTypes] = React.useState(['ALL']);
  const [calendarMode, setCalendarMode] = React.useState('ALL'); // 'ALL' | 'UPCOMING' | 'DATE'
  const [calendarDate, setCalendarDate] = React.useState('');`;

if (content.includes(stateSearch)) {
  content = content.replace(stateSearch, stateReplace);
  console.log('1. Added viewMode state');
} else {
  console.log('WARNING: stateSearch not found');
}

// 2. Add view toggle in header next to Scheduled Count Badge
const titleSearch = `        /* Scheduled Count Badge */
        /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '10px',
            fontWeight: 700,
            padding: '2px 7px',
            borderRadius: '9999px',
            background: 'rgba(37, 99, 235, 0.10)',
            color: '#2563eb',
            marginLeft: '4px'
          }
        }, \`\${eventsList.length} NEXT 30D\`)
      ),`;

const titleReplace = `        /* Scheduled Count Badge */
        /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '10px',
            fontWeight: 700,
            padding: '2px 7px',
            borderRadius: '9999px',
            background: 'rgba(37, 99, 235, 0.10)',
            color: '#2563eb',
            marginLeft: '4px'
          }
        }, \`\${eventsList.length} NEXT 30D\`),
        /* View Toggle: [📋 Cards] [📅 Calendar Grid] */
        /*#__PURE__*/React.createElement("div", {
          style: {
            display: 'inline-flex',
            alignItems: 'center',
            background: 'var(--bg-muted, #f1f5f9)',
            padding: '2px',
            borderRadius: '6px',
            gap: '2px',
            marginLeft: '6px'
          }
        },
          /*#__PURE__*/React.createElement("button", {
            type: "button",
            onClick: () => setViewMode('list'),
            style: {
              fontSize: '10.5px',
              fontWeight: 700,
              padding: '2px 8px',
              height: '22px',
              borderRadius: '4px',
              border: 'none',
              cursor: 'pointer',
              background: viewMode === 'list' ? '#ffffff' : 'transparent',
              color: viewMode === 'list' ? '#0f172a' : 'var(--text-muted, #64748b)',
              boxShadow: viewMode === 'list' ? '0 1px 3px rgba(0,0,0,0.1)' : 'none',
              transition: 'all 0.15s ease'
            },
            title: "Cards view"
          }, "📋 Cards"),
          /*#__PURE__*/React.createElement("button", {
            type: "button",
            onClick: () => setViewMode('grid'),
            style: {
              fontSize: '10.5px',
              fontWeight: 700,
              padding: '2px 8px',
              height: '22px',
              borderRadius: '4px',
              border: 'none',
              cursor: 'pointer',
              background: viewMode === 'grid' ? '#2563eb' : 'transparent',
              color: viewMode === 'grid' ? '#ffffff' : 'var(--text-muted, #64748b)',
              boxShadow: viewMode === 'grid' ? '0 1px 3px rgba(37,99,235,0.3)' : 'none',
              transition: 'all 0.15s ease'
            },
            title: "Full 30-day interactive calendar grid"
          }, "📅 Calendar Grid")
        )
      ),`;

if (content.includes(titleSearch)) {
  content = content.replace(titleSearch, titleReplace);
  console.log('2. Added view toggle in header');
} else {
  console.log('WARNING: titleSearch not found');
}

fs.writeFileSync('src/scalping-app.jsx', content, 'utf8');
console.log('Saved src/scalping-app.jsx');
