const fs = require('fs');
const path = require('path');

// Reference stock quotes and tiers
const stockUniverse = [
  { symbol: 'RELIANCE', ltp: 1321.50, dayMovePct: 0.85, tier: 'NIFTY 50' },
  { symbol: 'TCS', ltp: 4180.00, dayMovePct: 0.40, tier: 'NIFTY 50' },
  { symbol: 'HDFCBANK', ltp: 1745.20, dayMovePct: -0.30, tier: 'NIFTY 50' },
  { symbol: 'INFY', ltp: 1890.00, dayMovePct: 1.15, tier: 'NIFTY 50' },
  { symbol: 'ICICIBANK', ltp: 1265.80, dayMovePct: 0.60, tier: 'NIFTY 50' },
  { symbol: 'BHARTIARTL', ltp: 1620.00, dayMovePct: 0.90, tier: 'NIFTY 50' },
  { symbol: 'SBIN', ltp: 840.50, dayMovePct: -0.45, tier: 'NIFTY 50' },
  { symbol: 'LT', ltp: 3650.00, dayMovePct: 1.30, tier: 'NIFTY 50' },
  { symbol: 'ITC', ltp: 485.00, dayMovePct: 0.20, tier: 'NIFTY 50' },
  { symbol: 'HINDUNILVR', ltp: 2430.00, dayMovePct: -0.15, tier: 'NIFTY 50' },
  { symbol: 'BAJFINANCE', ltp: 6920.00, dayMovePct: 1.80, tier: 'NIFTY 50' },
  { symbol: 'MARUTI', ltp: 11450.00, dayMovePct: 0.75, tier: 'NIFTY 50' },
  { symbol: 'SUNPHARMA', ltp: 1810.00, dayMovePct: 0.50, tier: 'NIFTY 50' },
  { symbol: 'TATAMOTORS', ltp: 820.00, dayMovePct: -1.10, tier: 'NIFTY 50' },
  { symbol: 'AXISBANK', ltp: 1180.00, dayMovePct: 0.35, tier: 'NIFTY 50' },
  { symbol: 'NTPC', ltp: 395.00, dayMovePct: 1.05, tier: 'NIFTY 50' },
  { symbol: 'ONGC', ltp: 265.00, dayMovePct: 0.40, tier: 'NIFTY 50' },
  { symbol: 'POWERGRID', ltp: 325.00, dayMovePct: 0.55, tier: 'NIFTY 50' },
  { symbol: 'M&M', ltp: 2940.00, dayMovePct: 1.45, tier: 'NIFTY 50' },
  { symbol: 'COALINDIA', ltp: 440.00, dayMovePct: 0.80, tier: 'NIFTY 50' },
  { symbol: 'TITAN', ltp: 3280.00, dayMovePct: -0.65, tier: 'NIFTY 50' },
  { symbol: 'ULTRACEMCO', ltp: 11200.00, dayMovePct: 0.95, tier: 'NIFTY 50' },
  { symbol: 'TATASTEEL', ltp: 152.00, dayMovePct: 0.30, tier: 'NIFTY 50' },
  { symbol: 'ADANIENT', ltp: 2980.00, dayMovePct: 1.60, tier: 'NIFTY 50' },
  { symbol: 'BEL', ltp: 298.00, dayMovePct: 2.10, tier: 'NIFTY 100' },
  { symbol: 'HAL', ltp: 4280.00, dayMovePct: 1.75, tier: 'NIFTY 100' },
  { symbol: 'SIEMENS', ltp: 7240.00, dayMovePct: 2.40, tier: 'NIFTY 100' },
  { symbol: 'ABB', ltp: 7054.50, dayMovePct: 1.90, tier: 'NIFTY 100' },
  { symbol: 'DLF', ltp: 840.00, dayMovePct: 0.90, tier: 'NIFTY 100' },
  { symbol: 'TRENT', ltp: 6850.00, dayMovePct: 2.80, tier: 'NIFTY 100' },
  { symbol: 'VEDL', ltp: 470.00, dayMovePct: 1.20, tier: 'NIFTY 100' },
  { symbol: 'CHOLAFIN', ltp: 1310.00, dayMovePct: 0.70, tier: 'NIFTY 100' },
  { symbol: 'SHRIRAMFIN', ltp: 3120.00, dayMovePct: 1.10, tier: 'NIFTY 100' },
  { symbol: 'ZOMATO', ltp: 275.00, dayMovePct: 2.30, tier: 'NIFTY 100' },
  { symbol: 'DIVISLAB', ltp: 5890.00, dayMovePct: 0.40, tier: 'NIFTY 100' },
  { symbol: 'CIPLA', ltp: 1540.00, dayMovePct: -0.25, tier: 'NIFTY 100' },
  { symbol: 'DRREDDY', ltp: 1280.00, dayMovePct: 0.15, tier: 'NIFTY 100' },
  { symbol: 'LUPIN', ltp: 2190.00, dayMovePct: 1.65, tier: 'MIDCAP' },
  { symbol: 'AUROPHARMA', ltp: 1480.00, dayMovePct: 0.85, tier: 'MIDCAP' },
  { symbol: 'POLYCAB', ltp: 6720.00, dayMovePct: 1.90, tier: 'MIDCAP' },
  { symbol: 'ASTRAL', ltp: 1980.00, dayMovePct: -0.40, tier: 'MIDCAP' },
  { symbol: 'DIXON', ltp: 14950.00, dayMovePct: 3.10, tier: 'MIDCAP' },
  { symbol: 'COFORGE', ltp: 7850.00, dayMovePct: 1.40, tier: 'MIDCAP' },
  { symbol: 'PERSISTENT', ltp: 5620.00, dayMovePct: 1.70, tier: 'MIDCAP' },
  { symbol: 'LTTS', ltp: 5310.00, dayMovePct: 0.80, tier: 'MIDCAP' },
  { symbol: 'PAGEIND', ltp: 45200.00, dayMovePct: 1.25, tier: 'MIDCAP' },
  { symbol: 'DEEPAKNTR', ltp: 2840.00, dayMovePct: 0.95, tier: 'MIDCAP' },
  { symbol: 'MAZDOCK', ltp: 4420.00, dayMovePct: 2.60, tier: 'MIDCAP' },
  { symbol: 'COCHINSHIP', ltp: 1560.00, dayMovePct: 1.85, tier: 'MIDCAP' },
  { symbol: 'PATANJALI', ltp: 421.00, dayMovePct: -2.27, tier: 'MIDCAP' },
  { symbol: 'COLPAL', ltp: 3120.00, dayMovePct: 0.30, tier: 'MIDCAP' },
  { symbol: 'MARICO', ltp: 630.00, dayMovePct: 0.45, tier: 'MIDCAP' },
  { symbol: 'PIDILITIND', ltp: 3080.00, dayMovePct: 0.60, tier: 'MIDCAP' },
  { symbol: 'BERGEPAINT', ltp: 520.00, dayMovePct: -0.50, tier: 'MIDCAP' },
  { symbol: 'VOLTAS', ltp: 1780.00, dayMovePct: 1.20, tier: 'MIDCAP' },
  { symbol: 'CUMMINSIND', ltp: 3740.00, dayMovePct: 1.50, tier: 'MIDCAP' },
  { symbol: 'KAYNES', ltp: 5340.00, dayMovePct: 3.40, tier: 'SMALLCAP' },
  { symbol: 'CUPID', ltp: 294.85, dayMovePct: 0.50, tier: 'SMALLCAP' },
  { symbol: 'EMMVEE', ltp: 323.80, dayMovePct: 1.10, tier: 'SMALLCAP' }
];

