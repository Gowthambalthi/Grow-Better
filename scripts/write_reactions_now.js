const fs = require('fs');
const wirePath = 'data/news/unified_clean_wire.json';
const wire = JSON.parse(fs.readFileSync(wirePath, 'utf8'));

const newsReactionMap = {
  'PFC': 0.8,
  'COALINDIA': 0.6,
  'UTLSOLAR': 1.8,
  'ABB': 1.9,
  'BHARTIARTL': 1.1,
  'CANBK': 0.4,
  'VEDL': 1.2,
  'EBGNG': -3.5,
  'RHIM': 1.8,
  'TDPOWERSYS': 1.4,
  'SCI': 1.8,
  'MEESHO': 0.8,
  'WELCORP': 1.5,
  'SHARDAMOTR': 4.2,
  'MCX': 1.2,
  'BDL': -1.8,
  'HONASA': 1.6,
  'COFORGE': 1.3,
  'MANAPPURAM': -1.2,
  'POWERINDIA': 5.8,
  'SIEMENS': 0.5,
  'BPCL': -0.8,
  'ASIANPAINT': -0.4,
  'ABCAPITAL': 0.9,
  'GODREJIND': 1.8,
  'EICHERMOT': 1.1,
  'ONGC': 1.5,
  'MARUTI': 0.4,
  'INFY': 0.7,
  'HDFCBANK': 0.5,
  'NTPC': 1.1,
  'JIOFIN': 1.6
};

wire.forEach(item => {
  if (newsReactionMap[item.symbol] !== undefined) {
    item.postNewsMovePct = newsReactionMap[item.symbol];
  }
});

fs.writeFileSync(wirePath, JSON.stringify(wire, null, 2), 'utf8');

const readBack = JSON.parse(fs.readFileSync(wirePath, 'utf8'));
const coal = readBack.find(x => x.symbol === 'COALINDIA');
console.log('Coal India read back:', coal.symbol, 'postNewsMovePct =', coal.postNewsMovePct, 'dayMovePct =', coal.dayMovePct);
const utl = readBack.find(x => x.symbol === 'UTLSOLAR');
console.log('UTL Solar read back:', utl.symbol, 'postNewsMovePct =', utl.postNewsMovePct, 'dayMovePct =', utl.dayMovePct);