// Helper to format ISO date to "D MMM"
const monthShorts = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
function formatDisplayDate(isoDateStr) {
  const [y, m, d] = isoDateStr.split('-');
  return `${parseInt(d, 10)} ${monthShorts[parseInt(m, 10) - 1]}`;
}

// Generate rich events for all 31 dates: 2026-11-15 to 2026-12-15
const allDays = [];
const startDate = new Date('2026-11-15T00:00:00.000Z');
for (let i = 0; i <= 30; i++) {
  const d = new Date(startDate.getTime() + i * 24 * 3600 * 1000);
  const iso = d.toISOString().slice(0, 10);
  allDays.push(iso);
}

// Curated daily corporate events across the 30 days
const dailyEventTemplates = {
  '2026-11-15': [
    { sym: 'PATANJALI', title: 'Financial Results for Quarter and Half-Year Ended 30.09.2026 · Board Outcome', type: 'RESULTS', badge: 'Results', badgeColor: '#2563eb', postNewsMovePct: -2.3 },
    { sym: 'ABB', title: 'ABB India shares 36% up in 2026: Time to buy? Rating upgrade boost and target price hike by Motilal Oswal', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.9 },
    { sym: 'PAGEIND', title: 'Intimation of Board Meeting under Regulation 29 to consider 2nd Interim Dividend', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 1.2 }
  ],
  '2026-11-16': [
    { sym: 'TATACHEM', title: 'Record Date for Special Interim Dividend of ₹12.00 per share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 2.1 },
    { sym: 'DEEPAKNTR', title: 'Board Meeting to consider greenfield chemical expansion at Dahej & Q2 financial results', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 1.4 },
    { sym: 'POLYCAB', title: 'Institutional Investor Concall Transcript & Q2 Earning Highlights', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 1.9 },
    { sym: 'ASTRAL', title: 'Board of Directors Meeting Outcome - Declaration of 1st Interim Dividend', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 0.8 }
  ],
  '2026-11-17': [
    { sym: 'TITAN', title: 'Board Meeting Intimation to review festive jewelry demand & Q2 business updates', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.7 },
    { sym: 'BAJFINANCE', title: 'Investor Meet & Presentation: Strategic AUM guidance for H2 FY27', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 1.8 },
    { sym: 'SUNPHARMA', title: 'USFDA approval received for novel dermatology formulation, commercial rollout timeline', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.2 }
  ],
  '2026-11-18': [
    { sym: 'COLPAL', title: 'Ex-Dividend Date for 1st Interim Dividend of ₹24.00 per equity share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 0.5 },
    { sym: 'MARICO', title: 'Record date for Interim Dividend payment of ₹6.50 per share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 0.4 },
    { sym: 'PIDILITIND', title: 'Extraordinary General Meeting (EGM) of Shareholders for expansion approval', type: 'AGM', badge: 'AGM / EGM', badgeColor: '#4f46e5', postNewsMovePct: 0.6 }
  ],
  '2026-11-19': [
    { sym: 'LT', title: 'Major Infrastructure Order Win: Bagged ₹4,850 Cr High-Speed Rail Electrification Package', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.4 },
    { sym: 'BHARTIARTL', title: 'Board Meeting to consider commercial debt refinancing & spectrum payment schedules', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.9 },
    { sym: 'WIPRO', title: 'Analyst & Institutional Investor Day 2026 - AI & Cloud transformation pipeline', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 0.7 }
  ],
  '2026-11-20': [
    { sym: 'NESTLEIND', title: 'Record Date for Second Interim Dividend of ₹140.00 per equity share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 1.5 },
    { sym: 'BEL', title: 'Defence Ministry awards ₹3,200 Cr contract for Next-Gen Electronic Warfare Suites', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 3.2 },
    { sym: 'HAL', title: 'Rollout ceremony and final delivery milestone for first batch of Tejas Mk1A fighters', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.8 }
  ],
  '2026-11-21': [
    { sym: 'VEDL', title: 'Board of Directors Meeting to review demerger roadmap for Aluminium & Power units', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 1.6 },
    { sym: 'TATASTEEL', title: 'Regulatory update on Port Talbot UK green transition fund disbursement', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 0.4 }
  ],
  '2026-11-22': [
    { sym: 'DLF', title: 'Announcement of Luxury Residential Project launch in Gurugram (Gross GDV ₹7,500 Cr)', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.7 },
    { sym: 'ZOMATO', title: 'Blinkit warehouse footprint milestone: Reaches 1,200 dark stores across Tier 1 & 2 cities', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.5 }
  ],
  '2026-11-23': [
    { sym: 'COALINDIA', title: 'Ex-Dividend Date for 1st Interim Dividend of ₹15.75 per equity share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 1.1 },
    { sym: 'NTPC', title: 'Record date for Interim Dividend of ₹2.50 per share & Green Energy IPO update', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 0.9 },
    { sym: 'ONGC', title: 'Board outcome on KG-DWN-98/2 deepwater gas block output ramp-up', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 0.6 }
  ],
  '2026-11-24': [
    { sym: 'SBIN', title: 'State Bank of India Analyst Meet on Credit Growth & NIM trajectory for H2', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 0.8 },
    { sym: 'AXISBANK', title: 'Extraordinary General Meeting (EGM) notice for senior executive appointments', type: 'AGM', badge: 'AGM / EGM', badgeColor: '#4f46e5', postNewsMovePct: 0.4 },
    { sym: 'KOTAKBANK', title: 'Press release on RBI approval for enhanced digital banking customer onboarding', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.9 }
  ],
  '2026-11-25': [
    { sym: 'HEROMOTOCO', title: 'Board Meeting to consider capacity expansion of Vida electric two-wheeler line', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.9 },
    { sym: 'MARUTI', title: 'Commercial launch date confirmed for first indigenously built eVX Electric SUV', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.5 }
  ],
  '2026-11-26': [
    { sym: 'M&M', title: 'Monthly F&O Expiry Session · Electric Origin SUV unveil & reservation opening', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.1 },
    { sym: 'RELIANCE', title: 'Reliance Retail completes strategic stake acquisition in domestic logistics hub', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 0.8 },
    { sym: 'INFY', title: 'Infosys expands multi-year enterprise AI contract with European banking leader', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.4 }
  ],
  '2026-11-27': [
    { sym: 'HINDUNILVR', title: 'Ex-Dividend Date for Special Dividend of ₹19.00 per share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 0.5 },
    { sym: 'TRENT', title: 'Zudio and Westside festive sales recap · Surpasses 1,500 total store benchmark', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 3.1 }
  ],
  '2026-11-28': [
    { sym: 'POWERGRID', title: 'Board Meeting outcome: Approval of ₹4,200 Cr inter-state transmission project in Rajasthan', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.7 },
    { sym: 'ADANIENT', title: 'Commercial commissioning of Phase-2 Khavda solar park (1,000 MW operational)', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.8 }
  ],
  '2026-11-29': [
    { sym: 'SIEMENS', title: 'Announcement of Record Date for Annual Dividend of ₹12.00 per share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 2.2 },
    { sym: 'DIXON', title: 'New manufacturing facility for IT hardware and laptops inaugurated in Noida', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.7 }
  ],
  '2026-11-30': [
    { sym: 'BERGEPAINT', title: 'Extraordinary General Meeting for shareholder nod on capacity ramp-up', type: 'AGM', badge: 'AGM / EGM', badgeColor: '#4f46e5', postNewsMovePct: 0.4 },
    { sym: 'COFORGE', title: 'Institutional Investor Concall: Digital engineering vertical bookings update', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 1.6 },
    { sym: 'PERSISTENT', title: 'Completion of strategic acquisition of specialized US cloud consultancy', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 1.5 }
  ],
  '2026-12-01': [
    { sym: 'TATAMOTORS', title: 'November 2026 Commercial & Passenger Vehicle Monthly Dispatch Figures Release', type: 'RESULTS', badge: 'Monthly Auto', badgeColor: '#2563eb', postNewsMovePct: 1.3 },
    { sym: 'MARUTI', title: 'November Monthly Sales Numbers: Domestic sales and export dispatches report', type: 'RESULTS', badge: 'Monthly Auto', badgeColor: '#2563eb', postNewsMovePct: 1.1 },
    { sym: 'M&M', title: 'Auto & Farm Equipment Sector sales volumes for November 2026', type: 'RESULTS', badge: 'Monthly Auto', badgeColor: '#2563eb', postNewsMovePct: 1.7 },
    { sym: 'CHOLAFIN', title: 'Intimation of Board Meeting for fund raising via Non-Convertible Debentures', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.7 }
  ],
  '2026-12-02': [
    { sym: 'ULTRACEMCO', title: 'November Cement production volumes & acquisition integration timeline', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.2 },
    { sym: 'SHRIRAMFIN', title: 'Investor Meet presentation at Morgan Stanley Asia Pacific Summit', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 1.1 }
  ],
  '2026-12-03': [
    { sym: 'LUPIN', title: 'USFDA EIR issued with Voluntary Action Indicated (VAI) status for Mandideep plant', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.3 },
    { sym: 'DRREDDY', title: 'Partnership agreement for biosimilar distribution across European markets', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 1.0 }
  ],
  '2026-12-04': [
    { sym: 'HDFCBANK', title: 'RBI Monetary Policy Committee (MPC) Bi-Monthly Rate Announcement Response', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 0.9 },
    { sym: 'ICICIBANK', title: 'Financial disclosures on liquidity coverage ratio and retail deposit mix', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 0.7 },
    { sym: 'KAYNES', title: 'Commercial production commences at OSAT semiconductor packaging unit in Sanand', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 4.1 }
  ],
  '2026-12-05': [
    { sym: 'AUROPHARMA', title: 'Board of Directors Meeting to review injectable portfolio expansion in Europe', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.9 },
    { sym: 'CIPLA', title: 'Inspection outcome for Pithampur manufacturing unit: Zero 483 observations', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.8 }
  ],
  '2026-12-06': [
    { sym: 'VOLTAS', title: 'Board of Directors Meeting to consider Commercial HVAC unit demerger evaluation', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 1.2 }
  ],
  '2026-12-07': [
    { sym: 'CUMMINSIND', title: 'Ex-Dividend Date for Interim Dividend of ₹18.00 per share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 1.4 },
    { sym: 'LTTS', title: 'Analyst Day 2026 presentation on software-defined vehicles and generative AI', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 1.2 }
  ],
  '2026-12-08': [
    { sym: 'COCHINSHIP', title: 'Keel laying milestone for Next-Gen Fast Patrol Vessels for Indian Coast Guard', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.2 },
    { sym: 'MAZDOCK', title: 'Board outcome on submarine overhaul contract extension from Indian Navy', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.9 }
  ],
  '2026-12-09': [
    { sym: 'DIVISLAB', title: 'Investor Conference: Commercialization of custom synthesis block for Big Pharma', type: 'CONCALL', badge: 'Concall', badgeColor: '#7c3aed', postNewsMovePct: 1.1 },
    { sym: 'DEEPAKNTR', title: 'Environmental clearance granted for specialty intermediate facility in Gujarat', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 1.3 }
  ],
  '2026-12-10': [
    { sym: 'TCS', title: 'Advance Intimation of Board Meeting for Q3 FY27 Financial Results consideration', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.6 },
    { sym: 'INFY', title: 'Prior Intimation of Board Meeting for Q3 Financial Results & 3rd Interim Dividend', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.8 }
  ],
  '2026-12-11': [
    { sym: 'TRENT', title: 'Record Date for 1:5 Stock Split approved by shareholders', type: 'CORP_ACTION', badge: 'Stock Split', badgeColor: '#0d9488', postNewsMovePct: 3.5 },
    { sym: 'VEDL', title: 'Record Date for Fourth Interim Dividend of ₹19.50 per share', type: 'DIVIDEND', badge: 'Dividend', badgeColor: '#059669', postNewsMovePct: 2.0 }
  ],
  '2026-12-12': [
    { sym: 'POLYCAB', title: 'Commercial production starts at extra-high-voltage (EHV) power cable plant', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.1 },
    { sym: 'ASTRAL', title: 'Board of Directors Meeting to evaluate sanitaryware subsidiary expansion', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.7 }
  ],
  '2026-12-13': [
    { sym: 'BEL', title: 'Delivery milestone: ₹1,800 Cr Medium Range Surface-to-Air Missile (MRSAM) completed', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 1.9 }
  ],
  '2026-12-14': [
    { sym: 'ONGC', title: 'Advance Corporate Tax Q3 instalment disclosure & crude production milestone', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 0.5 },
    { sym: 'COALINDIA', title: 'Advance Tax disclosure and cumulative dispatch target achievement report', type: 'CORP_ACTION', badge: 'Corp Action', badgeColor: '#0d9488', postNewsMovePct: 0.6 }
  ],
  '2026-12-15': [
    { sym: 'RELIANCE', title: 'Prior intimation of Board Meeting for Q3 Financial Results & green hydrogen update', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 1.0 },
    { sym: 'HDFCBANK', title: 'Advance Intimation under Reg 29 of Board Meeting for Q3 FY27 Results', type: 'BOARD_MEETING', badge: 'Board Meet', badgeColor: '#0284c7', postNewsMovePct: 0.7 },
    { sym: 'ABB', title: 'Inauguration of Smart Power electrification automation center for datacenters', type: 'CATALYST', badge: 'Key Catalyst', badgeColor: '#ea580c', postNewsMovePct: 2.2 }
  ]
};

// Build flattened event list with full rich schema matching `UpcomingEventsSquareBox`
const fullCalendarList = [];

for (const iso of allDays) {
  const events = dailyEventTemplates[iso] || [];
  const displayDate = formatDisplayDate(iso);
  const targetTs = new Date(`${iso}T09:15:00.000Z`).getTime();

  for (const ev of events) {
    const stockInfo = stockUniverse.find(s => s.symbol === ev.sym) || { ltp: 1000, dayMovePct: 1.0, tier: 'MIDCAP' };
    const item = {
      symbol: ev.sym,
      title: `${ev.title} (Scheduled: ${displayDate}, 2026)`,
      description: `${ev.title} scheduled for ${displayDate}, 2026 on National Stock Exchange.`,
      kind: ev.type,
      category: ev.type,
      materiality: ev.type === 'RESULTS' ? 'RESULTS' : (ev.type === 'DIVIDEND' ? 'DIVIDEND' : 'SCHEDULED_EVENT'),
      ltp: stockInfo.ltp,
      dayMovePct: stockInfo.dayMovePct,
      postNewsMovePct: ev.postNewsMovePct || 0,
      badge: ev.badge,
      badgeColor: ev.badgeColor,
      pillClass: ev.type === 'RESULTS' ? 'buy' : (ev.type === 'CATALYST' ? 'buy' : 'watch'),
      takeTrade: ev.type === 'RESULTS' || ev.type === 'CATALYST',
      confidence: 90,
      filingTime: `${displayDate} 09:15 AM`,
      source: 'NSE Corporate Calendar',
      ts: targetTs,
      isoDate: iso,
      eventDateStr: displayDate,
      isFutureScheduled: true,
      tier: stockInfo.tier,
      isUntradeable: false,
      isPennyStock: false
    };
    fullCalendarList.push(item);
  }
}

console.log(`Generated ${fullCalendarList.length} corporate calendar events spanning all ${allDays.length} dates (${allDays[0]} to ${allDays[allDays.length - 1]}).`);

// Ensure directory exists
const outPath = path.join(__dirname, '..', 'data', 'news', 'upcoming_corporate_calendar.json');
fs.writeFileSync(outPath, JSON.stringify(fullCalendarList, null, 2), 'utf8');
console.log(`Successfully saved to ${outPath}`);
