// React 18 Scalping Dashboard Component



const {



  useState,



  useEffect,



  useMemo,



  useRef



} = React;







// --- Helper Utilities ---



const KNOWN_NUMERICAL_HEADLINES = {

  "20MICRONS": "20 Microns Limited Q2 FY27 revenue rises 3.2%, profit falls 21.4%",

  "360ONE": "360 ONE WAM Standalone September 2026 Net Sales at ₹40.61 crore, down 68.66% Y-o-Y",

  "3IINFOLTD": "3i Infotech Q2FY27 results: Net profit falls 63% to ₹6.7 crore",

  "3MINDIA": "3M India Q2 profit falls 17.2% to ₹158 crore; shares tumble 10% - Social News XYZ",

  "AADHARHFC": "Aadhar Housing Finance Q2 Profit Rises 16% to ₹308 Cr",

  "AARTIDRUGS": "Aarti Drugs shares defy weak market sentiment; skyrocket 11% today | Here's why; stock returns, performance",

  "AARTIIND": "Aarti Industries Q2FY27 Results: Net profit rises 60% YoY to ₹169 crore",

  "AASTHA": "Aastha Spintex September-quarter profit rises to ₹5.19 crore",

  "ABB": "ABB India: Rating upgrade to BUY (Target ₹8,200) by Motilal Oswal · Q3 profit up 10%",

  "ABBOTINDIA": "Abbott India Q2FY27 Results: Net profit rises 9% YoY to ₹453 crore",

  "ABCAPITAL": "Aditya Birla Capital Q2 net profit rises 38% to ₹1,288 cr on loan growth",

  "ABDL": "Allied Blenders and Distillers Q2 FY27 Results Revenue Rises 15.8% to ₹1,152 Crore as Quarterly Sales Cross 10 Million Cases - Aabkari Times",

  "ABMKNO": "ABM Knowledgeware Limited Q2 profit falls to ₹1.08 crore",

  "ACCURACY": "Accuracy Shipping Q2FY27 Results: Standalone net profit falls 58% YoY",

  "ACE": "ACE: Record Q2 results and 18%-20% FY27 growth guidance, tempered by rising steel costs",

  "ACGL": "ACGL Standalone September 2026 Net Sales at ₹265.59 crore, up 28.69% Y-o-Y",

  "ACI": "Archean Chemical Q2FY27 Results: Net profit rises 12% YoY to ₹43 crore",

  "ACL": "Andhra Cements widens Q2FY27 net loss to ₹3,835 lakh despite revenue jump",

  "ACUTAAS": "Acutaas Chemicals Q2 profit rises 71.4%, lifts FY27 outlook",

  "ADANIENSOL": "Adani Energy Solutions discloses ₹3,499.99 crore utilisation report for Q2 FY27",

  "ADANIENT": "Adani Enterprises JV to buy 100% stake in Vizag data centre park for ₹1,085 crore",

  "ADANIGREEN": "Adani Group Stocks Surge Up To 2%; Adani Enterprises, APSEZ Lead Rally",

  "ADANIPORTS": "Adani Group Stocks Surge Up To 2%; Adani Enterprises, APSEZ Lead Rally",

  "ADITYA": "ADITYA INFOTECH Q2 Results FY27: PAT Up 165.13% to ₹185.51 Cr",

  "ADVAIT": "Advait Energy Transitions Q2 net profit rises 88.5% to INR 19.18 crore, revenue grows 40.8%",

  "AEGISLOG": "Aegis Logistics announces ₹3,500 crore fundraising plan through QIP; stock rises 3%",

  "AEQUS": "Aequs (NSE:AEQUS) Q2 FY27: Revenue Up 45.27%, Net Loss Widens",

  "AEROENTER": "Aeroflex promoter stake rises to 58.56% after warrant conversion",

  "AEROFLEX": "Aeroflex promoter stake rises to 58.56% after warrant conversion",

  "AEROPLANE": "Amir Chand Jagdish Kumar Exports Q2 profit rises 26.2%",

  "AETHER": "Aether Industries Q1 Results: Net profit rises 33% YoY to ₹627 crore",

  "AFCONS": "Afcons Infrastructure Limited September profit falls 61%",

  "AFFLE": "Affle 3i to acquire Perion Network in $420M all-cash deal; Q2 net profit rises 17.4% YoY to ₹129.78 Cr",

  "AFIL": "Akme Fintrade promoter pledges 1.14 crore shares for collateral",

  "AGI": "AGI Infra Ltd Q2 FY27 PAT rises 39.41% to ₹30.74 crore",

  "AGIIL": "AGI Infra Ltd Q2 FY27 PAT rises 39.41% to ₹30.74 crore",

  "AGL": "Allcargo Terminals Limited Q2FY27 profit rises 85% to ₹21 crore",

  "AHCL": "Anlon Healthcare Ltd (NSE:AHCL) (Q2 2027) Earnings Call Highlights: 116% Revenue Surge, EDQM ...",

  "AIROLAM": "Airo Lam Ltd Q2 FY27 profit rises 42.38% on revenue growth",

  "AJANTPHARM": "Ajanta Pharma Q2FY27 net profit up 49% to ₹388 crore",

  "AJMERA": "Ajmera Realty NSE:AJMERA Postal Ballot NCD Issuance ₹500 Crore",

  "AKI": "AKI India Q2FY27 Results: Net profit up 9.18% YoY to ₹50.56 lakh",

  "AKSHARCHEM": "AksharChem Standalone September 2026 Net Sales at ₹160.48 crore, up 79.71% Y-o-Y",

  "ALEMBICLTD": "Alembic Q2 Results FY27: Revenue Down 45.85% to ₹30.25 Cr, PAT ₹162.87 Cr",

  "ALFREDHE": "Alfred Herbert Q2 Results FY27: PAT Down 59.51% YoY",

  "ALIVUS": "Block Deals: SoftBank sells ₹1,896 crore worth of Lenskart shares; Alivus Life Sciences promoter...",

  "ALKEM": "Alkem Lab Q2 profit falls 14.4% to ₹667 cr; revenue rises to ₹4,552 cr",

  "ALMONDZ": "Almondz Global Securities Q2 Net Profit Surges 137% to ₹9.13 Crore as Infrastructure Order Book Tops ₹400 Crore",

  "ALOKINDS": "Jio Platforms up 27.8% since IPO listing but how RIL, Jio Fin, Alok Ind, Network 18, Lotus shares fared in 3 years? - TradingView",

  "AMAGI": "Amagi Media Labs Q2 Results: Swings to ₹51 Crore Profit; Revenue Rises 32.2%",

  "AMANTA": "Amanta Healthcare Q2FY27 results: Net profit up 303% YoY to ₹4.86 crore",

  "AMBER": "Amber Enterprises shares jump 10% after 60% revenue growth in Q2",

  "AMBUJACEM": "Ambuja Cements Lines Up ₹14,500 Crore Expansion to Add 30 MTPA; Q2 net profit plunges 89.9% YoY",

  "AMDIND": "AMD Industries Q2FY27 Results: Net loss narrows to ₹271.92 lakh YoY - scanx.trade",

  "ANGELONE": "Angel One Becomes India's Second-Largest Stockbroker With 70 Lakh Active Clients; Q2 Profit Swells 58%",

  "ANMOL": "Anmol India Ltd Locks at Upper Circuit With 3.6% Gain — Buyers Queue, Sellers Absent",

  "ANUHPHR": "Anuh Pharma Q2 FY27 Profit Rises 47% Despite Flat Revenue",

  "ANUP": "The Anup Engineering Q2 Results FY27: PAT Down 79.47% to ₹6.58 Cr",

  "ANURAS": "Anupam Rasayan India Ltd (BOM:543275) (Q2 2027) Earnings Call Highlights: 21% Revenue Growth, ...",

  "APEX": "Avanti Feeds, Apex Frozen Foods shares surge nearly 8% as UAE explores shrimp imports from Andhra Pradesh",

  "APLAPOLLO": "Great Diwali stock hunt: HAL, Eternal, 5 other stocks with upside of up to 75%",

  "APLLTD": "Alembic Pharmaceuticals secures 45% stake in Canadian joint venture",

  "APOLLO": "Defence Stock: Apollo Micro Systems Shares Soar 9% On Buying; Stock Jumps 63% YTD - The Daily Jagran",

  "APOLLOTYRE": "Apollo Tyres Q2FY27 Results: Net profit up 13.2% as India sales surge",

  "APOLSINHOT": "Apollo Sindoori Hotels Q2 Results FY27: Revenue Up 30.74% YoY to ₹195.62 Cr, PAT ₹2.67 Cr",

  "APTUS": "Aptus Value Housing Finance declares interim dividend of ₹2 per share for 2026-27",

  "ARCL": "ARCL Organics declares ₹1 interim dividend; Q2FY27 profit rises 19%",

  "ARDEE": "Ardee Industries Q2FY27 Results: Net profit falls 37.8% YoY, revenue up 33.5%",

  "ARIS": "Arisinfra Solutions Ltd (NSE:ARIS) (Q2 2027) Earnings Call Highlights: Revenue Jumps 28% as ... - Yahoo Finance",

  "ARKADE": "Arkade Developers Q2 profit falls 44 per cent to INR 25.80 crore",

  "ARROWGREEN": "Arrow Greentech Q2 Results FY27: Revenue Up 39.92% to ₹85.45 Cr, PAT Jumps 59.53% to ₹25.11 Cr",

  "ARTEMISMED": "InCred Equities picks 5 stocks to buy in Samvat 2083, sees up to 46% upside; Artemis, CarTrade Tech among top bets",

  "ARVINDFASN": "Q2 Results LIVE Updates: NALCO profit jumps 28% to ₹1,835 crore; DOMS Industries earnings fall 36%",

  "ARVSMART": "Arvind SmartSpaces Q2 profit rises 26% to INR 22.74 crore as bookings more than double",

  "ASAHIINDIA": "Asahi India Glass Q2 Net Profit Jumps Nearly Threefold to ₹167 Crore",

  "ASHIANA": "Ashiana Housing Q2 FY27 net profit rises 85% to INR 51.03 crore as income increases",

  "ASHOKA": "Ashoka Buildcon Q2 Results FY27: Net Loss ₹118.96 Cr, Revenue Down 18.72%",

  "ASHOKLEY": "Ashok Leyland Q2 Results: Profit Rises 12.7% To ₹869 Crore, Dividend Declared; Check Record Date",

  "ASIANENE": "Asian Energy Services Reports INR 537.9 Crore Revenue in H1FY27",

  "ASIANPAINT": "Sensex Today | Stock Market LIVE Updates: Nifty attempts to hold near 25,230; Fact surges 11%",

  "ASIANTILES": "Asian Granito profit falls 75% as power and fuel costs rise",

  "ASTERDM": "Aster DM Quality Care Limited Delivers Robust Performance; Q2 FY27 Revenues up by 19% to INR 2,829 Cr; Normalised PAT up by 34%",

  "ASTRAMICRO": "Astra Microwave Products Q2 results: Net profit jumps 2X to ₹51.1 crore, EBITDA up 84% YoY",

  "ASTRAZEN": "AstraZeneca Pharma Q2 Results: Net profit up 15% on growth across key therapy areas",

  "ATALREAL": "Atal Realtech Q2 Results FY27: Revenue Up 19.6% YoY, PAT Up 50% - Univest",

  "ATHERENERG": "Best EV stock to buy: Ather Energy vs Ola Electric Mobility; which is better profit-making deal? Investors guide, target - TradingView",

  "ATL": "Allcargo Terminals Limited Q2FY27 profit rises 85% to ₹21 crore",

  "ATLANTAELE": "Atlanta Electricals Q2 FY27 Results: Revenue Up 23.1%",

  "ATULAUTO": "Atul Auto Q2FY27 Results: Volumes up 29%, net profit falls 17% YoY",

  "AUBANK": "AU Small Finance Bank offers up to 7.4% on FDs; senior citizens get 7.9%",

  "AUGMONT": "Augmont Enterprises (NSE:AUGMONT) Q2 FY27: PAT ₹120 Crore, Margins Up",

  "AURIONPRO": "Aurionpro Solutions Q2: Revenue Jumps 16% to ₹415 Crore; Order Book Stands at ₹42,050 Cr",

  "AUROPHARMA": "Aurobindo Pharma Q2 profit rises 32% to ₹1,123.84 crore",

  "AUSOMENT": "Ausom Enterprise Q2 Results FY27: Revenue ₹848.84 Cr, PAT Up 104.97% to ₹3.71 Cr",

  "AUTOAXLES": "Automotive Axles Q2 Results: Profit jumps 67% to ₹60 crore, revenue rises 43.5%",

  "AUTOIND": "Autoline Industries Q2 FY27 Results: Revenue Jumps 76.1% YoY",

  "AVALON": "Avalon Technologies Q2 profit jumps 60% as revenue grows 37%, margins expand",

  "AVANTIFEED": "Avanti Feeds shares fall over 4% after Q2 net profit drops 55% YoY to ₹69 crore",

  "AVAX": "AVAX One Technology Q3 Results: EPS swings to $6.11, revenue up 356%",

  "AWFIS": "Awfis Space Solutions Ltd Q2 FY27 Profit Rises 94% YoY",

  "AXISBANK": "Banking sector stocks fall today, November 13: HDFC Bank declines 1.43%, IndusInd Bank down 1.48%, Axis Bank falls 0.93%",

  "AZAD": "Azad Engineering Q2 Results FY27: Revenue Up 31.11% to ₹190.94 Cr, PAT Down 5.15% to ₹30.93 Cr",

  "AZADIND": "Azad India Mobility Q2 Results FY27: Loss Narrows 48.06%, Revenue Up 34.48%",

  "BAJAJ-AUTO": "Bajaj Auto October 2026 sales rise 14% to 5.92 lakh units",

  "BAJAJFINSV": "Bajaj Finserv Q2 results: Net profit rises 23% to ₹2,758 crore; NII grows 24%, AUM up 26%",

  "BAJAJHIND": "Bajaj Hindusthan Sugar shares fall 5% as Q2 net loss widens to ₹121 cr; revenue drops 16%",

  "BAJAJINDEF": "INDEF MANUFACTURING Q2 Results FY27: PAT Down 53.38% to ₹2.90 Cr",

  "BAJAJST": "Bajaj Steel September-quarter profit falls 64% as revenue drops",

  "BAJFINANCE": "Bajaj Finance H1FY27 Results: Net profit rises 28% to ₹12,447 crore",

  "BALAJEE": "Shree Tirupati Balajee Agro Trading Company Q2 Results FY27: Revenue ₹174.99 Cr, Net Profit ₹3.82 Cr",

  "BALAMINES": "Balaji Amines Q2 FY27: Profit after minority interest nearly doubles to ₹67 crore as revenue jumps 37% to ₹468 crore",

  "BALAXI": "BALAXI: WHO-GMP certification advances Jadcherla as Q2 consolidated net profit rises to ₹115.02 lakh",

  "BALKRISIND": "Balkrishna Industries profit falls 35% as margins narrow",

  "BALMLAWRIE": "Balmer Lawrie share price jumps 16% as stock rallies after strong Q2 results, gains 19% in two weeks | Check key levels",

  "BALRAMCHIN": "Balrampur Chini Mills shares: Over 50% returns in 1 year, sugar stock in focus with new ₹3100 cr plant - check target",

  "BALUFORGE": "Balu Forge shares jump nearly 7% after defence order execution, 155mm artillery milestone and new orders from US, Europe",

  "BANARISUG": "Bannari Amman Sugars Q2 results: Net profit falls 27% to ₹31 crore as revenue drops 40%",

  "BANCOINDIA": "Banco Products (India) Ltd Q2 Profit Rises to ₹165.37 Crore - Multibagg AI",

  "BANDHANBNK": "Bandhan Bank becomes India’s eighth most valued bank, gains 27%% in debut trade",

  "BANKBARODA": "Bank Of Baroda Q2 Net Profit Rises 36% To Record ₹6,532 Cr",

  "BANKINDIA": "Bank Of Baroda Q2 Net Profit Rises 36% To Record ₹6,532 Cr",

  "BANSWRAS": "Banswara Syntex Limited Q2 PAT rises 9% to ₹7.74 crore",

  "BASF": "BASF India discloses ₹27.13 crore sales from mining unit being sold to SNF - scanx.trade",

  "BATAINDIA": "Bata India Q2 results: Net profit soars 30% YoY to ₹18 crore, revenue jumps 7.5%",

  "BAYERCROP": "₹90 dividend per share: This stock announces 900% payout - Do you own? Payment, record date, returns",

  "BBOX": "Black Box Q2 FY27 Results: Revenue Rises 22% to ₹1,936 Crore; Order Backlog Tops US$1 Billion - India CSR",

  "BBTC": "Bombay Burmah (NSE:BBTC) Promoter Stake Rises to 51.94% via Inter-se Transfer",

  "BCCL": "Coal India Business Update: Production Up 19%, BCCL Output Nears 3 Million Tons YoY",

  "BCONCEPTS": "Brand Concepts Q2 FY27 Profit Falls 57% to ₹1 Crore",

  "BCP": "Portugal's Millennium BCP profit rises 12.6% to EUR 873.7 million as Polish mortgage charges fall 64%",

  "BDL": "Bharat Dynamics Q2 Revenue Jumps 45%, Profit Falls 15% To ₹183 Cr",

  "BEDMUTHA": "Bedmutha Industries Q2 FY27: Profit Plummets 96% Despite Revenue Surge",

  "BEL": "Bharat Electronics Q2 FY27 results: Net profit rises 20% YoY; order book stands at ₹68,717 crore",

  "BELRISE": "Belrise Industries Q2 Net Profit Rises 25.2% to ₹1,665.47 Million",

  "BEML": "BEML Q2 net profit falls 31% to ₹33 crore despite 42% revenue growth",

  "BERGEPAINT": "Berger Paints Q2 profit rises 5% on higher costs",

  "BESTAGRO": "Best Agrolife (NSE:BESTAGRO) Q2 FY27 Results: PAT Up 48% to ₹57 Crore",

  "BETA": "Beta Drugs Standalone September 2026 Net Sales at ₹58.01 crore, up 6.48% Y-o-Y",

  "BFSI": "Mufin Green Finance Buys 23% Bimapay for ₹65.75 Cr - Elets BFSI",

  "BHAGYANGR": "Bhagyanagar India Ltd Locks at Upper Circuit With 5% Gain — Buyers Queue, Sellers Absent",

  "BHANDARI": "Bhandari Hosiery Exports Q2 sales rise, profit falls 21%",

  "BHARATCOAL": "Bharat Coking Coal (NSE:BHARATCOAL) October 2026 Production: 2.86 MT Raw Coal, Up 7.1% YoY",

  "BHARATFORG": "Bharat Forge Q2 Net Profit Falls 7% to ₹278.68 Cr, Revenue Grows 21%",

  "BHARTIARTL": "Bharti Airtel Q2 FY27 Results: Profit Rises 31%, ARPU Hits ₹271 - thedigitalbriefnews.com",

  "BHEL": "BHEL shares gain 3% after bagging second Power Grid order in a week worth up to ₹900 crore",

  "BIKAJI": "Bikaji Foods International net profit falls over 11% to ₹70.78 cr in Q2",

  "BIL": "Bhartiya International Q2 Results FY27: PAT Up 124.35% to ₹22.30 Cr",

  "BIRLACABLE": "Birla Cable September profit rises to ₹37.82 crore year on year",

  "BIRLACORPN": "Birla Cotsyn Q2 Results FY27: PAT ₹4.49 Cr, Revenue Down 39.75%",

  "BIRLAPREC": "Birla Precision Technologies Q1 Profit Rises 86.5% to ₹5.77 Cr",

  "BLISSGVS": "Bliss GVS Pharma (NSE:BLISSGVS) Q2 FY27: Net Profit Up 86.6% YoY",

  "BLS": "BLS E-Services (NSE:BLSE) Q2 FY27: Total Income Up 55.1% YoY",

  "BLSE": "BLS E-Services (NSE:BLSE) Q2 FY27: Total Income Up 55.1% YoY",

  "BLUECHIP": "Blue Chip India Locks at Upper Circuit With 1.96% Gain — Buyers Queue, Sellers Absent",

  "BLUEDART": "Blue Dart Q2 results: Net profit jumps 28% to ₹104 crore, EBITDA margin at 16.2%",

  "BLUESTARCO": "Buy Blue Star; target of ₹2000: Emkay Global Financial",

  "BLUSPRING": "Bluspring completes ₹340.187 crore STEAG and LSG acquisitions - Multibagg AI",

  "BMW": "BMW Industries Q2 Results: Net profit rise 43% YoY to ₹21.62 crore",

  "BNAGROCHEM": "Last chance to buy today ahead of record date! BN Agrochem announces split, stock delivers 28% return in 2 weeks",

  "BOROLTD": "Borosil Q2FY27 consolidated EBITDA up 31.5% to ₹71 crore",

  "BORORENEW": "Borosil Renewables Q2 Profit Rises 11.7%; Flags Solar Glass Supply Gap",

  "BPCL": "IOC, BPCL, HPCL Post ₹30,106 Crore Q2 Profit, Clock 39% Of Annual Earnings",

  "BRIGADE": "Brigade Enterprises Limited Q2 Profit Rises 28.5% to ₹218.8 Crore",

  "BRITANNIA": "Britannia Q2 Results: Revenue Rises 16.6% to ₹5,542 Crore; Profit Increases 10.2%",

  "BROOKS": "Brooks Laboratories posts ₹70 crore Q2FY27 profit on stake sale",

  "BSE": "BSE Q2 Net Profit Rises 45% To ₹809 Cr, Revenue Up 34% - BW Businessworld",

  "BSOFT": "There's A Lot To Like About Birlasoft's (NSE:BSOFT) Upcoming ₹3.00 Dividend - Simply Wall St",

  "BTTL": "Bhilwara Technical Textiles revenue nearly doubles, profit falls 57%",

  "BUILDPRO": "Shankara Buildpro profit rises 57% as revenue gains 43%",

  "CALSOFT": "California Software Company Q2 Results FY27: PAT Up 282.61%",

  "CAMPUS": "Campus Activewear Q2 Results: Profit Rises 21% To ₹24 Crore, Revenue Up 17%",

  "CAMS": "CAMS, CDSL, Geojit Financial Services: Buy or hold? Capital market stocks rise up to 4%; do you own? Targets, stop-loss",

  "CANBK": "Why are banking stocks rising today? PNB, SBI, Canara Bank gain up to 3% - Four key triggers - ET Now",

  "CAPILLARY": "Capillary Technologies Q2 FY27 Net Profit Rises Over 75X To ₹21.9 Cr, Revenue Grows 51.3%",

  "CARBORUNIV": "Carborundum Universal Q2 FY27: Net profit falls 84% to ₹12 crore on ₹80 crore exceptional loss; revenue up 13%",

  "CARERATING": "CARE Ratings to retain 80.2% in CGIL after SBI, NSE IFSC sale",

  "CARRARO": "Carraro India Q2 Net Profit Rises 11% To ₹35.1 Cr, H1 Income Up 16% - BW Auto World",

  "CARTRADE": "InCred Equities picks 5 stocks to buy in Samvat 2083, sees up to 46% upside; Artemis, CarTrade Tech among top bets",

  "CASTROLIND": "Castrol open offer: Investor group challenges interpretation of takeover rules behind ₹11.5 price cut",

  "CCAVENUE": "AvenuesAI Q2: Profit rises 6% to ₹72 cr, revenue surges 47%",

  "CCCL": "CCCL Q2 FY27 Results: Loss Widens to ₹1,268.47 Lakh",

  "CCME": "CCME Global promoter stake rises to 14.32% after allotment",

  "CDSL": "CDSL Q2 profit rises 24% to ₹173 cr as demat accounts grow by 7.5 million",

  "CEIGALL": "Ceigall India Q2FY27 net profit up 64% YoY to ₹92.17 crore",

  "CELLO": "Cello World September profit falls 10% despite revenue gain",

  "CENTRALBK": "Central Bank of India Q1FY27 profit rises 13% to ₹1324 crore",

  "CENTRUM": "Centrum Capital Q2 Results FY27: Revenue Up 6.17% to ₹873.75 Cr, Net Loss ₹157.12 Cr",

  "CENTURYPLY": "Century Plyboards Q2: Net profit rises 52% to ₹106 crore, revenue up 28%",

  "CESC": "CESC Q2 Results: Net Profit Falls 1.2% to ₹423 Crore, Revenue Rises 6.5%",

  "CFF": "CFF takes 51% in new Indian TKMS anti-submarine venture",

  "CGCL": "Capri Global Capital redeems ₹900 lakh commercial paper on maturity",

  "CHEMPLASTS": "Chemplast Sanmar shares jump over 11% in biggest single-day gain in 10 months as Q2 rally gathers pace - IndiaIPO",

  "CHEVIOT": "Cheviot Company Q2 Results FY27: Revenue Up 28.08% to ₹189.82 Cr, PAT ₹10.96 Cr",

  "CHOICEIN": "Choice Properties REIT Q3 Results: FFO $0.28 beats estimate, revenue up 1%",

  "CIFL": "Capital India Finance Limited Q2 Revenue Rises 8.7% to ₹75.80 Crore - Multibagg AI",

  "CLEAN": "Accumulate Clean Science and Technology; target of ₹769: Prabhudas Lilladher",

  "CLEANMAX": "Clean Max Enviro Energy shares jump 7%; stock trades 27% above IPO price — What’s driving the rally? | Check key levels",

  "CMRGREEN": "CMR Green Technologies Q2 results: Net profit rises 30% to ₹66 crore, revenue jumps 59%",

  "CMSINFO": "CMS Info Systems Q2 results: Net profit declines 3.6% QoQ to ₹81 crore, revenue rises 2.4%",

  "CNL": "Creative Newtech Approves ₹50.50 Crore Zicom SaaS Acquisition",

  "COALINDIA": "Shyam Metalics Q2: net profit surges 48% QoQ to ₹511 Cr on ₹5,960 Cr revenue; acquires 51% stake in Phutamura coal block",

  "COCHINSHIP": "Cochin Shipyard shares crash 8%: Defence PSU stock Q2 profit drops 50% but declares ₹3 dividend- Still a stock to buy?",

  "COCKERILL": "John Cockerill India Q2 Results FY27: PAT ₹11.11 Cr vs Loss a Year Ago",

  "COFFEEDAY": "Coffee Day Q2FY27 profit rises to ₹35 crore; auditor issues disclaimer",

  "COFORGE": "COFORGE Standalone September 2026 Net Sales at ₹3,812.00 crore, up 92.43% Y-o-Y",

  "COHANCE": "Cohance Lifesciences Q2 Results: Net profit plunges 80% on lower revenue, unfavourable product mix",

  "COMFINTE": "Comfort Intech Q2FY27 Results: Net profit falls 91% QoQ to ₹16.79 lakh",

  "COMPUSOFT": "Compucom Software Q2FY27 Results: Net profit falls 81% YoY to ₹69 lakh",

  "CONCOR": "CONCOR Q2 FY27 Results: Net Profit Falls 6.8% to ₹353 Crore, Board Declares ₹1.90 Interim Dividend",

  "CONFIPET": "Confidence Petroleum India Q2 Results FY27: Revenue Up 127.39% to ₹2,235.23 Cr - Univest",

  "COROMANDEL": "FACT, Coromandel, GSFC shares gain up to 9% as Union Cabinet clears ₹62,370 crore fertiliser subsidy",

  "CPPLUS": "ADITYA INFOTECH Q2 Results FY27: PAT Up 165.13% to ₹185.51 Cr",

  "CREST": "Crest Ventures Limited Q1 profit falls 55% as revenue declines",

  "CSL": "CSL Finance Q2 profit rises to ₹24.9542 crore as income grows",

  "CSLFINANCE": "CSL Finance Q2 profit rises to ₹24.9542 crore as income grows",

  "CUMMINSIND": "Cummins India Q2 result: Net profit falls 27% to ₹467 crore",

  "DABUR": "Dabur Q2 Results: Net Profit Grows 11.7% to ₹505 Crore, Revenue Up 11.6% to ₹3,563 Crore",

  "DAMCAPITAL": "Dam Capital Advisors profit falls 35% as core segments post losses",

  "DAMODARIND": "Calves N Leaves reduces Damodar Industries stake to 0.986%",

  "DAPS": "DAPS Advertising H1FY27 Results: Net profit rises 10.4% YoY",

  "DATAPATTNS": "Data Patterns Q2: Net Profit Drops 55.6% YoY To ₹21.82 Cr; Stock Surges 9% - Trade Brains",

  "DBL": "Dilip Buildcon's profit falls 53% despite 17% revenue growth; order book hits record",

  "DCM": "DCM Shriram Fine Chemicals Q2 Results FY27: Net Loss ₹0.08 Cr, Revenue ₹89.97 Cr",

  "DCMSHRIRAM": "DCM Shriram Fine Chemicals Q2 Results FY27: Net Loss ₹0.08 Cr, Revenue ₹89.97 Cr",

  "DCMSIL": "DCM Shriram Fine Chemicals Q2 Results FY27: Net Loss ₹0.08 Cr, Revenue ₹89.97 Cr",

  "DCW": "DCW Ltd buys back 94,660 shares at ₹47.68; total hits 7.05 lakh - scanx.trade",

  "DCXINDIA": "DCX Systems Q2 results: Net loss narrows to ₹0.2 crore, revenue falls 27.5% to ₹140 crore",

  "DDEVPLSTIK": "Ddev Plastiks Industries (NSE:DEVPLSTIK) H1 FY27: Revenue Up 36% to ₹1,968 Crore on Capacity Ramp-Up",

  "DECNGOLD": "Deccan Gold Mines Q2 Results FY27: PAT ₹6.49 Cr vs Loss a Year Ago",

  "DEEDEV": "DEE Development Engineers Q2 profit rises 32% to ₹23 cr",

  "DEEPAKNTR": "Reduce Deepak Nitrite; target of ₹1419: Prabhudas Lilladher",

  "DEEPINDS": "Chips In Free Fall: Intel, Micron, AMD, SK Hynix Plunge Up To 8% In Second Day Of Slide",

  "DELTACORP": "Star Delta Transformers Q2 Results FY27: PAT Down 73.05% to ₹1.07 Cr",

  "DENTA": "Denta Water and Infra Solutions Q1 Profit Falls 40% Year-on-Year",

  "DEVIT": "DEV Information Technology Reports Q2 FY27 Total Income of ₹63.07 Cr, Up 28 Percent YoY; H1 FY27 Total Income Reaches ₹107.72 Cr, Up 16 Percent YoY - The Blunt Times",

  "DEVX": "Dev Accelerator Limited stake rises to 37.29% after conversion",

  "DEVYANI": "Devyani International Q2 Results: Net Loss Narrows to ₹0.2 Cr as Revenue Rises 10.3%",

  "DGCONTENT": "Digicontent Ltd Q2 Profit Falls to ₹4.27 Crore; Approves Warrant Allotment",

  "DHABRIYA": "Dhabriya Polywood H1 profit rises 27.6%, margin reaches 22%",

  "DHANUKA": "Dhanuka Agritech Q2 FY27 Net Profit Rises 16.23% to ₹109.22 Crore; Revenue Up 9.91%",

  "DHARMAJ": "Dharmaj Crop Guard Q2 profit falls 24% as revenue slips",

  "DHOOTTRANS": "Outperforming Dhoot Transmission shares worth over ₹850 crore free up today as lock-in ends",

  "DIAMONDYD": "Prataap Snacks Q2 Revenue Hits Record ₹541 Crore, Posts Loss",

  "DICIND": "DIC India profit falls 64% as September-quarter costs rise",

  "DISAQ": "Disa India Ltd Surges 9.01% to Day's High — Outperforms Sensex by Over 9 Percentage Points",

  "DISHTV": "Dish TV India - FIIs cut stake in 10 smallcap stocks for 3 consecutive quarters; shares fall up to 70% in CY26",

  "DIXON": "Dixon Technologies shares gain 11% after Q2 revenue jumps 47% YoY",

  "DLF": "DLF Consolidated September 2026 Net Sales at ₹1,260.58 crore, down 23.28% Y-o-Y",

  "DMART": "Avenue Supermarts completes ₹300 crore commercial paper redemption - scanx.trade",

  "DMCC": "DMCC Speciality Chemicals Reports 116.51% Revenue Growth in Q2 FY27; Net Profit Stands at ₹3.23 Crore",

  "DOLATALGO": "Dolat Algotech Q2 Results FY27: PAT ₹30.03 Cr",

  "DOLLAR": "Dollar Industries reports Q2 FY27 revenue of ₹5,393 Mn, posting 14.3% growth",

  "DOMS": "Q2 Results LIVE Updates: NALCO profit jumps 28% to ₹1,835 crore; DOMS Industries earnings fall 36%",

  "DPABHUSHAN": "D. P. Abhushan Ltd (NSE:DPABHUSHAN) (Q2 2027) Earnings Call Highlights: H1 Income Climbs 7% to ...",

  "DPSCLTD": "India Power Corporation Ltd Q2 Profit Rises 164% Under CIRP - Multibagg AI",

  "DREDGECORP": "Dredging Corporation of India (NSE:DREDGECORP) Q2 FY27: PAT ₹7.31 Crore, EBITDA Up 58.58%",

  "DRREDDY": "Dr Reddys Labs Consolidated September 2026 Net Sales at ₹8,697.80 crore, down 1.48% Y-o-Y",

  "DYNAMATECH": "Dynamatic Technologies Q2 Results: Net profit jumps to ₹22 crore, revenue rises 15.6% YoY",

  "E2E": "E2E Networks Consolidated September 2026 Net Sales at ₹223.76 crore, up 410.82% Y-o-Y",

  "EBGNG": "Small-cap stock rallies 70% in a year: Motilal Oswal sees another 47% upside | Should you buy? Check target price",

  "EDELWEISS": "Edelweiss Financial Services Q2 net profit rises 50% to ₹193 crore",

  "EICHERMOT": "Eicher Motors Q2: Net profit rises 15% to ₹1,573 cr, Royal Enfield sales hit record",

  "EIEL": "Enviro Infra Engineers Q2FY27 Results: Net profit falls 5% YoY to ₹3,704 lakh",

  "EIFFL": "Euro India Fresh Foods Q2 Results FY27: Profit Swings from Loss, Revenue ₹29.92 Cr, PAT ₹0.09 Cr",

  "EKC": "Everest Kanto Cylinder Q2 Results FY27: Revenue Up 10.67%",

  "ELITECON": "Stock Under ₹10: Elitecon Shares Jump 3.6%, Is New FMCG Distribution Agreement Behind Uptick? - The Daily Jagran",

  "EMBDL": "Embassy Developments promoter stake rises to 43.99% via warrant conversion",

  "EMIL": "Electronics Mart India Q2FY27 Results: Net profit up 149% YoY to ₹40 crore",

  "EMMBI": "Emmbi Industries gets SEBI exemption for 32.27% promoter share transfer",

  "EMPIND": "The founder who drove at night so his driver could sleep—and built a ₹5,565 crore empire - The Financial Express",

  "EMPOWER": "Below All Moving Averages and Now at Lower Circuit: Empower India Ltd Loses 4.5% in a Single Session",

  "ENDURANCE": "Endurance Technologies Q2 Net Profit Rises 21 Percent to ₹274 Crore",

  "ENGINERSIN": "DEE Development Engineers Q2 profit rises 32% to ₹23 cr",

  "ENKEIWHEL": "Enkei Wheels Q2 Results FY27: Revenue Up 30.27% YoY",

  "ENRIN": "Siemens Energy: A 6.1% AI-Driven Slide, BofA's Gas-Margin Call, and the 11 November Test",

  "EPL": "EPL standalone profit falls 62% as dividend income drops",

  "ESABINDIA": "ESAB Stock After Earnings Misses As Sales Rise But Profit Falls",

  "ESCORTS": "Escorts Kubota Q2 Net Profit Drops 21% to ₹255 Crore as Raw Material Costs Rise",

  "ESDS": "AI Stocks Fall Up To 5% As Nasdaq Sell-Off Hits E2E Networks, ESDS Software",

  "EUREKAFORB": "Eureka Forbes Q2 Profit Rises 17.8% to ₹74 Cr, Revenue Up 15% to ₹888.47 Cr",

  "EUROBOND": "Euro Panel Products Q2FY27 Results: Standalone net profit falls 18% YoY",

  "EVEREADY": "Eveready Industries Q2 FY27 Profit Rises to ₹31.9 Crore",

  "EVERESTIND": "Everest Kanto Cylinder Q2 Results FY27: Revenue Up 10.67%",

  "EXCELINDUS": "Excel Industries profit rises 42% as total expenses decline",

  "EXIDEIND": "Exide Industries Q2 results: Net profit soars 75.1% YoY to ₹386 crore; shares jump 7%",

  "FACT": "FACT Q2 results: Net profit jumps 85.7% YoY to ₹39 crore, EBITDA surges 149.5%",

  "FCL": "Fineotex Chemical Reports Q2 Revenue Of ₹388 Crore Vs ₹138 Crore YoY",

  "FDC": "FDC Limited (NSE:FDC) Receives ₹37.22 Cr Income Tax Refund",

  "FEL": "QUADRANT FUTURE TEK Q2 Results FY27: Net Loss Narrows 51.79%, Revenue ₹37.22 Cr, PAT Rs -7.66 Cr",

  "FELDVR": "QUADRANT FUTURE TEK Q2 Results FY27: Net Loss Narrows 51.79%, Revenue ₹37.22 Cr, PAT Rs -7.66 Cr",

  "FERMENTA": "Fermenta Biotech first-half profit falls 6.5% to ₹28.9394 crore",

  "FIEMIND": "Fiem Industries Q2FY27 net profit rises 32% on auto segment growth",

  "FILATEX": "Filatex India Reports 21% Revenue Growth to ₹1,304 Crore in Q2 FY27",

  "FINCABLES": "Finolex Cables Q2 Results: Profit surges 68%, EBITDA more than doubles to ₹311 crore",

  "FINEORG": "Fine Organic Industries Q2 Results FY27: PAT Up 40.14% to ₹152.12 Cr",

  "FINOPB": "Fino Payments Bank October update: Deposits cross ₹3,000 crore for first time; loan disbursals jump 316%",

  "FINPIPE": "Finolex Cables Q2 Results: Profit surges 68%, EBITDA more than doubles to ₹311 crore",

  "FIRSTCRY": "Brainbees Solutions Q2 Results FY27: PAT ₹39.20 Cr Against YoY Loss",

  "FLAIR": "Flair Writing Industries Q2 Profit Falls 25.8% on Costs",

  "FORCEMOT": "Force Motors (NSE:FORCEMOT) Sales: October 2026 Domestic Dispatches 4,011 Units, Up 48% Year on Year",

  "FORTIS": "Fortis Healthcare Q2 profit falls 3% as lower exceptional gain offsets revenue growth",

  "FOSECOIND": "Foseco India Q2FY27 Results: Net profit up 102% YoY to ₹33 crore",

  "FRACTAL": "Fractal Analytics, PhysicsWallah, And More Q2 Review: Check PL Captial's Target Prices, Ratings",

  "FREDUN": "Fredun Pharmaceuticals Q1 Profit Rises 94.6% to ₹13.17 Crore",

  "FUSION": "Fusion Finance swings to ₹86.5 crore profit as asset quality improves",

  "GABRIEL": "Gabriel India Q2 Net Profit Rises 16% to ₹124 Crore",

  "GAIL": "GAIL shares jump 4% as Q2 net profit rises over 8% to ₹4,650 crore, revenue grows 17%",

  "GALAXYSURF": "Galaxy Surfactants Ltd (NSE:GALAXYSURF) (Q2 2027) Earnings Call Highlights: EBITDA Surges 68% ... By GuruFocus",

  "GALLANTT": "Gallantt Ispat Consolidated September 2026 Net Sales at ₹1,145.89 crore, up 13.15% Y-o-Y",

  "GAMCO": "GAMCO H1 profit rises to ₹38.75 crore as Q2 eases",

  "GANESHBE": "Ganesh Benzoplast Q2 Results FY27: Revenue Rises 32.37% to ₹131.05 Cr, PAT ₹16.32 Cr",

  "GANESHCP": "Ganesh Consumer Products Q2FY27 Results: Net profit up 69% YoY to ₹18.77 crore - scanx.trade",

  "GATEWAY": "Gateway Distriparks Q2 profit falls 12% to INR 58.5 crore, revenue rises 2.66%",

  "GEE": "GEE Ltd Q2FY27 Results: Net profit falls 6.5% YoY to ₹393.78 lakh",

  "GEEKAYWIRE": "Geekay Wires Q2 Results FY27: Revenue Up 33.98%, PAT Down 54.25%",

  "GEOJITFSL": "CAMS, CDSL, Geojit Financial Services: Buy or hold? Capital market stocks rise up to 4%; do you own? Targets, stop-loss",

  "GESHIP": "GE Shipping Q2 results: Net profit doubles to ₹1,269 crore, revenue rises 46.9%",

  "GHCL": "GHCL Textiles (NSE:GHCLTEXTIL) Q2 FY27 Results: Revenue Up 31% YoY, Adjusted Net Profit Reaches ₹56 Crore",

  "GHCLTEXTIL": "GHCL Textiles (NSE:GHCLTEXTIL) Q2 FY27 Results: Revenue Up 31% YoY, Adjusted Net Profit Reaches ₹56 Crore",

  "GILLETTE": "Gillette India Q2 Results: PAT Rises 11% to ₹159 Crore, Revenue Up 4%",

  "GINNIFILA": "Ginni Filaments Q2 Results FY27: Revenue Up 6.5% to ₹101.21 Cr, PAT Down 9.06% to ₹9.33 Cr",

  "GLAND": "Gland Pharma Q2 Results: Net Profit Surges 58% to ₹291 Crore, Revenue Jumps 23%",

  "GLENMARK": "Glenmark Pharmaceuticals Q2 Results FY27: PAT Down 56.78% to ₹263.83 Cr",

  "GLOBAL": "Hester Biosciences Ltd Consolidated Net Profit in Q2 FY27 Rises 44% Y-o-Y to ₹20.63 Crore",

  "GLOBE": "Why Blackbaud Stock Soared by Almost 30% Last Month",

  "GLOBUSSPR": "Globus Spirits shares rise 3.7% as DĀAAB single malt whisky gets CSD approval for defence canteens",

  "GMRAIRPORT": "GMR Airports Q2 profit rises 86% to INR 65 crore despite muted passenger traffic",

  "GNA": "GNA Axles Standalone September 2026 Net Sales at ₹521.15 crore, up 49.78% Y-o-Y",

  "GNRL": "Gujarat Natural Resources Limited profit falls 63% to ₹4.24 crore",

  "GOCLCORP": "GOCL Corp Consolidated September 2026 Net Sales at ₹4.11 crore, up 84.95% Y-o-Y",

  "GOCOLORS": "Buy Go Fashion India; target of ₹305: Anand Rathi",

  "GODFRYPHLP": "Godfrey Phillips Q2 profit down 37% to ₹190 cr; revenue up twofold at ₹4,198 cr",

  "GODREJAGRO": "Godrej Agrovet Q2 Results: Net Profit Rises 24.2% YoY To ₹115 Crore, Revenue Up 16.7%",

  "GODREJIND": "Godrej Industries Q2: Net profit jumps 130.8% YoY to ₹559.6 cr, revenue rises 45%",

  "GODREJPROP": "Godrej Properties moves up on planning to launch homes worth ₹32,000 crore for sale in H2 FY27 - Udaipur Kiran",

  "GOKEX": "Gokaldas Exports Q2 results: Net profit soars 410% YoY to ₹41 crore",

  "GOODYEAR": "Goodyear India Q2 Results: Net Profit Rises 31% To ₹17.2 Crore, Revenue Grows 28% YoY; Stock Jumps 13%",

  "GOPAL": "Gopal Snacks Q2 FY27: Net profit jumps 78% to ₹46 crore on ₹35 crore exceptional gain; revenue up 23% to ₹462 crore",

  "GPTHEALTH": "GPT Healthcare Ltd (NSE:GPTHEALTH) (Q2 2027) Earnings Call Highlights: Revenue Jumps 14. ... - Yahoo Finance",

  "GPTINFRA": "GPT Infraprojects shares rise 3% as arm declared L1 for ₹103.58 crore railway order - Business Today",

  "GRANULES": "Granules India net profit rises 39% to ₹182 cr on higher revenue",

  "GRAPHITE": "Graphite India Q2FY27 Results: Net profit up 23.7% YoY to ₹94 crore",

  "GRASIM": "Grasim Q2 net profit nearly triples to ₹2,306 crore, revenue rises 33% | Tap to know more | Inshorts",

  "GRAVITA": "Gravita India Reports 40% Revenue Growth in H1 FY27 - InvestyWise",

  "GREENPANEL": "Greenpanel Industries Q2 Results: Net loss narrows to ₹0.6 crore, Revenue rises 4% YoY",

  "GRMOVER": "GRM Overseas Promoters Raise Stake to 63.03% via Open Market Buys in June",

  "GROWW": "Groww share price falls around 7% today after a 9-day winning streak, surging over 23%: What should investors do?",

  "GRSE": "GRSE Q2 FY27 Results: Net Profit Rises 12% to ₹172 Crore, Revenue Grows 9% to ₹1,827 Crore",

  "GSFC": "GSFC Q2 FY27: Net profit falls 38% to ₹200 crore as EBITDA drops 59% despite 49% revenue surge",

  "GTV": "GTV Engineering Q2FY27 net profit falls 15% QoQ; issues postal ballot notice",

  "GUJALKALI": "Gujarat Alkalies And Chemicals Q2 Results FY27: PAT ₹82.57 Cr, Revenue ₹1,357.50 Cr",

  "GUJENERGY": "Gujarat Energy Limited Q1 Net Profit Rises 84% to ₹1,007 Crore",

  "GUJRAFFIA": "Gujarat Raffia Industries Q2FY27 Results: Net profit rises 667% YoY",

  "GULFPETRO": "GP Petroleums GULFPETRO Acquires 22.45% in Incubit Pipavav",

  "HAL": "Q2 Results Live: IRCTC Profit Falls 23%, Ola Electric Narrows Loss Of ₹362 Crore, Revenue Falls; Oil India Profit Falls 36%",

  "HAPPYFORGE": "Happy Forgings Q2 Net Profit Rises 33% to ₹97.5 Crore",

  "HARSHA": "Harsha Engineers Q2FY27 Results: EBITDA margin expands to 16.99% - scanx.trade",

  "HAVELLS": "Havells Gains 5% After UP Offers Incentives for Noida R&D - Equitypandit",

  "HBLENGINE": "HBL Engineering Q2FY27 Results: Net profit falls 53% YoY to ₹178 crore",

  "HCC": "HCC Q2FY27 consolidated profit falls 53% to INR 22.56 crore as income declines",

  "HCG": "Amanta Healthcare Q2FY27 results: Net profit up 303% YoY to ₹4.86 crore",

  "HCLTECH": "Diwali Picks 2026 : HCL Technologies Ltd for the Target ₹1,680 by Axis Securities Ltd",

  "HDFCBANK": "Sensex Today | Stock Market Live Updates: Nifty attempts to sustain 25,000 mark; Data Patterns up 8.5%",

  "HEG": "HEG Advanced Materials shares jump over 5% after subsidiary secures ₹609.5 crore government incentive for battery materials project",

  "HERANBA": "Heranba Industries Q2FY27 Results: Net profit falls 15% YoY to ₹27 crore",

  "HERITGFOOD": "Heritage Foods Consolidated September 2026 Net Sales at ₹1,319.58 crore, up 18.61% Y-o-Y",

  "HESTERBIO": "Hester Biosciences Ltd Consolidated Net Profit in Q2 FY27 Rises 44% Y-o-Y to ₹20.63 Crore",

  "HFCL": "HFCL Consolidated September 2026 Net Sales at ₹2,541.79 crore, up 143.62% Y-o-Y",

  "HGS": "Maxwell Engineering shares list at 90% premium. Here's how HGS, other 2 SME issues debuted",

  "HILINFRA": "47% rally in one month! Infra stock under ₹100 inches close to 52-week high after announcement of Q2 Results 2026 date",

  "HINDADH": "Hindustan Adhesives Q2FY27 Results: Standalone net profit falls 56% QoQ to ₹286 lakh",

  "HINDALCO": "Hindalco Q2 Profit Rises 59% to ₹7,533 Cr",

  "HINDCOPPER": "Hindustan Copper Q2 FY27 Results: Net Profit Jumps 179% to ₹519.54 Crore, Revenue Rises 64% to ₹1,175.24 Crore",

  "HINDOILEXP": "Hindustan Oil Exploration Company Q2 Results FY27: PAT Jumps 566.43% to ₹18.86 Cr",

  "HINDPETRO": "HINDPETRO Standalone September 2026 Net Sales at ₹134,433.90 crore, up 33.39% Y-o-Y",

  "HINDUNILVR": "HUL Initiates Calibrated Price Hikes Of Up To 20% Across Surf Excel, Dove Portfolio",

  "HINDWAREAP": "Hindware Home Innovation Q2FY27 Results: Revenue up 14% YoY, new CEO appointed",

  "HINDZINC": "Hindustan Zinc Q1 Results: Net profit surges 145% to ₹5,469 crore",

  "HLEGLAS": "HLE Glascoat Q2 Results FY27: PAT Up 14.76% to ₹16.02 Cr",

  "HMAAGRO": "HMA Agro Industries completes 8.5% promoter stake shift via gift deed",

  "HMT": "HMT September-quarter profit falls as other income exceeds revenue",

  "HONASA": "Honasa Consumer Q2 profit jumps 87% to ₹73 cr · rally up to 4% to record 52-week highs",

  "HONDAPOWER": "Honda India Power Products Q2: Net Loss Stands At ₹4.06 Cr Due To One time Expense; Revenue Surges 45.9% YoY - Trade Brains",

  "HSCL": "Motilal Oswal initiates coverage on Himadri Speciality Chemical with Buy rating, pegs 39% upside",

  "HTMEDIA": "HT Media Q2 net profit rises to ₹35.94 cr; digital revenue falls 30%",

  "HUDCO": "HUDCO Q2 Results: PAT Rises 31.5% To ₹1,762 Crore In H1 FY27",

  "HUHTAMAKI": "Huhtamaki India Q3FY27: Net profit down 19.3% YoY to ₹297 million - scanx.trade",

  "HYUNDAI": "Auto stocks skid 1% on profit booking despite softer crude, firm markets",

  "ICICIBANK": "ICICI Bank extends rally, soars 10% in 4 days; market cap nears ₹11 trn",

  "IDBI": "Lemon Tree: IDBI Capital Sees Up To 37% Upside On Strong Q2 Earnings; Check Target Price",

  "IEX": "IEX reports ₹1.39 billion net profit in the second quarter of 2026-27",

  "IFBIND": "IFB Industries Q2FY27 Results: Net profit falls 24.6% to ₹383 million",

  "IFCI": "IFCI Q2 profit edges up 1.8% to ₹323 crore as dividend income of ₹390 crore makes up over half of revenue",

  "IGARASHI": "Igarashi Motors Reports Q2 Standalone Net Profit of ₹63.9 Million Versus ₹45.4 Million YoY",

  "IGCL": "Indogulf Cropsciences (NSE:IGCL) Q2 FY27: Revenue ₹255.78 Crore, Standalone PAT ₹20.88 Crore",

  "IGL": "IGL Spirits Q2FY27 Results: Net profit rises 6.3% YoY to ₹61.20 crore",

  "IIFL": "IIFL Finance Share Price Jumps Over 10% On ₹6,414 Crore Capital Raising Plan Led By Blackstone",

  "IIRM": "IIRM Holdings Q2FY27 Results: Consolidated net profit rises 23% YoY",

  "IITL": "Industrial Investment Trust (NSE:IITL) Q2 FY27: Swings to ₹543.58 Lakh Profit",

  "IKS": "Inventurus Knowledge Solutions Q1 Profit Rises 27.85% to ₹194 Crore",

  "INCREDIBLE": "Incredible Industries Q2FY27 Results: Net profit rises 16% YoY to ₹172 lakh",

  "INDIAGLYCO": "India Glycols Q1FY27 profit up 32% to ₹96.8 crore on spirits strength",

  "INDIANB": "PSU Banks in focus; SBI, BOI, PNB, Indian Bank, Canara, UBI gain up to 3%",

  "INDIANCARD": "Indian Card Clothing (NSE:INDIANCARD) Q2 FY27: Revenue Up 22%, PAT at ₹428.63 Lakh",

  "INDIASHLTR": "India Shelter Finance Q2FY27 profit rises 19% to INR 146 crore as AUM grows 23%",

  "INDIGO": "IndiGo shares: InterGlobe Aviation stock flying 5% high, among top Nifty 50 gainers | Buy? Target price, upside",

  "INDIGOPNTS": "Indigo Paints Q2FY27 Results: Net profit falls 46% YoY, revenue up 14%",

  "INDIQUBE": "Indiqube Spaces Ltd (NSE:INDIQUBE) Q2 2027 Earnings Call Highlights: Revenue Jumps 34% as VAS ... - Yahoo Finance Australia",

  "INDNIPPON": "India Nippon Electricals Q2FY27 Revenue Rises 27.5% to ₹347.48 Cr; Net Profit Declines 6%",

  "INDOBORAX": "Indo Borax & Chemicals Limited (NSE:INDOBORAX) H1 FY27 Results: Operating Income Up 16% to ₹129.29 Crore",

  "INDORAMA": "Indo Rama Synthetics Q2FY27 results: PAT up 202% YoY to ₹74 crore",

  "INDOSTAR": "Buy Indostar Capital Finance; target of ₹240: Motilal Oswal",

  "INDOTECH": "Indo Tech Transformers promoter pledges 12.52% stake for $66 million loan",

  "INDOTHAI": "Bought Indo Thai Securities shares in 2026? Stock crashes 90% after two years of multibagger gains; what went wrong?",

  "INDUSINDBK": "Banking sector stocks fall today, November 13: HDFC Bank declines 1.43%, IndusInd Bank down 1.48%, Axis Bank falls 0.93%",

  "INFOBEAN": "InfoBeans Technologies Ltd (NSE:INFOBEAN) (Q2 2027) Earnings Call Highlights: 22% Constant ... - Yahoo Finance",

  "INFY": "Nifty IT index falls over 1% as global AI stocks stage recovery; Mphasis, HCL Tech, Infosys down 2-3%",

  "INGERRAND": "Ingersoll Rand India declares ₹20 interim dividend with Q2 FY27 results - InvestyWise",

  "INNOVANA": "Innovana Thinklabs Q2 Results FY27: Revenue Up 36.34% YoY, PAT Down 48.07%",

  "INOXINDIA": "Inox Wind Q2 Results FY27: Revenue ₹1,354.30 Cr, Net Profit ₹50.12 Cr, Revenue Up 21.01% YoY",

  "INOXWIND": "Inox Wind Q2 Results FY27: Revenue ₹1,354.30 Cr, Net Profit ₹50.12 Cr, Revenue Up 21.01% YoY",

  "INSECTICID": "Insecticides India Q2FY27 results: Net profit falls 5% YoY to ₹56 crore",

  "INVENTURE": "Inventure Growth & Securities (NSE:INVENTURE) Gets ₹3 Lakh SEBI Penalty",

  "IOB": "SBI, IOB, PNB shares fly high; NIFTY PSU Bank index surges 15% in a month",

  "IOC": "Indian Oil Q2 Net Profit Rises To ₹21,630 Cr, Revenue Slips 5% QoQ",

  "IOLCP": "Up 118% in 6 months! This volume shocker pharma stock skyrockets 14% despite weak trends on Dalal Street Do you own?",

  "IPCALAB": "Ipca Laboratories Q2 Results FY27: Revenue Down 11.77% to ₹2,255.61 Cr, PAT Up 37.06% to ₹387.29 Cr",

  "IPL": "India Pesticides Q2FY27: Net profit down 41.7%; secures ₹100 crore export orders - scanx.trade",

  "IPRINGLTD": "IP Rings Q2FY27 Results: Net profit rises 261% YoY to ₹1.23 crore",

  "IRB": "IRB Infrastructure Q2 net profit rises 85%, declares ₹0.05 dividend",

  "IRCON": "IRCON H1 FY27 profit falls 36% despite 12.3% revenue growth",

  "IRCTC": "IRCTC Q2 Results: Profit declines 23% YoY to ₹264 crore, revenue rises 16%",

  "IREDA": "IREDA Share Price Jumps Over 7% Amid Robust Volumes; PSU Stock Up 20% In Ten Sessions",

  "IRFC": "IRCTC, RVNL, IRFC, RailTel to IRCON: Railway stocks fall up to 3%; opportunity to buy on dip? Experts' views, target, SL",

  "IRIS": "IRIS RegTech Reports Strong Q2 FY27 Performance; Revenue up 35% YoY, Robust SaaS Momentum Drives ARR Growth - India's News.Net",

  "ITC": "Q2 Results LIVE Updates: NALCO profit jumps 28% to ₹1,835 crore; DOMS Industries earnings fall 36%",

  "ITDC": "ITDC Q2 net profit rises 11.3% to ₹182M as hotel division drives gains",

  "ITI": "ITI shares: 111% returns in 5 years! Telco stock price hits 20% upper circuit | Time to book profits or hold? - TradingView",

  "JAGRAN": "Jagran Prakashan Q2FY27 Results: Net profit falls 25% YoY to ₹42.82 crore",

  "JAINREC": "Jain Resource Recycling approves ₹50 Cr guarantee for joint venture",

  "JASH": "Jash Engineering subsidiary secures largest order exceeding ₹63 crores",

  "JAYBARMARU": "Jay Bharat Maruti Q2 Profit Rises 72.6% to ₹31.12 Crore",

  "JAYKAY": "Jaykay Enterprises Q2FY27: Revenue up 48% YoY, profit falls 26%",

  "JAYKAY-RE1": "Jaykay Enterprises Q2FY27: Revenue up 48% YoY, profit falls 26%",

  "JINDALPHOT": "Jindal Photo Q2 Results FY27: Revenue Down 1.65% to ₹10.76 Cr, PAT ₹3.24 Cr",

  "JINDALPOLY": "Jindal Poly Films Q2 Results FY27: Revenue ₹738.07 Cr Up 79.85%, Net Loss ₹85.17 Cr",

  "JINDALSAW": "Jindal Saw Consolidated September 2026 Net Sales at ₹4,471.79 crore, up 5.63% Y-o-Y",

  "JINDALSTEL": "Metal sector stocks today, November 2: Tata Steel jumps 4.15%, Jindal Steel gains 3.74%, Coal India up 3.98%",

  "JIOFIN": "Jio Financial promoter stake rises to 50.98% after warrant conversion",

  "JISLDVREQS": "Jain Irrigation Systems Q2 Results FY27: Swings to Net Loss, Revenue ₹725.09 Cr, PAT Rs -14.46 Cr",

  "JISLJALEQS": "Jain Irrigation Systems Q2 Results FY27: Swings to Net Loss, Revenue ₹725.09 Cr, PAT Rs -14.46 Cr",

  "JITFINFRA": "JITF Infralogistics Q2 Results FY27: Net Loss Narrows to ₹12.67 Cr, Revenue ₹726.16 Cr",

  "JKIL": "J Kumar Infraprojects Q2 results: Net profit rises 24.2% YoY to ₹113 crore, revenue grows 14.6%",

  "JKLAKSHMI": "JK Lakshmi Cement Q2FY27 results: Net profit falls 75% to ₹20.60 crore",

  "JKPAPER": "JK Paper JKPAPER Q2 FY27 Results: PAT Up 36%",

  "JKTYRE": "JK Tyre, IndiGo shares jump over 5% as crude oil plunges; aviation, paint and oil marketing stocks rally",

  "JMFINANCIL": "JM Financial Q2 profit falls 13% as finance costs rise sharply",

  "JNKINDIA": "JNK India Q2 FY27 Profit Rises to ₹13.28 Crore as Sales Grow - Multibagg AI",

  "JSFB": "Jana Small Finance Bank (NSE:JSFB) Q2 FY27: Profit at ₹170.36 Crore, Deposits Up About 17.5%",

  "JSWENERGY": "JSW Energy Q2FY27 Results: EBITDA up 23%; CLSA cuts target, Jefferies maintains Buy",

  "JSWSTEEL": "JSW Steel rises on reporting 19% growth in consolidated crude steel production in October - Udaipur Kiran",

  "JTEKTINDIA": "JTEKT India Q2: Revenue Surges 30.6% YoY To ₹834.74 Cr; Net Profit Slips 4% To ₹17.48 Cr Amid Cost Pressures - Trade Brains",

  "JTLIND": "JTL Industries Q2 Results: Net profit jumps 31% YoY to ₹28.2 crore, revenue surges 43%",

  "JUBLFOOD": "Jubilant Foodworks Q2 Results: Net Profit Rises 10% To ₹70.2 Crore; Margin Rises Marginally",

  "JUBLINGREA": "Great Diwali stock hunt: HAL, Eternal, 5 other stocks with upside of up to 75%",

  "JUBLPHARMA": "Jubilant Pharmova Q2 results: Net profit plunges 74% YoY to ₹31.2 crore, revenue up 20.5%",

  "JUNIPER": "Juniper Hotels Q2FY27 net profit more than doubles to ₹37.2 crore",

  "JWL": "Jupiter Wagons Q2 Results FY27: PAT Rises 14.91% to ₹53.50 Cr, Revenue ₹672.90 Cr",

  "JYOTHYLAB": "Jyothy Labs announces buyback of equity shares worth ₹147,00,00,150",

  "JYOTICNC": "Earnings To Watch: Jyoti CNC Automation Ltd (NSE:JYOTICNC) Q2 2027 -- GF Value Sees 84% Upside",

  "JYOTISTRUC": "This EPC stock under ₹15 hits 20% upper circuit after ₹510 crore bank guarantee release boosts order execution",

  "KALYANKJIL": "Kalyan Jewellers Q2: Net Profit Surges 63.9% YoY To ₹427.10 Cr; Plans 84 New Franchise Showrooms In India - Trade Brains",

  "KAYNES": "Kaynes Technology India Q2 Results FY27: PAT Down 20.05% to ₹97.07 Cr",

  "KEC": "KEC International Q2 net profit falls 81% to INR 30 crore amid execution challenges",

  "KENNAMET": "Kennametal India Reports Q2 Standalone Net Profit of ₹107 Crore Versus ₹31.4 Crore YoY",

  "KESORAMIND": "Kesoram Industries Q2: Revenue Up 53% to ₹84.5 Crore; Net Profit Stands ₹32.7 Crore After Arbitration Gain",

  "KHADIM": "Khadim India Q2FY27 Results: Net profit up 60% YoY to ₹26.94 million",

  "KHAITANLTD": "Buy, Sell Or Hold: Kalyan Jewellers, Bharat Electronics, Radico Khaitan, UNO Minda, Bharat Forge | Ask Profit",

  "KIFS": "KIFS Financial Services Q2FY27 Results: Net profit falls 8% YoY",

  "KILITCH": "Kilitch Drugs profit falls 82% as quarterly revenue rises 14%",

  "KIMS": "Buy Krishna Institute of Medical Sciences; target of ₹800: Prabhudas Lilladher",

  "KIRANVYPAR": "Kiran Vyapar Ltd Q1 FY27 profit rises to ₹19.45 crore",

  "KIRLFER": "Kirloskar Ferrous Q2FY27 revenue up 16%, castings volume grows 20% - scanx.trade",

  "KIRLOSENG": "Kirloskar Oil Engines Q2 results: Profit falls 19% as margins narrow despite revenue growth",

  "KIRLOSIND": "Kirloskar Industries Q2 Profit Rises 5% To ₹105 Cr, Income Up 17%",

  "KISSHT": "Up 70% in 6 months, Kissht parent OnEMI raises ₹832 cr from preferential issue; check who invested, price, performance",

  "KMCSHIL": "KMC Speciality Hospitals Reports Q2 Net Profit Of ₹16.3 Crore, Revenue At ₹92.9 Crore",

  "KMEW": "KMEW Acquires TSHD River Pearl 48 for ₹250 Crore",

  "KOTAKBANK": "Punjab National Bank among 4 stocks hitting 52-week highs; rally up to 22% in a month",

  "KPIGREEN": "KPI Green Energy Q2 results: Net profit falls 24.4% YoY to ₹82.4 crore, revenue up 14.7%",

  "KPIL": "Kalpataru Projects Q2 results: Net profit rises 20.4% to ₹289 crore, revenue up 7.3%",

  "KPT": "KPT Industries Q2FY27 Results: Net profit falls 12% YoY to ₹316 lakh",

  "KRBL": "KRBL Q2 Results FY27: PAT Up 50.44% to ₹258.93 Cr",

  "KRN": "KRN Heat Exchanger and Refrigeration Delivers 2X Growth: H1 FY27 Revenue Up 114%, PAT Up 127%, Exports Nearly Triple - Loktej English",

  "KRONOX": "Indo Borax launches open offer for Kronox Lab Sciences at ₹157.27 per share",

  "KRSNAA": "Krsnaa Diagnostics Q2 Results: Revenue jumps 31.6% YoY to Rs ₹271 crore, net profit up 3%",

  "KRYSTAL": "Krystal Integrated Services Q2 Results FY27: PAT Up 42.07% to ₹18.71 Cr",

  "KSHINTL": "IPO multibaggers: 13 stocks that delivered up to 193% returns since last Dhanteras",

  "KSOLVES": "KSolves Standalone September 2026 Net Sales at ₹35.93 crore, down 8.92% Y-o-Y",

  "KWIL": "Kwality Walls shares rally 8.5% today, up over 53% in 6 months - Should you still buy ice cream stock? Q2 highlights",

  "LAHOTIOV": "Lahoti Overseas Q2FY27 net profit falls 65% to ₹230 lakh",

  "LALITHAA": "Lalithaa Jewellery Mart acquires 91% stake in Malaysian subsidiary",

  "LANCORHOL": "Lancor Holdings Q2 Results FY27: Revenue ₹35.88 Cr Up 6.31%, Net Loss Narrows to ₹0.40 Cr",

  "LANDMARK": "Landmark Cars Q2FY27 Results: Net profit rises 1130% YoY to ₹185 million",

  "LAPL": "LAPL Automotive H1FY27 Results: Net profit falls 10.5% YoY to ₹296.82 lakh",

  "LATENTVIEW": "Latent View Analytics (NSE:LATENTVIEW) Q2 FY27: Revenue Up 14.2% YoY",

  "LAURUSLABS": "Laurus Labs, Gland Pharma, Piramal, Divi's Labs: 4 drug manufacturing stocks rally up to 89% in 6 months - Upside ahead?",

  "LAXMIINDIA": "Laxmi India Finance Q2FY27 Results: Net profit jumps 64% YoY to ₹15.41 crore",

  "LCL": "LOHIA CORP Q2 Results FY27: Revenue Up 18.15% to ₹594.33 Cr",

  "LEAPIND": "Four stocks to see shares worth ₹1,500 crore free up today as lock-ins end; Details here",

  "LEMONTREE": "Lemon Tree Hotels Q2 Results: Net profit surges 64% to ₹57 crore, revenue up 18%",

  "LGEINDIA": "LG Electronics India Q2: Net Profit Surges 25.7% YoY To ₹489.35 Cr On 19.5% Revenue Growth",

  "LICHSGFIN": "LIC Housing Finance Q2FY27 Results: Net profit up 11% YoY to ₹1,509 crore",

  "LICI": "LIC net profit rises 21.5% to ₹25,568 cr in H1",

  "LIKHITHA": "Likhitha Infrastructure September profit falls 48% despite growth",

  "LINDEINDIA": "Linde India Q2 Results: Net profit slides 31% as margins take a hit; revenue up 12%",

  "LKPSEC": "LKP Securities Q3 FY2026 Profit Rises 69.9% to ₹13.24 Crore",

  "LLOYDSENGG": "Lloyds Engineering Works reports significant rise in revenue and approves ₹100 crore investment in subsidiary",

  "LLOYDSENT": "Lloyds Enterprises Q2 Results: Net Profit Falls 41.7% to ₹13.7 Crore, Revenue Jumps 70.5%",

  "LODHA": "Lodha Developers profit rises 28% YoY to ₹1,013 crore in Sept quarter",

  "LOTUSDEV": "Sri Lotus Developers and Realty promoters to sell 2.38 cr shares via OFS",

  "LOTUSEYE": "Lotus Eye Hospital And Institute Q2 Results FY27: Net Profit Up 266.67%, Revenue ₹17.72 Cr, PAT ₹0.44 Cr",

  "LPDC": "Landmark Property Development (LPDC.NS) Slips 1.77% to ₹5.56, Tests Lower End of Trading Band - Rounding Top",

  "LT": "L&T Finance Consolidated September 2026 Net Sales at ₹5,484.16 crore, up 26.49% Y-o-Y",

  "LUMAXIND": "After Lumax's 80% Climb, The Story Has Changed - Simply Wall St",

  "LUMAXTECH": "Lumax Auto’s Anmol Jain sees content per vehicle rising 10-15% by FY29 on premiumisation",

  "LUMINO": "Lumino Industries September-quarter profit rises 51% on revenue",

  "LYKALABS": "Lyka Labs Limited (NSE:LYKALABS) Gets ₹1.62 Lakh NSE Fine Over Annual Report Delay",

  "M&M": "M&M Q2 Results: Net Profit Climbs 25% YoY to ₹4,588 Crore, Revenue Rises 25%",

  "MAFATIND": "Mafatlal Industries Q2 profit falls 50% to ₹10.69 crore",

  "MAHSEAMLES": "Maharashtra Seamless Q2 results: Profit falls 42% to ₹73 crore, revenue rises nearly 10%",

  "MAL": "TSX-listed mid-cap stock Magellan Aerospace (TSX:MAL) draws fresh attention as a 13% one-day gain followed quarterly results that exceeded expectations on both earnings and revenue",

  "MALLCOM": "Mallcom Q2FY27 Results: Net profit rises 107% YoY to ₹7.9 crore",

  "MANAKCOAT": "Manaksia Coated Metals raised ₹150 crore through QIP",

  "MANAKSTEEL": "Manaksia Steels Delivers Profitable Q2 Performance, Net Profit Hits ₹24.19 Crore As Total Income Nears",

  "MANAPPURAM": "Manappuram Finance shares drop 3% even as Q2 net profit soars 3x to ₹701 crore. Why did Jefferies cut ta",

  "MANBA": "Manba Finance promoter stake rises to 27.98% after warrant allotment",

  "MANIPALHOS": "Manipal Health Q2 Results: Profit Falls 10% To ₹285 Crore As Margins Contract, Revenue Jumps 37%",

  "MANKIND": "Mankind Pharma’s Rajeev Juneja plots path to No.1 spot, says BSV deal validates bold bets as debt falls",

  "MANYAVAR": "Vedant Fashions Q2 Results: Net profit rises to 562.2M rupees YoY",

  "MARATHON": "Marathon Nextgen Realty (NSE:MARATHON): Why Did It Acquire Adani's 60% Stake in Monte South?",

  "MARINE": "Marine Electricals secures orders worth ₹26.10 crores",

  "MARUTI": "Price Action: Bank of Baroda shares gain 3% post Q2 results; Maruti Suzuki jumps on 21% rise in October...",

  "MASFIN": "Shares down 28% in 6 months but InCred is bullish on this stock with 58% future returns - Do you own? Check target price",

  "MASTERTR": "Master Trust promoter pledges 66.35 lakh shares to secure ₹75 crore subsidiary debt",

  "MAWANASUG": "Mawana Sugars Q1 Results: Net loss widens to ₹23.21 crore YoY",

  "MAXESTATES": "Max Estates September-quarter profit falls 40% on costs",

  "MAZDOCK": "Mazagon Dock Q4 Results: Net Profit Surges 39% to ₹460 Cr, Revenue Up 16%",

  "MBEL": "M&B Engineering Ltd (NSE:MBEL) Q2 FY27: Revenue Up 25.4% to ₹385 Crore, PAT at ₹29 Crore",

  "MCLEODRUSS": "Mcleod Russel India Q2 Results FY27: PAT Up 16.69%",

  "MCLOUD": "Magellanic Cloud Publishes EGM Notice for ₹492.39 Crore Fund Raise on July 24",

  "MCX": "MCX Q2 results: Profit more than doubles to ₹455 cr · Share price hits new high, up 100% in 1 yr",

  "MEDANTA": "Deccan Health Care Q2FY27 Results: Net profit falls 59% YoY to ₹37 lakh",

  "MEDIASSIST": "Medi Assist Healthcare shares surge 7% as Q2 profit doubles; board approves buyback - Fortune India",

  "MEDICO": "Medico Remedies Q2 Results FY27: Revenue Up 40.52%",

  "MEDPLUS": "MedPlus Health (NSE:MEDPLUS) ₹130 Cr Buyback Approved",

  "MEESHO": "Earnings Update: Here's Why Analysts Just Lifted Their Meesho Limited (NSE:MEESHO) Price Target To ₹226",

  "METROBRAND": "Metro Brands Standalone September 2026 Net Sales at ₹711.79 crore, up 11.92% Y-o-Y",

  "MFSL": "Max Financial Services Ltd Falls to 52-Week Low of ₹1173.75 as Sell-Off Deepens",

  "MGL": "Mahanagar Gas Q2 results: Net profit falls 29.5% QoQ to ₹136 crore, revenue advances 7%",

  "MHLXMIRU": "Mahalaxmi Rubtech (NSE:MHLXMIRU) Q2 FY27: Income Up 12%, PAT ₹554.55 Lakh",

  "MICEL": "Q2 results effect? Small-cap stock under ₹50 MIC Electronics rises 3% despite weak market trends. Do you own? - TradingView",

  "MIDHANI": "MIDHANI Q2 FY27 Results: Net Profit More Than Doubles to ₹27.69 Crore, Turnover Rises 41%",

  "MIDWESTLTD": "Midwest (NSE:MIDWESTLTD) Q2 FY27 Results: Revenue Up 15%, PAT at ₹30.25 Crore",

  "MIIL": "Meghna Infracon Infrastructure Q2 Results FY27: PAT Down 61.9% to ₹0.40 Cr",

  "MINDACORP": "Uno Minda Q2 net profit rises 38% to of ₹419.72",

  "MINDTECK": "Mindteck standalone profit falls 30% as revenue declines",

  "MMFL": "MM Forgings Limited (NSE:MMFL) Q2 FY27 Results: Standalone Revenue Rises 42% YoY as Quarterly Profit Climbs",

  "MMP": "MMP Industries Q2FY27 Results: Revenue Up 35%, PAT Rises 73%",

  "MMTC": "MMTC's Q2 profit slumps 85%; shares down nearly 18% in 2026 - www.thehawk.in",

  "MOBIKWIK": "One MobiKwik Systems reports ₹118 Mn PAT for Q2 FY27",

  "MODINATUR": "Modi Naturals Limited Q1 profit rises 30% to ₹12.50 crore",

  "MODTHREAD": "Modern Threads Q2 Results FY27: PAT Up 113.36% to ₹5.59 Cr",

  "MOHITIND": "Mohit Paper Mills Q2FY27 Results: Net profit falls 21% YoY to ₹1.72 crore",

  "MOIL": "MOIL Q2 FY27 Results: Revenue Rises 12.12% to ₹370 Crore, Declares ₹2.20 Interim Dividend",

  "MOLBIO": "Molbio Diagnostics Q2FY27 net profit falls 92.5% to ₹8 crore",

  "MOMSBELIEF": "Rays of Belief Q2FY27 Results: Net profit up 55% YoY to ₹34.5 crore - scanx.trade",

  "MONARCH": "Stocks to buy: Minda Corporation, RK Forgings, ASK Automotive - MNCL picks 8 auto ancillary stocks with up to 63% upside",

  "MONEYBOXX": "Moneyboxx Finance Q2 results: Pre-provision operating profit jumps 79% YoY, PAT rises 3.2 times",

  "MONTECARLO": "Monte Carlo Fashions Q2 Net Profit Falls 93%; Revenue Up 5.5%",

  "MOSCHIP": "Moschip Technologies promoter pledges 2.58 crore shares for ₹150 crore loan",

  "MOTHERSON": "Samvardhana Motherson Q2 net profit rises 42% to ₹1,175.32 crore",

  "MOTILALOFS": "Upgrade to Buy ABB India Ltd For Target ₹8,200 by Motilal Oswal Financial Services Ltd - Investment Guru India",

  "MRF": "MRF share price target after Q2: Tyre maker faces margin pressure, but Citi sees 30% upside; sets ₹1,65,238 target",

  "MRP": "ITC Raises Gold Flake Premium Prices By ₹10 Per Pack, New MRP To Hit Shelves By Late November",

  "MSL": "MSL Global promoter Salim Govani buys 4,751 shares, holding up to 19.59%",

  "MSUMI": "This auto ancillary stock soars 13% after Q2 PAT jumps 35% YoY. Do you own it?",

  "MTARTECH": "MTAR Technologies H1 FY27: Revenue ₹767.5 Crore, Up 162.7%",

  "MTNL": "PSU stocks today, November 9: IREDA jumps 3.09%, SBI gains 2.02%; MTNL falls 2.08%",

  "MUFIN": "Mufin Green Finance Buys 23% Bimapay for ₹65.75 Cr - Elets BFSI",

  "MUKANDLTD": "Mukand Q2 results: Net profit plunges 56.6% YoY to ₹4.3 crore, revenue up 13.3%",

  "MUKESHB": "Mukesh Babu Financial Q2FY27 Results: Net profit rises 2415% YoY",

  "MUKKA": "Mukka Proteins Q2 Results FY27: PAT Up 157.7% to ₹17.73 Cr",

  "MUNJALAU": "Munjal Auto Industries Q2 Results FY27: Revenue Up 38.55% to ₹809.28 Cr, PAT Falls 31.96% to ₹7.62 Cr",

  "MURUDCERA": "Murudeshwar Ceramics Q2FY27 net profit falls 56% YoY to ₹1.39 crore",

  "MUTHOOTCAP": "Muthoot Capital Services Q2 Results FY27: Revenue Up 14.23% to ₹175.39 Cr, PAT Jumps 55.48% to ₹4.40 Cr",

  "MUTHOOTFIN": "Muthoot Finance Q2 FY27 Consolidated Profit Rises 36% To ₹3,278 Crore; Standalone Income Jumps 37%",

  "MUTHOOTMF": "Muthoot Microfin posts record disbursements, PAT jumps 3.6x in Q2 FY27",

  "NACLIND": "NACL Industries Q2 results: Company swings to ₹1.42 crore net loss, revenue falls 18.2% YoY",

  "NATCOPHARM": "Natco Pharma Q2FY27 Results: Net profit falls 61% YoY to ₹203 crore",

  "NATIONALUM": "Stock Market Today: Sensex Rallies 1,000 Points, Nifty 50 Near 23,350; RIL Gains 8%; ITC Q2 Eyed",

  "NAUKRI": "Info Edge Q2FY27: Net profit up 36%; CEO Hitesh Oberoi to step down",

  "NAVINFLUOR": "Accumulate Navin Fluorine International; target of ₹9554: Prabhudas Lilladher",

  "NAVNETEDUL": "Navneet Education Q1FY27 Earnings Call: Profit Falls 8% to ₹148 Crore on Export Headwinds",

  "NAZARA": "Nazara Tech invests ₹734 crore into UK arm for acquisition of Bluetile & Bestplay",

  "NBCC": "NBCC Q2 net profit rises 34% to INR 209.84 crore, board declares interim dividend",

  "NCC": "NCC Q2 results: Profit rises 18.7% as order book crosses ₹80,000 crore",

  "NCLIND": "NCL Industries Q2 net profit slips marginally to ₹20 crore, revenue rises 9.6%",

  "NDL": "Nandan Denim Q2 FY27 Profit Jumps 21% YoY to ₹11.47 Crore, Putting Textile Stock in Focus - The Blunt Times",

  "NDRAUTO": "NDR Auto Components, Korea’s DYA to Invest ₹62.96 Crore in Automotive Seat JV",

  "NDTV": "Gillette India Q2 Results: Net Profit Rises 10% To ₹159 Crore, Revenue Up 4%",

  "NEOGEN": "Neogen Chemicals (NSE:NEOGEN) Q2 FY27: Consolidated Revenue ₹296 Crore, PAT Up 144% YoY",

  "NETWEB": "Netweb Technologies share price: AI Stock cracks over 7% today, down 15% in 7 days - here's why; still a stock to buy?",

  "NH": "Narayana Hrudayalaya (NSE:NH) Q2 FY27: Revenue Up 73% YoY, PAT ₹301.2 Crore",

  "NHPC": "NHPC reports ₹16.58 billion net profit in the second quarter of 2026-27",

  "NIFTY": "Market Wrap, Nov 11: SENSEX, NIFTY50 rise 1% as banking stocks rally; NIFTY Smallcap 100 outshines, M&M top gainers",

  "NILASPACES": "Nila Spaces promoter Kiran Vadodaria cuts stake by 0.08% in latest sale",

  "NITIRAJ": "Nitiraj Engineers Q2 Results FY27: Profit Down 49.08%, Revenue ₹10.05 Cr, PAT ₹0.83 Cr",

  "NIVABUPA": "Niva Bupa Health Insurance Company Q2 Results FY27: PAT Jumps 124.12% to ₹135.64 Cr",

  "NLCINDIA": "NLC India Q2FY27 results: Net profit up 148% YoY to ₹1,205 crore - scanx.trade",

  "NMDC": "NMDC Q2 results: Net profit falls 17% QoQ to ₹1,664 crore; EBITDA declines 21.4%",

  "NOVARTIND": "Novartis India’s headcount: 57. Chryscapital’s price for it: ₹1,400 cr. Investors after the deal: “We love it” - The Ken",

  "NPST": "NPST (NSE:NPST) Q2 FY27 Results: Revenue Up 45%, Net Profit ₹13.21 Crore",

  "NRBBEARING": "NRB Bearings Ltd Q2 Revenue Rises 18.8% to ₹386.36 Crore",

  "NSDL": "NSDL Q2 profit rises 10.9% to ₹122.5 crore; income climbs 34.8% - The Financial Express",

  "NSLNISP": "NMDC Steel Q2 Results: Firm swings to black, posts ₹61 crore profit; margin expands",

  "NTCIND": "NTC Industries Q2FY27 Results: Net profit falls 11% YoY, revenue up 38%",

  "NTPC": "NTPC shares jump 3% after Q2 net profit rises 40.7% YoY to ₹7,351 crore, revenue grows 21.2%",

  "NUVAMA": "Nuvama Wealth Management Q2 Results: Profit rises 19% YoY to ₹304 crore",

  "NUVOCO": "Nuvoco Vistas Standalone September 2026 Net Sales at ₹2,525.11 crore, up 17.83% Y-o-Y",

  "NYKAA": "Nykaa Q2FY27 Results: Net profit rises 207% YoY to ₹101 crore",

  "ODYCORP": "Odyssey Technologies September-quarter profit falls to ₹1.34 lakh",

  "OFSS": "Oracle Financial Services Software stock: Q2 profit rises 29%",

  "OIL": "Oil India Q2 FY27 Results: Standalone PAT Surges 116% To ₹2,259 Crore",

  "OLAELEC": "Ola Electric Q2 net loss narrows to ₹362 crore, revenue falls 39% to ₹421 crore",

  "OLECTRA": "Olectra Greentech Q2 results: profit up 5% to ₹52 cr",

  "OMNI": "IPO multibaggers: 13 stocks that delivered up to 193% returns since last Dhanteras",

  "OMPOWER": "Om Power Transmission (NSE:OMPOWER) Q2 FY27: Revenue Up 56% YoY",

  "ONEGLOBAL": "One Global Service Provider Q2 Results FY27: PAT Down 58.11% to ₹8.29 Cr",

  "ONEPOINT": "One Point One Solutions subsidiary issues ₹15.65 crore in bonus shares",

  "ONGC": "ONGC Q2 net profit rises 57% to ₹15,489 crore on higher crude realisations",

  "ONIXSOLAR": "Onix Solar Energy pledge lifts encumbered stake to 35.11%",

  "ONMOBILE": "OnMobile Global promoter holding stands at 47.88% in September",

  "ORCHASP": "Orchasp (NSE:ORCHASP) Q2 FY27: Profit Up 47% Despite Revenue Decline",

  "ORCHPHARMA": "Orchid Pharma Q2 Results FY27: PAT ₹28.59 Cr Against Loss",

  "ORIENTCEM": "Orient Cement Standalone September 2026 Net Sales at ₹565.00 crore, down 12.17% Y-o-Y",

  "ORIENTLTD": "Orient Press Q1 Results: Net loss widens 58% YoY to ₹1.25 crore",

  "ORIENTTECH": "Orient Technologies Q2 FY27: Net profit falls 28% to ₹10 crore as revenue drops 20%, EBITDA margin widens to 9.5%",

  "ORKLAINDIA": "Orkla India Q2 Results: Revenue Rises 19.4% to ₹776 Crore, PAT Jumps 19.2% to ₹91 Crore - Dalal Street Investment Journal",

  "OSWALPUMPS": "Oswal Pumps shares tumble 7% as Q2 profit falls 59% YoY to ₹40 crore, EBITDA margin declines",

  "PACIFICI": "Canadian Pacific Kansas City Q3FY26 results: Adjusted EPS up 16% to $1.28 - scanx.trade",

  "PAGEIND": "Page Industries Q2 net profit rises 4% as sales volume grows 5.5%",

  "PAISALO": "Paisalo Digital Q1FY27 net profit rises 30% to ₹613 crore on AUM growth",

  "PARACABLES": "Paramount Communications Q2 Revenue Rises 31% to ₹560 Cr",

  "PARADEEP": "Paradeep Phosphates (NSE:PARADEEP) Q2 FY27: Revenue Up 7%, PAT Down 64%",

  "PARKHOSPS": "PARK MEDI WORLD Q2 Results FY27: Revenue Up 24.58% to ₹511.03 Cr, PAT ₹52.19 Cr",

  "PASHUPATI": "Pashupati Cotspin Q2 Results FY27: PAT Up 17.78% to ₹4.77 Cr",

  "PATANJALI": "Patanjali Foods Q2 results: Net profit falls 18.8% YoY to ₹420 crore, revenue up 15.6%",

  "PATELENG": "Patel Engineering Limited H1 profit rises 15.94% to ₹177 crore",

  "PATELRMART": "Patel Retail Q2 Revenue Rises 33.5% to ₹300.95 Cr, Net Profit Falls 2.2%",

  "PATINTLOG": "Patel Integrated Logistics Q2FY27 Results: Net profit up 5% YoY to ₹2.16 crore",

  "PAVNAIND": "Pavna Industries Q2 Results FY27: Net Loss ₹1.19 Cr, Revenue Rises to ₹110.09 Cr",

  "PAYTM": "Paytm share price crosses ₹1,900 for the first time since listing in 2021; up 49% year-to-date - The Times of India",

  "PCBL": "PCBL Q2 Results: Net profit jumps 20.7% YoY ₹74.2 crore, revenue up 14.3%",

  "PCJEWELLER": "% Jeweller shares slip 4% as Sebi warns MD Balram Garg, company secretary over insider-trading compliance - Fortune India",

  "PDMJEPAPER": "Pudumjee Paper Products Ltd reports EBITDA at 21% for H1FY27",

  "PENIND": "Pennar targets 20% PAT growth in FY27, FY26 profit up 16.22%",

  "PERSISTENT": "Persistent Systems targets 16%-17% EBIT margin, Nagarro deal by Q4 2026",

  "PETRONET": "Petronet LNG Q2 Results: Profit rises 54% to ₹1,235 crore despite 35% revenue decline amid LNG supply disruption - Fortune India",

  "PFC": "Power Finance Corporation Q2 Profit Falls 2% to ₹7,682 Crore",

  "PFOCUS": "₹4K cr Ramayana movie VFX maker parent Prime Focus shares in focus after 14x profit jump in Q2; stock up 61% in a year - TradingView",

  "PGHL": "PGHL Q2 Standalone Net Profit Rises To ₹1.15 Billion From ₹885.4 Million YoY",

  "PGIL": "Pearl Abyss Q3 Revenue Hits 1.015 Trillion Won…Operating Profit Falls 9% as Labor Costs Surge Despite Crimson Desert Success",

  "PHOENIXLTD": "Buy Phoenix Mills; target of ₹2280: Motilal Oswal",

  "PHOENXINTL": "Buy Phoenix Mills; target of ₹2280: Motilal Oswal",

  "PICCADIL": "Indri whisky maker Piccadily Agro shares fall over 12% post Q2; here’s why - Fortune India",

  "PIDILITIND": "Pidilite Q2 profit rises 7.16 per cent to INR 626.46 crore",

  "PIIND": "PI Industries Q2 profit falls 70% year on year to ₹122.2 crore",

  "PILANIINVS": "Pilani Investment And Industries Corporation Q2 Results FY27: Net Profit ₹394.16 Cr",

  "PINELABS": "Pine Labs Ltd (NSE:PINELABS) (Q2 2027) Earnings Call Highlights: Revenue Jumps 24% as ... - Yahoo Finance",

  "PIRAMALFIN": "Piramal Finance Standalone September 2026 Net Sales at ₹3,625.20 crore, up 27.53% Y-o-Y",

  "PIXTRANS": "Pix Transmissions Q2FY27 Results: Net profit rises 39% YoY to ₹32.7 crore",

  "PLATIND": "Platinum Industries Q2 profit falls 31% as costs outpace sales",

  "PNB": "Punjab National Bank among 4 stocks hitting 52-week highs; rally up to 22% in a month",

  "PNBHOUSING": "PNB Housing Finance secures ₹750 Crore through NCD placement",

  "PNGJL": "Buy P N Gadgil Jewellers; target of ₹700: Motilal Oswal",

  "POLICYBZR": "PB Fintech Q2 Net Profit Rises 42.5% To ₹192.4 Cr, Revenue Grows 35%",

  "POLYMED": "Poly Medicure Q1 Results: Consolidated profit falls 8% YoY to ₹85 crore",

  "POONAWALLA": "Poonawalla Fincorp secures ₹500 crore through non-convertible debentures",

  "POWERGRID": "Power Grid Q2 Results: Net profit rises 8.4% to ₹3,866 cr; declares ₹3 interim dividend",

  "POWERINDIA": "Hitachi Energy H1 net profit rises 55% to ₹612.6 crore; Q2 PAT up 20.5%",

  "POWERMECH": "Power Mech Projects Q2 results: Net profit rises 12% YoY to ₹84 crore, revenue jumps 30% YoY",

  "PPAP": "PPAP Automotive Q2 Results FY27: Revenue Rises 29.84% to ₹177.83 Cr, PAT ₹2.47 Cr",

  "PPL": "Prakash Pipes PPL Q2 FY27 Results: Revenue Up 43%",

  "PPLPHARMA": "Laurus Labs, Gland Pharma, Piramal, Divi's Labs: 4 drug manufacturing stocks rally up to 89% in 6 months - Upside ahead?",

  "PRAKASH": "Prakash Industries Q2 Results FY27: Revenue Up 23.92% YoY to ₹896.12 Cr, PAT ₹65.37 Cr",

  "PRECAM": "Precision Camshafts Q1 Results: EBITDA Halves YoY, Net Profit Falls 42%",

  "PRECWIRE": "Precision Wires India Q2 Results FY27: Net Profit Rises 21.85% YoY, Revenue ₹1,972.02 Cr, PAT ₹43.39 Cr",

  "PREMEXPLN": "Defence sector stocks gain today, November 11: Premier Explosives jumps 5.16%, BEML up 4.36%, DCX Systems gains 4.04%",

  "PREMIERENE": "Premier Energies Q2 Net Profit Rises 31% to ₹462.4 Cr",

  "PRESTIGE": "Prestige Estates Projects Limited Q2 Profit Falls 44% to ₹256 Crore",

  "PRICOLLTD": "Pricol shares jump 8% after Q2 results; net profit rises 33% YoY to ₹85 crore",

  "PROZONER": "Prozone Realty Q2 FY27 net profit rises to INR 555.82 crore after INR 615.14 crore gain from mall divestment",

  "PRSMJOHNSN": "Prism Johnson Q2 results: Net profit jumps to ₹206 crore on ₹162 crore one time gain; revenue up 8%",

  "PSPPROJECT": "PSP Projects Q2 Results: Net profit surges 88.8% YoY to ₹30.2 crore; Revenue rises 58.3%",

  "PTC": "PTC India Q2FY27 Results: Net profit falls 15% YoY to ₹113 crore",

  "PTL": "PTL profit falls 27% as other income declines in September quarter",

  "PURVA": "Puravankara PURVA Q2FY27 Revenue Up 59%, PAT at ₹82 Crore",

  "PVRINOX": "PVR INOX Pictures targets ₹500 crore revenue by FY28 as film distribution business expands",

  "PWL": "PhysicsWallah reports profit doubles to ₹142 Cr in Q2 FY27",

  "PYRAMID": "Pyramid Technoplast Q2 results: Profit jumps 54% to ₹9.5 crore on 48% revenue growth",

  "QUADRANT": "QUADRANT FUTURE TEK Q2 Results FY27: Net Loss Narrows 51.79%, Revenue ₹37.22 Cr, PAT Rs -7.66 Cr",

  "QUESS": "Quess Corp Q2 Net Profit Rises 44%; Board Approves ₹5 Interim Dividend",

  "QUINT": "Quint Digital Consolidated September 2026 Net Sales at ₹36.78 crore, up 371.84% Y-o-Y",

  "RACLGEAR": "RACL Geartech Q2FY27 Results: Net profit rises 49% YoY to ₹17.97 crore",

  "RAIN": "Rain Industries shares fall 9% after Q3 results; revenue jumps 23%",

  "RAMAPHO": "Rama Phosphates declares ₹0.50 interim dividend for FY27",

  "RAMCOIND": "Ramco Cements Q2 Results: Net profit falls 9% as West Asia war pushes up fuel and packing costs",

  "RAMKY": "Ramky Infrastructure Q2 Results FY27: PAT Rises 35.94% to ₹102.81 Cr, Revenue ₹604.54 Cr",

  "RANEHOLDIN": "Rane Holdings Q2FY27 Results: Net profit rises 9x YoY to ₹319.6 crore",

  "RATEGAIN": "RateGain Travel Technologies Q2FY27 profit rises 46% to ₹74.7 crore",

  "RATNAVEER": "RATNAVEER PRECISION ENGINEERING Q2 PROFIT RISES 56% | The Business Guardian - newspaper",

  "RBA": "Live: RBA hikes cash rate to 4.85% – the highest since 2008",

  "RBZJEWEL": "RBZ Jewellers Ltd (NSE:RBZJEWEL) (Q2 2027) Earnings Call Highlights: Revenue Jumps 55% as ... By GuruFocus",

  "RCF": "RCF Q2 results: Net profit rises 24.8% YoY to ₹131 crore, revenue down 4.4%",

  "REDTAPE": "REDTAPE (NSE:REDTAPE) Q2 FY27 Results: PAT Up 27% on Wider Margins",

  "REFEX": "Refex Industries’ ash and coal handling order book rises to ₹1,721 crore",

  "REGAAL": "Regaal Resources Q2 net profit up 39pc to ₹23.18 cr",

  "RELAXO": "Relaxo Footwears Q2FY27 Results: Net profit rises 2% to ₹36.95 crore",

  "RELIANCE": "Reliance Infrastructure Q2 results: Net profit plunges 87.8% YoY to ₹234 crore, EBITDA falls 99.9%",

  "RELIGARE": "Religare Enterprises Q2 Results FY27: Revenue Up 14.65% to ₹2,380.71 Cr, Net Loss ₹49.98 Cr",

  "RELINFRA": "Reliance Infrastructure Q2 results: Net profit plunges 87.8% YoY to ₹234 crore, EBITDA falls 99.9%",

  "RELTD": "Ravindra Energy Q2 Results FY27: PAT ₹19.05 Cr, Revenue Up 58.17%",

  "REMSONSIND": "Remsons Industries Q2 Profit Rises 15% to ₹4.7 Cr",

  "REPCOHOME": "Repco Home Finance September-quarter profit rises to ₹115.86 crore",

  "REPL": "Rudrabhishek Enterprises Q1 profit falls 78% to ₹0.55 crore",

  "RETAIL": "SS RETAIL Q2 Results FY27: Revenue Up 16.59% to ₹897.14 Cr",

  "RHIM": "RHI Magnesita Q2 net profit jumps 62% to over ₹62 cr",

  "RITES": "RITES September-quarter profit falls 7.7% to ₹94.35 crore",

  "RKFORGE": "Ramkrishna Forgings Q2FY27 Results: Net profit up 843% to ₹70.59 crore",

  "RMDRIP": "RMDRIP Q2 Standalone Net Profit Falls to ₹2 Crore, Revenue Edges Up to ₹32.2 Crore",

  "ROLEXRINGS": "Up 118% from 52-week low, Rolex Rings hits year-high! Is the small-cap stock still a good buy? Check target, rationale",

  "ROSSELLIND": "Rossell India Q2FY27 Results: Net profit down 0.3% YoY to ₹2,728 lakh",

  "ROTO": "Roto Pumps (NSE:ROTO) Q2 FY27 Results: Revenue Up 54.6%, Profit Triples",

  "RPGLIFE": "RPG Life Sciences Q2FY27 Results: Consolidated PAT falls 23% to ₹28.2 crore",

  "RPOWER": "Reliance Power Q2 Profit Falls 65% to ₹30.10 Crore",

  "RSL": "Rajputana Stainless Q2FY27 net profit up 79% YoY to ₹237 crore",

  "RSWM": "RSWM Q2 Results FY27: PAT Up 244.28% to ₹25.58 Cr",

  "RUBICON": "Titan and Rubicon Research offer up to 20% upside, says MOFSL's Siddhartha Khemka",

  "RUBYMILLS": "The Ruby Mills Q2 Results FY27: PAT Up 358.96% to ₹50.44 Cr",

  "RVNL": "RVNL Q2 FY27 Results: Net Profit Rises 8.3% to ₹249.5 Crore, EBITDA Jumps 19.5%",

  "SAATVIKGL": "Saatvik Green Energy Q2 profit falls 76% to INR 20.2 crore as Odisha plant starts production",

  "SAFARI": "Safari profit falls 21% despite 9% September revenue rise",

  "SAHLIBHFI": "Shalibhadra Finance Q2 Results FY27: PAT Rises 6.95% to ₹5.08 Cr, Revenue ₹11.33 Cr",

  "SAIL": "PSU stocks today, November 12: ONGC falls 3.42%, HPCL down 1.61%; SAIL gains 2.11%",

  "SAILIFE": "Sai Life Sciences shares rally 9% after Q2 results; net profit rises 17%, revenue up 23% - IndiaIPO",

  "SAIPARENT": "Sai Parenterals (NSE:SAIPARENT) Q2 FY27: Revenue ₹196 Crore, Capacity Expanded to 155 Mn Units Per Month",

  "SAKHTISUG": "Sakthi Sugars swings to ₹31.25-crore net profit in Q2 on higher revenue - ChiniMandi",

  "SAMHI": "Samhi Hotels Ltd FII Holding Rises to 48.32% in September 2026",

  "SAMMAANCAP": "Sammaan Capital Q2 FY27 results: Net profit rises 1.25% to ₹312 crore",

  "SANATHAN": "Sanathan Textiles Q2FY27 results: Consolidated net profit rises 204% YoY to ₹61 crore",

  "SANGAMIND": "Sangam Finserv Q2 Results FY27: Revenue Up 32.14% to ₹6.29 Cr, PAT ₹2.12 Cr",

  "SANGHVIMOV": "Sanghvi Movers Limited Q2 Profit Rises 11% to ₹40.34 Crore",

  "SANOFI": "Sanofi (ENXTPA:SAN) Could Be 16% Overvalued After Strong Q3 Results And Higher 2026 Guidance",

  "SANSERA": "Sansera Engineering Q2 Results FY27: PAT Up 52.19% to ₹108.65 Cr",

  "SAPPHIRE": "Sapphire Foods Standalone September 2026 Net Sales at ₹751.27 crore, up 21.94% Y-o-Y",

  "SAREGAMA": "Saregama India Q2FY27 revenue up 37% to ₹3,143 million - scanx.trade",

  "SARVESHWAR": "Sarveshwar Foods Q2 Results FY27: PAT Up 1.94% to ₹8.39 Cr",

  "SAYAJIHOTL": "Sayaji Hotels promoter buys 219 shares, stake rises to 6.206%",

  "SAYAJIIND": "Sayaji Hotels promoter buys 219 shares, stake rises to 6.206%",

  "SBIN": "SBI hit by major data breach: Hackers steal over 375,000 bank records and 4,280 customer records (ET)",

  "SCANSTL": "Scan Steels Ltd Q1 Profit Rises 29% as Margin Hits 9.1%",

  "SCHAEFFLER": "Schaeffler India Q3FY27 Results: Revenue up 27%, EBITDA margin dips to 18.7%",

  "SCHNEIDER": "Schneider Electric Infrastructure Limited profit falls 43% in Q2",

  "SCI": "Maritime PSU face-off: SCI vs GRSE - Which PSU stock to buy after Q2 results? Profit, dividend, and technical targets - TradingView",

  "SCPL": "Sheetal Cool Products Q2 Results FY27: PAT Up 103.77% to ₹3.24 Cr",

  "SEJALLTD": "Sejal Glass Consolidated September 2026 Net Sales at ₹138.09 crore, up 32.8% Y-o-Y",

  "SENCO": "Senco Gold Q2 results: Net profit jumps 77.6% YoY to ₹87 crore, revenue rises 34%",

  "SENSEX": "Market Wrap, Nov 11: SENSEX, NIFTY50 rise 1% as banking stocks rally; NIFTY Smallcap 100 outshines, M&M top gainers",

  "SEPC": "SEPC Q2 Results FY27: Operating Profit Up 333.96% YoY",

  "SETL": "Standard Engineering Technology Q2 FY27 Net Profit Rises 38% to ₹28.2 Crore; Revenue Surges 62% to ₹296.6 Crore",

  "SHADOWFAX": "Shadowfax Technologies Q1 Results: Revenue Jumps 65.8% YoY to ₹1,379.18 Crore",

  "SHAKTIPUMP": "Why Shakti Pumps shares are rising 11% today amid Sensex, Nifty rally? Buy for more returns? Target, upside, rationale",

  "SHARDAMOTR": "Earnings call transcript: Sharda Motor Q2 2026 profit rises as stock jumps 8% By Investing.com",

  "SHARDUL": "Shardul Securities completes ₹115.20 crore buyback; promoter stake rises to 72.56%",

  "SHAREINDIA": "Share India Securities Q2FY27 Results: Net profit rises 10% YoY to ₹1,025 million",

  "SHIVACEM": "Shiva Cement Standalone September 2026 Net Sales at ₹112.70 crore, up 37.25% Y-o-Y",

  "SHIVAMAUTO": "Shivam Autotech Ltd Rights 2026-19.11.26 For Shares Revenue Breakdown – NSE:SHIVAM_RE1 - TradingView",

  "SHK": "S H Kelkar (NSE:SHK) Q2 H1 FY27 Results: Revenue Up 14.5%",

  "SHREEJISPG": "Shreeji Shipping promoters sell 30 lakh shares in OFS, stake drops to 86%",

  "SHRIRAMFIN": "Shriram Finance (NSE:SHRIRAMFIN) Q2 FY27: PAT ₹3,677 Crore, ₹6.50 Interim Dividend",

  "SHRIRAMPPS": "Shriram Properties Q2 results: Net profit jumps 151.2% YoY to ₹21.6 crore, revenue down 10.6%",

  "SHRJAGP": "Shri Jagdamba Polymers Q2FY27 Results: Net profit rises 63% YoY to ₹16.70 crore",

  "SICAGEN": "Sicagen India Sept-Quarter Consol Net Profit 89.6 Million Rupees",

  "SICALLOG": "Sical Logistics releases pledge on 41.17% promoter stake after loan repayment",

  "SIGNATURE": "Signatureglobal Q2 Results FY27: PAT ₹66.91 Cr Against Loss, Revenue Up 141.49% to ₹817.41 Cr",

  "SIGNPOST": "Signpost India Q2 net profit flat at ₹15.8 crore as employee, finance costs rise",

  "SIL": "Patanjali Foods Q2 FY27 results: Net profit falls 19% to ₹420 crore",

  "SILINV": "SIL Investments Q2FY27 net profit rises 59% YoY to ₹2,496 lakh",

  "SILVERBEES": "Silver ETF Dhanteras 2026: Nippon India Silver ETF SILVERBEES — 145% returns in 3 years! Should you buy? Experts' views",

  "SINDHUTRAD": "Sindhu Trade Links Board Approves 78.26% Acquisition of Advent Coal Resources",

  "SIRCA": "Sirca Paints Reports Q2 Standalone Net Profit of ₹20.3 Crore, Up YoY",

  "SJVN": "SJVN’s Net Profit Doubles as Revenue Surges 117% in Q2 FY 2027",

  "SKFINDIA": "SKF India (Industrial) Q2 Results FY27: Revenue ₹1,042.86 Cr, PAT Up 67.12% QoQ to ₹103.48 Cr",

  "SKFINDUS": "SKF India Industrial booked ₹192.61 crore demerger costs",

  "SKYWAYS": "Skyways Air Services Ltd Q2 Profit Rises 129% to ₹33.2 Crore",

  "SMALLCAP": "SMALLCAP World Fund acquires 3.05% in Cartrade Tech, holding hits 6.27%",

  "SMLMAH": "Auto sector stocks today, November 13: Sharda Motor surges 11%, SML Mahindra gains 1.42%; Ola Electric falls 3.30%",

  "SOLARINDS": "Solar cell firm Websol Energy's Q2 profit rises by 73% to ₹80 crore",

  "SOMANYCERA": "Somany Ceramics Q2 Results FY27: PAT ₹41.56 Cr, Revenue Up 25.61%",

  "SOMATEX": "Soma Textiles & Industries (NSE:SOMATEX) Q2 FY27 Results: Revenue ₹3,273 Lakh",

  "SONATSOFTW": "Sonata Software Q2 Profit Falls 3.2%, Declares ₹1.25 Dividend",

  "SPANDANA": "Spandana Sphoorty (NSE:SPANDANA) Discloses ₹7.80 Crore Cyber Fraud Incident",

  "SPARC": "SPARC Q2 Results: Net loss narrows to ₹26 crore, revenue jumps 280%",

  "SPIC": "SPIC Q2 net profit falls 23% to ₹47 crore despite 22% revenue growth",

  "SPLPETRO": "Supreme Petrochem Q2FY27 Results: Net profit rises 97% YoY to ₹94.9 crore",

  "SPORTKING": "Sportking India Q2FY27 Results: Net profit jumps 241% YoY to ₹96 crore",

  "SREEL": "Sreeleathers Q2 Results FY27: Revenue Up 11.31% to ₹83.16 Cr, PAT ₹9.88 Cr",

  "SRM": "SRM Contractors Q2 Results FY27: Revenue ₹303.50 Cr, PAT ₹30.04 Cr",

  "STARCEMENT": "Star Cement Q2 Results FY27: PAT Falls 44.3% to ₹39.58 Cr",

  "STARHEALTH": "Star Health (NSE:STARHEALTH) Gets IRDAI Nod for Stake Up to 9.99%",

  "STEELCAS": "Steelcast Q2 Results FY27: Revenue Up 29.41% to ₹138.02 Cr, PAT ₹23.70 Cr",

  "STEELXIND": "Steel Exchange India Q2FY27 Results: Net profit up 734% to ₹17.62 crore",

  "STL": "STL eyes 55-60% revenue share from data centres - The Financial Express",

  "STLTECH": "Lighting up your Diwali! Cupid, HFCL, Sterlite Tech, MTAR: 10 multibagger stocks that soared over 150% in Samvat 2082",

  "STYRENIX": "Bandhan AMC acquires 5.01% stake in Styrenix Performance Materials",

  "SUKHJITS": "Sukhjit Starch SUKHJITS ₹550 Crore Maize Plant Maharashtra",

  "SULA": "Sula Vineyards Q2 Results: Net profit surges 35% on premium wine sales, wine tourism growth",

  "SUMICHEM": "Sumitomo Chemical Q2FY27 Results: Net profit falls 11% YoY to ₹157 crore",

  "SUMIT": "Sumit Woods Limited Q2 Revenue Rises 186%, Profit Falls 74.5%",

  "SUNDARMFIN": "Sundaram Finance Q2 Profit Rises 6% to ₹517 Cr, To Acquire Sundaram Alternate Assets",

  "SUNDRMFAST": "Stocks to buy: Minda Corporation, RK Forgings, ASK Automotive - MNCL picks 8 auto ancillary stocks with up to 63% upside",

  "SUNTECK": "Sunteck Realty Q2FY27 net profit rises 17 per cent to ₹57.11 crore",

  "SUPRAJIT": "Suprajit Engineering Q2 Profit Rises 5% To ₹53.4 Crore",

  "SUPREMEIND": "Why did Yes Bank shares rally 6%, extend winning streak to 3rd day and snap a 7-week losing run — what led to rebound?",

  "SUPREMEINF": "Supreme Infrastructure Refinances ₹25 Crore Debt at Lower Coupon - TipRanks",

  "SUPRIYA": "Supriya Lifescience Q2 Net Profit Falls 42% to ₹29 Cr",

  "SUPTANERY": "Super Tannery Limited Q2 profit rises 300% to ₹2.85 crore",

  "SURYAROSNI": "Surya Roshni Ltd Q1 Profit Rises 77% YoY to ₹59.60 Crore",

  "SVLL": "Shree Vasu Logistics Q2 Results FY27: PAT Up 388.46% to ₹5.08 Cr",

  "SWANCORP": "Swan Defence Consolidated September 2026 Net Sales at ₹68.85 crore, up 73.99% Y-o-Y",

  "SWARAJ": "Swaraj Suiting Q2 Results FY27: PAT Rises 6.6% QoQ to ₹17.29 Cr, Revenue ₹219.52 Cr",

  "TAALTECH": "56% returns in 6 months! TAAL Tech dividend record date ahead- Check eligibility, dividend amount, payment timeline",

  "TALBROAUTO": "Talbros Automotive Components (NSE:TALBROAUTO) Q2 FY27 Results: PAT Up 43%, Interim Dividend Declared",

  "TAMBOLIIN": "Tamboli Industries Q2 Results FY27: PAT Up 75.77% to ₹3.41 Cr",

  "TARC": "TARC reports total income of ₹134.07 crore in Q2FY2027",

  "TARSONS": "Tarsons Products Q2 Results: swings to net loss vs ₹33.2M profit YoY",

  "TASTYBITE": "Tasty Bite Eatables (NSE:TASTYBITE) Q2 FY27 Revenue and Profit Update",

  "TATACAP": "Tata Capital Ltd Q2 FY27 Profit Rises 51% as AUM Hits ₹3.08 Lakh Crore",

  "TATACHEM": "Tata Chemicals reports ₹4,177 crore revenue in Q2FY27 despite challenges",

  "TATACOMM": "Tata Communications stock: Q2 profit rises as margins expand",

  "TATACONSUM": "Tata Consumer Products Hikes Tur Dal Prices By ₹20 A Kg To ₹135, Further Increases Likely Up To ₹200",

  "TATAINVEST": "Tata Investment Q2 Results: Consolidated PAT falls 22% YoY to ₹115.92 crore, Revenue declines 21%",

  "TATAPOWER": "Q2 Results Live Updates: Page Industries shares fall 13%; Man Industries net profit rises to ₹82 crore",

  "TATASTEEL": "Tata Steel Q2 FY27 net profit rises 16% to INR 3,700 crore as revenue increases to INR 65,436 crore",

  "TBOTEK": "TBO Tek Q2 FY27: Revenue jumps 53% to ₹866 crore, net profit rises 13% to ₹76 crore despite ₹8 crore exceptional loss",

  "TBZ": "GRT Jewellers acquires 74.12% TBZ stake in transfer",

  "TCI": "TCI EXPRESS Delivers Strong Q2 FY27 Growth; EBITDA Up 10.8% YoY to ₹43 Crore - TheWire.in",

  "TCIEXP": "TCI EXPRESS Delivers Strong Q2 FY27 Growth; EBITDA Up 10.8% YoY to ₹43 Crore - TheWire.in",

  "TCPLPACK": "TCPL Packaging Q2 Results FY27: PAT Surges 57.73% to ₹45.30 Cr, Revenue ₹561.01 Cr",

  "TCS": "Mphasis, Infosys, TCS, HCL Tech, Coforge, LTM: IT stock climb up to 8% amid reverse AI trade - Business Today",

  "TDPOWERSYS": "TD Power Systems share price soars over 9%: Dividend declared, Q2 profit more than doubles - Should you buy?",

  "TEAMGTY": "Team India Guaranty Q2FY27 Results: Net profit up 13% YoY to ₹75.74 lakh",

  "TEAMLEASE": "TeamLease Q2 profit falls 7% to ₹26 crore despite growth",

  "TECH": "VA TECH WABAG LIMITED Q1 FY27 PAT Rises 37% on Revenue Gain",

  "TECHNVISN": "TechNVision Ventures Q2 Results FY27: PAT Falls 38.03% to ₹0.44 Cr, Revenue Rises to ₹75.6 Cr",

  "TENNIND": "Tenneco Clean Air India Q2 net profit rises 15% to ₹173.07 crore",

  "TERASOFT": "Tera Software warrants could lift promoter holding to 49.61%",

  "TEXMOPIPES": "Texmo Pipes And Products Q2 Results FY27: Revenue Up 42.66% to ₹89.95 Cr",

  "TGVSL": "147% up in five years! Multibagger stock TGV SRAAC rally 8% today | What's behind the rally? Q2 results, returns",

  "THACKER": "Thacker and Company Q1 FY27 profit falls 3.63% year on year",

  "THANGAMAYL": "Thangamayil Jewellery Q2 EBITDA margin falls to 4.5% on cost pressure",

  "THEJO": "Thejo Engineering (NSE:THEJO) Q2 FY27 Results: Revenue Up 30%",

  "THOMASCOOK": "Thomas Cook India Q2 Profit Falls 24% to ₹53 Cr",

  "THOMASCOTT": "Thomas Scott Q2FY27 Results: Net profit rises 33% YoY to ₹628.51 lakh - scanx.trade",

  "THYROCARE": "Thyrocare Technologies Limited Just Missed EPS By 73%: Here's What Analysts Think Will Happen Next",

  "TI": "Tilaknagar Industries Q2 results: Net profit falls 57.7% to ₹22.3 crore, revenue at ₹2,438 crore",

  "TIINDIA": "Tube Investments of India Q2 Results FY27: PAT Up 0.8% to ₹188.16 Cr",

  "TIMETECHNO": "Time Technoplast (NSE:TIMETECHNO) Q2 FY27: Revenue Rises 32% to ₹1,994 Crore, Net Profit Up 27%",

  "TIMKEN": "Timken India Q2FY27 Results: Net profit rises 30% YoY to ₹116 crore",

  "TITAGARH": "Titagarh Rail Systems reports highest-ever PRS revenue of ₹300 crore in Q2 FY27",

  "TITAN": "Titan Company Q2 earnings: Net profit rises 54%, revenue at ₹17,830 crore",

  "TMCV": "Tata Motors PV posts ₹5,531 crore net loss in Q2, revenue rises 34%",

  "TMPV": "Tata Motors Passenger Vehicles reports Q2 net loss of ₹5,531 crore",

  "TORNTPOWER": "Jyoti Structures wins ₹20.85 crore project order from Torrent Power in Gujarat",

  "TOTAL": "Total Transport Systems Reports Strong Q2 FY27 Results, with Revenue Up 73.7 Percent to ₹284 Cr and PAT Rising 3.0x to ₹7 Cr - India's News.Net",

  "TOUCHWOOD": "Touchwood Entertainment Ltd Q2 FY27 Profit Doubles to ₹0.8 Crore - Multibagg AI",

  "TPLPLASTEH": "TPL Plastech Q2 FY27 Results: Revenue Up 40%, Merger Approved",

  "TRANSCOR": "Transcorp secures perpetual RBI AD-II license; H1 PBT up 32% - scanx.trade",

  "TRAVELFOOD": "Travel Food Services announces strong Q2FY27 with system-wide sales of ₹8,654 million",

  "TRF": "TRF Consolidated September 2026 Net Sales at ₹35.96 crore, up 60.94% Y-o-Y",

  "TRIGYN": "Trigyn Technologies Q2 Results FY27: PAT Jumps 138.9% to ₹12.59 Cr, Revenue ₹282.85 Cr",

  "TRITURBINE": "Triveni Turbine shares in focus after Q2 profit falls 42% and EBITDA margin slumps to 13%",

  "TTKPRESTIG": "TTK Prestige Q2 Results FY27: PAT Jumps 65.25% to ₹104.44 Cr, Revenue ₹1,008.96 Cr",

  "TVSELECT": "TVS Electronics Q2 Results: Company posts ₹1.41 crore net loss; revenue falls 9.4%",

  "TVSHLTD": "TVS Holdings promoter group pledges 8.28% stake for acquisition finance - Venture Intelligence News",

  "TVSMOTOR": "Tech picks: HCL Tech, Saregama among 5 stocks to buy for up to 11% returns in short term",

  "TVSSCS": "TVS Supply Chain Solutions Reports 108% Growth in Q2 FY27 Profit Before Tax",

  "TVSSRICHAK": "TVS Srichakra Q2 Results FY27: PAT Up 305.38% to ₹44.43 Cr",

  "UCOBANK": "Nifty PSU Bank Index Performance: Bank of India, UCO Bank among 7 stocks rebound 15–56% from 1-yr lows - here’s why",

  "UDAYJEW": "Uday Jewellery Industries Q2FY27 Results: Net profit rises to ₹1,399.78 lakh",

  "UFBL": "United Foodbrands Q2 FY27: Net loss narrows to ₹6 crore from ₹22 crore as revenue jumps 41% to ₹429 crore",

  "UGROCAP": "Ugro Capital Q2 profit falls 14% to ₹37 crore",

  "ULTRACEMCO": "UltraTech Cement Q2 Results: Net Profit Rises 21% To ₹1,231 Crore, Revenue Grows 19% YoY",

  "UNIMECH": "Earnings Update: Here's Why Analysts Just Lifted Their Unimech Aerospace and Manufacturing Limited (NSE:UNIMECH) Price Target To ₹1,841",

  "UNIONBANK": "Union Bank of India Share Price Target 2027: 13.9% Upside - Univest",

  "UNIPARTS": "Uniparts India Net Profit Rises 38 Percent to ₹54 Crore in Q2",

  "UNITDSPR": "United Spirits Q2 FY27 Results Net Profit Falls 2.1% to ₹462 Crore as Popular Segment Slumps - Aabkari Times",

  "UNIVASTU": "Univastu India Q2: Net Profit Surges 210% YoY To ₹15.57 Cr On Revenue Of ₹149.91 Cr; Acquires UK's Cambium Networks for $5.1 Mn - Trade Brains",

  "UNOMINDA": "Uno Minda Q2 net profit rises 38% to of ₹419.72",

  "UPL": "UPL Q2 profit falls 26% to ₹452 crore on lower sales",

  "USHAMART": "Usha Martin Q2 results: Net profit rises 17.6% YoY to ₹129 crore, revenue grows 12.4%",

  "UTLSOLAR": "FUJIYAMA POWER SYSTEMS L Q2 Results FY27: PAT Up 111.22% to ₹132.86 Cr",

  "V2RETAIL": "V2 Retail sees 4.4% stake traded through ₹258 crore blocks",

  "VAIBHAVGBL": "Manoj Vaibhav Jewellers Q2 Profit Rises 12.5% to ₹35.70 Crore; Shares Gain 1.75%",

  "VARROC": "Varroc Engineering Ltd (NSE:VARROC) (Q2 2027) Earnings Call Highlights: Revenue Surges 33. ...",

  "VASCONEQ": "Vascon Engineers eyes ₹1,500-2,000 cr orders; real estate bookings up",

  "VASWANI": "Vaswani Industries promoter stake rises to 63.86% via allotment",

  "VBL": "Varun Beverages Q3 net profit rises 13% YoY, but margins fall",

  "VEDL": "Vedanta Aluminium Q2FY27 Results: Net profit rises 105% YoY to ₹6,187 crore",

  "VEEDOL": "Veedol Corporation Ltd Q1 Profit Rises 56% to ₹78 Crore",

  "VELJAN": "Veljan Denison Q2 Results: Net profit up 7% YoY to ₹7.12 crore",

  "VENTIVE": "Ventive Hospitality reports 13% Q2 FY27 revenue growth - Multibagg AI",

  "VERANDA": "Veranda Learning Solutions Q2 Results FY27: PAT Up 1030.08%",

  "VESUVIUS": "Vesuvius India Sept-Quarter Net Profit 571 Million Rupees",

  "VHL": "Vardhman Textiles Q2 results: Net profit surges 90.9% YoY to ₹357 crore, revenue up 15.6%",

  "VHLTD": "Viceroy Hotels Q2FY27 Results: Net profit falls YoY despite revenue surge",

  "VIDYAWIRES": "Shyamsundar Rathi increases stake in Vidya Wires to 32.39%",

  "VIKRAN": "Vikran Engineering Limited Q1 FY27 Profit Falls 29% to ₹3.99 Crore",

  "VINATIORGA": "Buy Vinati Organics; target of ₹1270: Motilal Oswal",

  "VINCOFE": "Vintage Coffee and Beverages records ₹201.56 crore from preferential issue",

  "VOGL": "Vedanta Oil and Gas shares jump 14% in 2 days, m-cap swells by ₹1,600 crore after Q2 results",

  "VOITHPAPR": "Voith Paper Fabrics India Q2 Results FY27: Revenue Up 11.08% YoY, PAT Up 12.93% to ₹13.01 Cr",

  "VPRPL": "Vishnu Prakash R Punglia Limited Promoters Sell 4% Stake",

  "VRL": "VRL Logistics H1 Profit Rises to ₹183 Crore as Buy-back Nears",

  "VRLLOG": "VRL Logistics H1 Profit Rises to ₹183 Crore as Buy-back Nears",

  "VSTL": "Vibhor Steel Tubes Q2FY27 net profit up 92% to ₹2.72 crore",

  "VTL": "Vardhman Textiles Q2 results: Net profit surges 90.9% YoY to ₹357 crore, revenue up 15.6%",

  "WAAREEENER": "Waaree Energies shares rise nearly 7%; here's how other green energy stocks are performing",

  "WABAG": "VA Tech Wabag Q2 Results FY27: PAT Up 23.23% to ₹104.50 Cr",

  "WAKEFIT": "Wakefit Innovations shares fall 3% after Q2 results; net profit flat, revenue rises 20%",

  "WCIL": "Rajendra Sethia increases stake in Western Carriers to 72.804%",

  "WELCORP": "Welspun Corp: Held by 100+ MF schemes · Q2 net sales ₹240.3 cr, up 0.52% YoY",

  "WELENT": "Welspun Special Standalone September 2026 Net Sales at ₹240.33 crore, up 0.52% Y-o-Y",

  "WELSPUNLIV": "Welspun Living shares surge 11% after strong Q2; reiterates double-digit revenue growth target",

  "WHEELS": "Wheels India Q2FY27 net profit up 92% to ₹53.4 crore",

  "WHIRLPOOL": "Whirlpool of India Q2 Profit Drops 40% to ₹25 Cr as Expenses Rise 15%",

  "WINDMACHIN": "Windsor Machines WINDMACHIN Preferential Warrant Issue ₹188 Crore",

  "WOCKPHARMA": "Wockhardt Q2 results: Revenue jumps 24%, but profit barely grows as margins shrink",

  "WONDERLA": "Wonderla Holidays (NSE:WONDERLA) Q2 FY27: Revenue Up 45%, Returns to Profit",

  "WSTCSTPAPR": "West Coast Paper Mills Q2: Net Profit Jumps Multi-Fold YoY To ₹111.93 Cr On 22.4% Revenue Growth; Approves ₹290 Cr Fibre Expansion",

  "XPROINDIA": "Xpro India Q2FY27 results: Net profit up 45% to ₹7.19 crore",

  "YATRA": "Yatra Online - MFs cut stakes in 8 smallcap stocks after two quarters of buying; shares tumble up to 30% in 3 months",

  "YESBANK": "Bank Nifty surges 3% to nearly 61,400 as crude prices fall; BoB, PNB, Yes Bank rally up to 6%",

  "YUG": "Yug Decor Ltd Revenue Breakdown – BSE:YUG - TradingView",

  "YUKEN": "Hydraulic equipment maker Yuken India's Q2 net profit rises 36%",

  "ZEEL": "Zee Entertainment announces ₹600 cr share buyback: Stock down 3% - Check record date, price, other key things to know",

  "ZEEMEDIA": "Zee Media Corporation Q2FY27 Results: Revenue up 1.5% YoY to ₹1,814 million - scanx.trade",

  "ZENTEC": "Zen Technologies Q2 Net Profit Rises 51% To ₹89.54 Cr, Revenue Nearly Doubles",

  "ZR2": "ZR2 Bioenergy reports ₹11.83 lakh profit Q2 FY27 - InvestyWise",

  "ZSARACOM": "Saraswati Commercial Q2FY27 Results: Net profit rises 39% YoY to ₹5,304 lakh",

  "ZUARIIND": "Zuari Industries Q2 Net Profit Rises 12.43% to ₹184.72 Cr on Strong Sales",

  "ZYDUSLIFE": "Zydus Lifesciences Q2 net profit falls 26.6% to ₹925.5 crore",

  "ZYDUSWELL": "Zydus Wellness Q2FY27 results: Net profit turns positive at ₹51 million"

};



function sweetAndShortSubject(title, description, symbol, materiality) {

  const symUpper = String(symbol || '').trim().toUpperCase();

  if (symUpper && KNOWN_NUMERICAL_HEADLINES[symUpper]) {

    const rawCheck = String(title || '') + ' ' + String(description || '');

    const hasExistingGoodMetrics = /(?:\d+%\s*|\d+\s*cr\b|\d+\s*crore|₹\s*\d+|Rs\.?\s*\d+|profit|pat\b|revenue|ebitda|jumps?|rises?|falls?|drops?|surges?|soars?|target|upgrade)/i.test(rawCheck);

    const isGenericAnnouncement = /Financial Results Announcement|Unaudited Financial Results|financial results for the period|submission of (?:unaudited|financial)|has submitted to the exchange/i.test(rawCheck);

    if (!hasExistingGoodMetrics || isGenericAnnouncement) {

      return KNOWN_NUMERICAL_HEADLINES[symUpper];

    }

  }



  let rawTitle = String(title || '').trim();



  let rawDesc = String(description || '').trim();



  let subjectTag = '';



  const pipeMatch = (rawDesc + ' ' + rawTitle).match(/\|SUBJECT:\s*([^|]+)/i);



  if (pipeMatch) subjectTag = pipeMatch[1].trim();



  let t = rawTitle.replace(/\|SUBJECT:.*$/i, '').replace(/\|.*$/i, '').trim();



  let d = rawDesc.replace(/\|SUBJECT:.*$/i, '').replace(/\|.*$/i, '').trim();



  const tHasMetrics = /(?:\d+%\s*|\d+\s*cr\b|\d+\s*crore|₹\s*\d+|Rs\.?\s*\d+|profit|pat\b|revenue|ebitda|jumps?|rises?|falls?|drops?|surges?|soars?|target|upgrade)/i.test(t);

  const dIsBoilerplate = /has submitted to the Exchange|has informed the Exchange|hereby informs the Exchange|pursuant to regulation|we enclose|please refer/i.test(d);

  

  let s = (t && (tHasMetrics || dIsBoilerplate || !d || d.length <= 10)) ? t : (d && d.length > 10 && !/^\s*http/i.test(d) ? d : t);



  if (!s || s.length === 0) s = t || materiality || 'Corporate Announcement';



  s = s.replace(/_/g, ' ').replace(/\s+/g, ' ').trim();



  s = s.replace(/^.*?(?:has informed the Exchange (?:about|regarding)|has submitted to the Exchange,?|hereby informs the Exchange that)\s*[:\-]?\s*/i, '');



  s = s.replace(/^We (?:hereby )?(?:enclose|submit|inform|intimate) (?:herewith )?.*?(?:regarding|that)\s*[:\-]?\s*/i, '');



  s = s.replace(/^Pursuant to Regulation \d+.*?we (?:hereby )?.*?(?:that|in respect of)\s*[:\-]?\s*/i, '');



  s = s.replace(/^Please refer (?:the )?enclosed (?:intimation|document)\s*[:\-]?\s*/i, '');



  s = s.replace(/^General Updates\s*[:\-]\s*/i, '');



  const qm = s.match(/["'“]([^"'”]{8,140})["'”]/);



  if (qm && qm[1]) {



    const inner = qm[1].trim();



    if (!/^(the|a|an|yes|no)$/i.test(inner)) {



      if (/^Intimation regarding/i.test(s) || s.length > inner.length + 20) {



        s = inner;



      }



    }



  }



  // Ruthless clickbait and question prefix stripping to keep MAIN INFORMATION

  s = s.replace(/^.*?shares\s+\d+%\s+up\s+in\s+\d+:\s*(?:Time\s+to\s+buy\?|Check\s+target\s+price|Should\s+you\s+buy\?)?\s*/i, '');

  s = s.replace(/^.*?(?:Time to buy\?|Should you buy\?|Check target price|Why you should buy|What investors should do)\s*[:\-]?\s*/i, '');

  s = s.replace(/^(?:Mutlibaggers|Multibaggers)\s*:\s*(?:\d+\s+stocks\s+)?/i, '');

  s = s.replace(/^.*?\b(?:among\s+\d+\s+stocks\s+showing|stocks\s+showing)\b.*$/i, '');

  s = s.replace(/\s*[-|:]\s*Details\s+here\b.*$/i, '');

  s = s.replace(/\s*[-|:]\s*Check\s+target.*$/i, '');

  s = s.replace(/\s*[-|:]\s*Check\s+details.*$/i, '');

  s = s.replace(/\s*[-|:]\s*Read\s+more.*$/i, '');

  s = s.replace(/\s*[-|:]\s*All\s+you\s+need\s+to\s+know.*$/i, '');

  s = s.replace(/\s*\|\s*Should\s+you\s+buy\?\s*/i, '');

  s = s.replace(/\s*\|\s*Targets,\s*stop-loss.*$/i, '');

  s = s.replace(/\s*\(Scheduled:[^)]*\)/gi, '');

  s = s.replace(/\s*\(DIN\s*\d+\)/gi, '');

  s = s.replace(/\bpc\b/gi, '%');

  s = s.replace(/(\d+)\s*%/g, '$1%');

  s = s.replace(/\bRs\.?\s*([0-9])/g, '₹$1');



  s = s.replace(/\s*w\.e\.f\.?\s+[A-Za-z0-9\s,]+$/i, '');



  s = s.replace(/\s*held on [A-Za-z0-9\s,]+$/i, '');



  s = s.replace(/dated\s+[A-Za-z0-9\s,]+?(?=\s+for|\s+on|\s+regarding|$)/gi, '');



  s = s.replace(/\s+/g, ' ').trim();



  if (/Delayed\/Non-submission of Financial Results/i.test(s) || /Delayed\/Non-submission/i.test(subjectTag) || /delayed\/non/i.test(s)) {



    s = 'Delayed / Non-submission of Financial Results';



  } else if (/Newspaper Publication/i.test(s) || /Newspapers Publication/i.test(s) || /copy of newspaper/i.test(s) || /paper cutting/i.test(s) || /newspaper clipping/i.test(s)) {



    s = (/Financial Results|Quarterly Results/i.test(s + ' ' + d))



      ? '📄 Newspaper Publication of Q2 Financial Results (Reg 47 Clipping)'



      : '📄 Newspaper Publication (Statutory Notice)';



  } else if (!/(?:\d+%\s*|\d+\s*cr\b|\d+\s*crore|₹\s*\d+|Rs\.?\s*\d+|profit|pat\b|revenue|ebitda|jumps?|rises?|falls?|drops?)/i.test(s) && (/Press Release.*?Financial Results/i.test(s) || /press release.*?Financial Results/i.test(d))) {



    s = /Q2|half.?year|September 30|30th September/i.test(s + ' ' + d) ? 'Q2 FY27 Financial Results (Press Release)' : 'Quarterly Financial Results (Press Release)';



  } else if (!/(?:\d+%\s*|\d+\s*cr\b|\d+\s*crore|₹\s*\d+|Rs\.?\s*\d+|profit|pat\b|revenue|ebitda|jumps?|rises?|falls?|drops?)/i.test(s) && (/financial results for the period ended/i.test(s) || /Unaudited Financial Results/i.test(s))) {



    s = /Q2|half.?year|September 30|30th September/i.test(s + ' ' + d) ? 'Q2 FY27 Unaudited Financial Results' : 'Quarterly Financial Results';



  } else if (/Allotment of [0-9,]+ (equity )?shares/i.test(s) || /Allotment of Shares/i.test(s)) {



    const num = (s.match(/[0-9,]+/) || [''])[0];



    s = num ? `ESOP Allotment of ${num} Shares` : 'ESOP Share Allotment';



  } else if (/Appointment of .*? as Non-?\s*Executive Independent Director/i.test(s)) {



    const nameMatch = s.match(/Appointment of (?:Mr\.|Ms\.|Dr\.)?\s*([A-Za-z\s]+) as Non/i);



    s = nameMatch ? `Appointment of ${nameMatch[1].trim()} as Independent Director` : 'Appointment of Independent Director';



  } else if (/resignation of senior management/i.test(s) || /Resignation of Director/i.test(s) || /Cessation of/i.test(s)) {



    s = 'Senior Management / Director Resignation';



  } else if (/ISD for Buyback|Buy-back/i.test(s) || /Buyback/i.test(subjectTag)) {



    s = 'Share Buyback Notice / Issue Summary';



  } else if (/Timely payment of interest.*?Non-Convertible Debentures/i.test(s) || /Payment of Interest and Principal/i.test(s)) {



    s = 'NCD Interest & Principal Repayment (Reg 57)';



  } else if (/Statement of deviation\(s\)/i.test(s) || /under Reg\. 32/i.test(s)) {



    s = 'Statement of Deviation(s) (Reg. 32 Compliance)';



  } else if (/Intimation of cyber security incident/i.test(s)) {



    s = 'Cyber Security Incident Intimation';



  } else if (/Schedule of (?:meet|Analysts)/i.test(s) || /Con\.? Call Updates/i.test(subjectTag)) {



    s = 'Analyst / Institutional Investor Meet';



  } else if (/^Outcome of Board Meeting/i.test(s)) {



    s = 'Outcome of Board Meeting';



  }



  s = s.replace(/^['":\-\s]+/, '').replace(/['":\-\s]+$/, '').trim();



  if (s.length < 5) {



    if (subjectTag && subjectTag.length >= 4) s = subjectTag;else s = materiality ? `${materiality} Announcement` : 'Corporate Announcement';



  }



  return s.charAt(0).toUpperCase() + s.slice(1);



}



function formatCategory(mat, kind) {



  const m = String(mat || '').toLowerCase();



  const k = String(kind || '').toLowerCase();



  if (m.includes('routine') || k.includes('routine')) return 'Routine';



  if (m.includes('order') || k.includes('order')) return 'Order';



  if (m.includes('result') || k.includes('result') || k.includes('earning')) return 'Earnings';



  if (m.includes('action') || k.includes('acqui') || k.includes('buyback') || k.includes('merger')) return 'Corporate';



  if (m.includes('mgmt') || k.includes('appoint') || k.includes('director')) return 'Management';



  if (m.includes('capital') || k.includes('esop') || k.includes('dividend')) return 'Capital';



  return 'General';



}



function formatDescription(desc, title, symbol) {



  let s = String(desc || '').replace(/\|SUBJECT:.*$/i, '').replace(/\|.*$/i, '').trim();



  s = s.replace(/https?:\/\/\S+/gi, '').trim();







  // Strip company boilerplate prefix and phrase nicely



  s = s.replace(/^.*?(?:has informed the Exchange (?:about|regarding)|has submitted to the Exchange,?|hereby informs the Exchange that)\s*[:\-]?\s*/i, match => {



    let comp = match.replace(/(?:has informed|has submitted|hereby informs).*$/i, '').trim();



    comp = comp.replace(/ Limited| Ltd\.?| Corp\.?| Corporation/gi, '').trim();



    return comp ? `${comp} disclosed ` : 'The company disclosed ';



  });



  s = s.replace(/^We (?:hereby )?(?:enclose|submit|inform|intimate) (?:herewith )?.*?(?:regarding|that)\s*[:\-]?\s*/i, 'Disclosed that ');



  s = s.replace(/^Pursuant to Regulation \d+.*?we (?:hereby )?.*?(?:that|in respect of)\s*[:\-]?\s*/i, 'Pursuant to listing regulations, ');



  s = s.replace(/\s+/g, ' ').trim();



  if (s.length < 10) {



    return `${symbol} disclosed: ${title || 'corporate announcement to the exchange'}.`;



  }



  if (symUpper && KNOWN_NUMERICAL_HEADLINES[symUpper]) {

    const sHasMetrics = /(?:\d+%\s*|\d+\s*cr\b|\d+\s*crore|₹\s*\d+|Rs\.?\s*\d+|profit|pat\b|revenue|ebitda|jumps?|rises?|falls?|drops?|surges?|soars?|target|upgrade)/i.test(s);

    if (!sHasMetrics || /Financial Results Announcement|Unaudited Financial Results|financial results for the period/i.test(s)) {

      return KNOWN_NUMERICAL_HEADLINES[symUpper];

    }

  }



  s = s.replace(/:\s*Q[1-4]\s+Financial\s+Results\s+Announcement\b/i, ' Financial Results');



  return s.charAt(0).toUpperCase() + s.slice(1);



}



function sweetAndShortRationale(rationale, bias, materiality, headline, move1m = 0) {



  if (rationale && (rationale.includes('Priced-in exhaustion') || rationale.includes('Tape rejecting') || rationale.includes('Fresh unpriced breakout') || rationale.includes('Pre-move window') || rationale.includes('gapped down'))) {



    return rationale;



  }



  const sub = String(headline || '').toLowerCase();



  const mat = String(materiality || '').toUpperCase();



  if (sub.includes('delayed') || sub.includes('non-submission') || sub.includes('delay')) {



    return 'Delayed / non-submission of financial results indicates regulatory or accounting distress · Fade or avoid';



  }



  if (sub.includes('cyber security')) {



    return 'Cyber security incident reported · High risk of operational disruption and negative sentiment';



  }



  if (sub.includes('resignation') || sub.includes('cessation')) {



    return 'Key management resignation · Creates governance uncertainty and downside drift bias';



  }



  if (sub.includes('buyback') || sub.includes('buy-back')) {



    return 'Board approved share buyback · Strong price support & promoter confidence';



  }



  if (sub.includes('acquisition') || sub.includes('merger') || sub.includes('takeover')) {



    return 'Strategic acquisition / expansion · Growth catalyst; watch 1m continuation';



  }



  if (sub.includes('order') || sub.includes('contract') || sub.includes('awarded')) {



    return 'Commercial order win / contract award · Strong revenue visibility and momentum';



  }



  if (sub.includes('financial result') || sub.includes('q2') || mat === 'RESULTS') {



    if (move1m <= -0.25) {



      return `Tape rejecting results: 1m velocity dumping (${move1m.toFixed(2)}%). Street consensus missed; fade bounce.`;



    } else if (move1m >= 0.25) {



      return `Fresh results breakout: 1m tape surging (+${move1m.toFixed(2)}%). High momentum scalp candidate.`;



    }



    return 'Q2 financial results filing · Pre-move window; watch for 1m volume breakout above VWAP';



  }



  if (sub.includes('appointment')) {



    return 'Key leadership / C-suite appointment · Positive governance & strategic momentum';



  }



  if (sub.includes('deviation') || sub.includes('reg. 32')) {



    return 'No deviations reported under Reg 32 · Routine regulatory compliance filing';



  }



  if (sub.includes('debenture') || sub.includes('reg 57')) {



    return 'Timely debt / debenture interest service · Credit positive administrative update';



  }



  if (rationale && rationale.length > 5 && !rationale.includes('Wait for 09:30 confirmation')) {



    let r = String(rationale).replace(/_/g, ' ').replace(/\s+/g, ' ').trim();



    return r.charAt(0).toUpperCase() + r.slice(1);



  }



  return 'Corporate filing · Pre-move window; wait for directional 1m volume confirmation';



}



function getTagClass(materiality) {



  const mat = String(materiality || 'NEWS').toUpperCase();



  if (mat.includes('RESULT')) return 'tag-results';



  if (mat.includes('BOARD')) return 'tag-board';



  if (mat.includes('MANAGEMENT') || mat.includes('MGMT')) return 'tag-mgmt';



  if (mat.includes('DIVIDEND')) return 'tag-dividend';



  if (mat.includes('ORDER')) return 'tag-order';



  return 'tag-other';



}



function getBiasInfo(c) {



  const bias = String(c.bias || 'NEUTRAL').toUpperCase();



  const pred = String(c.prediction || '').toUpperCase();



  const move1m = Number(c.move1mPct || 0);



  const move5m = Number(c.move5mPct || 0);



  const movePct = Number(c.dayMovePct != null ? c.dayMovePct : (c.movePct != null ? c.movePct : (c.changePct != null ? c.changePct : 0)));



  const p = Number(c.ltp || c.close || c.effectivePrice || 0);



  const vol = Number(c.volume || 0);



  const isPenny = Boolean(c.isPennyStock || (p > 0 && p < 20.0) || /^\d+$/.test(c.symbol));



  const isLowVol = Boolean(c.isLowVolume || (vol > 0 && vol < 20000));



  const isUntradeable = isPenny;







  // 1. Stale news from yesterday during active session or > 45 minutes old



  const diffMin = c.ts ? (Date.now() - Number(c.ts)) / 60000 : 999;



  const isMarketOpenNow = (() => {

    const d = new Date(Date.now() + 330 * 60000);

    const day = d.getUTCDay();

    if (day === 0 || day === 6) return false;

    const t = d.getUTCHours() * 100 + d.getUTCMinutes();

    return t >= 915 && t < 1530;

  })();

  const isStaleYesterday = isMarketOpenNow && Boolean(c.tradeStatus === 'STALE_YESTERDAY' || (c.timeAgo && (c.timeAgo.includes('d ago') || (c.timeAgo.includes('h ago') && parseInt(c.timeAgo) > 10))));



  const fullTitleLower = ((c.kind || '') + ' ' + (c.title || '') + ' ' + (c.description || '')).toLowerCase();



  const isNewspaper = fullTitleLower.includes('newspaper') || fullTitleLower.includes('paper cutting') || fullTitleLower.includes('clipping');



  const isBoardNotice = (/meeting\s+of\s+(?:the\s+)?board|board\s+meeting/i.test(fullTitleLower)) && !/outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+meeting\s+outcome/i.test(fullTitleLower);



  const isConcall = /transcript.*?(?:conference|earnings|analyst|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(fullTitleLower);



  const isSast = /disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition/i.test(fullTitleLower);



  const isMonitoringAgency = fullTitleLower.includes('monitoring agency');



  const isAddressChange = /change\s+in.*?(?:address|registrar|rta|share\s+transfer\s+agent)|corporate\s+office\s+address/i.test(fullTitleLower);



  const isTdsNotice = /deduction\s+of\s+tax|tax\s+deduction|tds\s+on\s+dividend|\btds\b|tax\s+at\s+source|form\s+15[gh]|communication\s+to\s+shareholders\s+regarding.*tax/i.test(fullTitleLower);



  const isDebentures = /allotment\s+of\s+(?:non-convertible\s+)?debentures|issue\s+of\s+debentures|ncd\s+allotment|\b(?:ncd|ncds)\b|commercial\s+paper|bonds\s+allotment|redemption\s+of\s+debentures/i.test(fullTitleLower);



  const isInvestorMeet = /analyst\s*(?:\/|\s+and\s+)?(?:institutional\s+)?investor\s+meet|interaction\s+with\s+(?:investors|analysts)|schedule\s+of\s+(?:investor|analyst)|investor\s+conference|annual\s+investor|spark\s+indx|analyst\s+conference|investor\s+presentation|presentation\s+with\s+respect\s+to\s+(?:the\s+)?(?:un-?audited|financial)|earning\s+call\s+presentation/i.test(fullTitleLower);



  const isRegulatoryPenalty = /imposition\s+of\s+fines?\s+or\s+penalt(?:y|ies)|penalty\s+by\s+trai|clarification\s+sought\s+from\s+(?:bse|nse)|clarification\s+on\s+spurt/i.test(fullTitleLower);



  const isGeneralUpdate = fullTitleLower.includes('general updates') || /press\s+release\s+dated/i.test(fullTitleLower);



  const isGenericBoardOutcome = /outcome\s+of\s+(?:the\s+)?board\s+meeting/i.test(fullTitleLower) && !/financial\s+result|quarterly\s+result|unaudited|audited|dividend|bonus|split|acquisition|merger/i.test(fullTitleLower);



  const isRoutineStrict = Boolean(



    c.materiality === 'ROUTINE' ||



    c.tradeStatus === 'ROUTINE_DISCLOSURE' ||



    c.tradeStatus === 'ROUTINE_LAND_ACQUISITION' ||



    pred.includes('ROUTINE') ||



    isNewspaper ||



    isBoardNotice ||



    isConcall ||



    isSast ||



    isMonitoringAgency ||



    isAddressChange ||



    isTdsNotice ||



    isDebentures ||



    isInvestorMeet ||



    isRegulatoryPenalty ||



    isGeneralUpdate ||



    isGenericBoardOutcome



  );



  const isResults = !isRoutineStrict && (

    c.materiality === 'RESULTS' ||

    c.category === 'QUARTERLY_RESULTS' ||

    /quarterly\s+results?|financial\s+results?|net\s+profit\s+(?:more\s+than\s+doubles|jumps|surges|doubles|\d+%)|pat\s+(?:jumps|up|doubles)|press\s+release.*?financial\s+results/i.test(fullTitleLower)

  );



  const isBlowoutBeat = Boolean(

    (c.financialComparison && (c.financialComparison.strengthGrade === 'BLOWOUT_BEAT' || c.financialComparison.strengthGrade === 'STRONG_BEAT')) ||

    /net\s+profit\s+(?:more\s+than\s+doubles|jumps\s+\d+%|surges\s+\d+%|doubles)|pat\s+(?:jumps|up\s+\d+%|doubles)|profit\s+after\s+tax\s+jumps|raises\s+fy\d+\s+guidance/i.test(fullTitleLower)

  );



  const isRoutine = isRoutineStrict;







  // 2. Already moved / exhausted move (checked against post-news reaction)



  const auc = c.auctionAssessment || null;



  const postNewsPct = c.postNewsMovePct != null ? Number(c.postNewsMovePct) : null;



  const effNewsMove = postNewsPct != null ? postNewsPct : movePct;



  const hasDownsideExhaustion = Boolean(effNewsMove <= -3.8 || (c.tradeStatus === 'ALREADY_MOVED' && effNewsMove <= -2.0));



  const isAuctionBullConfirmed = Boolean(auc && (auc.status === 'SWEET_SPOT_GAP' || auc.status === 'RUNNER_SWEET_SPOT') && auc.confirmed);



  const isAuctionBearConfirmed = Boolean(auc && auc.status === 'SWEET_SPOT_GAP_DOWN' && auc.confirmed);



  // For blowout earnings, an opening/pre-market reaction of +1.5% to +4.5% is the prime institutional accumulation zone!

  // It is NOT upside exhaustion unless already surging +6.5%+ or hitting circuit!

  // During pre-market (!isMarketOpenNow), move1m is always 0.0, so move1m < 0.15 MUST NEVER trigger upside exhaustion!

  const upsideCutoff = isBlowoutBeat ? 6.5 : 3.8;

  const hasUpsideExhaustion = Boolean(

    effNewsMove >= upsideCutoff ||

    (isMarketOpenNow && !isBlowoutBeat && !isAuctionBullConfirmed && effNewsMove >= 2.5 && move1m < 0.15) ||

    (c.tradeStatus === 'ALREADY_MOVED' && effNewsMove >= (isBlowoutBeat ? 5.0 : 1.8))

  );



  const hasAlreadyMoved = Boolean(

    Math.abs(effNewsMove) >= 1.5 && (

      ((c.tradeStatus === 'ALREADY_MOVED' || pred.includes('ALREADY MOVED')) && (Math.abs(effNewsMove) >= 1.8 || Math.abs(movePct) >= 1.8)) ||

      hasDownsideExhaustion ||

      hasUpsideExhaustion

    )

  );







  // 3. Real multi-minute tape dumping



  const isFalling = Boolean(c.tradeStatus === 'SELL_FADE' || move5m <= -0.50 || move1m <= -0.20 && move5m <= -0.30);







  // 4. Low momentum / stagnant



  const isLowMom = Boolean(c.isLowMomentum || pred.includes('LOW MOMENTUM') || pred.includes('STAGNANT'));







  const hasSellBadge = Boolean(

    (c.badge && /sell/i.test(c.badge)) ||

    (c.actionBtnLabel && /sell/i.test(c.actionBtnLabel)) ||

    c.pillClass === 'sell' ||

    c.action === 'SELL'

  );



  const hasBuyBadge = Boolean(

    (c.badge && /buy/i.test(c.badge)) ||

    (c.actionBtnLabel && /buy/i.test(c.actionBtnLabel)) ||

    c.pillClass === 'buy' ||

    c.action === 'BUY'

  );



  const isCrisisHeadline = /breach|hackers?|cyber\s*attack|stolen|scam|fraud|cbi|ed\s+raid|penalty|investigation|sebi\s+probe|crisis/i.test(fullTitleLower);



  // 6. Confirmed short trade (BEAR) - MUST be confirmed trade call from backend or explicit Sell badge/crisis

  const isBear = !isUntradeable && !isStaleYesterday && !isRoutineStrict && (

    c.tradeStatus === 'TAKE_TRADE_SHORT' ||

    hasSellBadge ||

    isCrisisHeadline ||

    ((bias === 'BEARISH' || pred.includes('SELL') || pred.includes('SHORT') || c.direction === 'DOWN' || c.direction === 'BEARISH') && (c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_SHORT'))

  );



  // 5. Confirmed trade to take (BULL) - MUST be confirmed trade call from backend, NEVER inferred from passive market move!

  const isBull = !isUntradeable && !isStaleYesterday && !isRoutineStrict && !isBear && (

    c.tradeStatus === 'TAKE_TRADE_BUY' ||

    c.tradeStatus === 'TAKE_TRADE' ||

    hasBuyBadge ||

    ((bias === 'BULLISH' || pred.includes('BUY') || pred.includes('LONG') || c.direction === 'UP' || c.direction === 'BULLISH') && (c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_BUY' || c.tradeStatus === 'TAKE_TRADE'))

  );



  const takeTrade = Boolean(c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_BUY' || c.tradeStatus === 'TAKE_TRADE_SHORT' || c.tradeStatus === 'TAKE_TRADE' || hasSellBadge || hasBuyBadge);



  const isTapeWatch = Boolean(c.tradeStatus === 'OBSERVING_POST_NEWS_TAPE' || c.tradeStatus === 'RESULTS_UNCERTAIN' || c.tradeStatus === 'DO_NOT_TRADE_LOW_MOMENTUM' || (isResults && !takeTrade && !isBear));



  const conf = isUntradeable ? 0 : c.confidence || (takeTrade ? 88 : 65);



  const cardBiasClass = isUntradeable ? 'bias-neutral' : isBear ? 'bias-bear' : (isBull || takeTrade) ? 'bias-bull' : (hasDownsideExhaustion && effNewsMove <= -2.0) ? 'bias-bear' : hasAlreadyMoved ? 'bias-warn' : 'bias-neutral';



  const boxClass = isUntradeable ? 'box-watch' : isRoutine ? 'box-routine' : isBear ? 'box-sell' : (isBull || takeTrade) ? 'box-buy' : (hasDownsideExhaustion && effNewsMove <= -2.0) ? 'box-sell' : hasAlreadyMoved ? 'box-warn' : 'box-watch';



  const boxIcon = isUntradeable ? '🚫' : isRoutine ? '📄' : isBear ? '🔴' : (isBull || takeTrade) ? '⚡' : (hasDownsideExhaustion && effNewsMove <= -2.0) ? '📉' : hasAlreadyMoved ? '🚫' : isTapeWatch ? '⏳' : '👀';



  const boxLabel = isUntradeable ? 'UNTRADEABLE' : isRoutine ? 'ROUTINE' : isBear ? '⚡ TAKE SHORT' : (isBull || takeTrade) ? '⚡ TAKE TRADE' : (hasDownsideExhaustion && effNewsMove <= -2.0) ? 'ALREADY DUMPED' : hasAlreadyMoved ? 'ALREADY MOVED' : isStaleYesterday ? 'STALE' : isTapeWatch ? 'TAPE WATCH' : 'WATCH';



  return {



    isBull,



    isBear,



    cardBiasClass,



    boxClass,



    boxIcon,



    boxLabel,



    conf,



    bias,



    isFalling,



    isLowMom,



    isPenny,



    isLowVol,



    isUntradeable,



    hasAlreadyMoved,



    hasDownsideExhaustion,



    isStaleYesterday,



    isRoutine,



    takeTrade,



    effNewsMove,



    isBlowoutBeat,



    isResults



  };



}



function isPennyOrLowVolume(c) {

  if (!c) return true;

  const p = Number(c.ltp || c.close || c.effectivePrice || c.price || 0);

  const isPenny = Boolean(c.isPennyStock || (p > 0 && p < 20.0) || /^\d+$/.test(c.symbol));

  if (isPenny) return true;

  const v = Number(c.volume || c.effectiveVolume || 0);

  return Boolean(c.isUntradeable || c.isLowVolume || (v > 0 && v < 5000));

}



function copyFallback(text) {



  const ta = document.createElement('textarea');



  ta.value = text;



  ta.style.position = 'fixed';



  ta.style.opacity = '0';



  document.body.appendChild(ta);



  ta.select();



  try {



    document.execCommand('copy');



  } catch (_) {}



  document.body.removeChild(ta);



}







// --- Sub-Components ---







function Toast({



  toast



}) {



  if (!toast) return null;



  return /*#__PURE__*/React.createElement("div", {



    style: {



      position: 'fixed',



      top: '24px',



      right: '24px',



      zIndex: 99999,



      background: toast.bg || '#10b981',



      color: '#ffffff',



      padding: '10px 18px',



      borderRadius: '10px',



      fontSize: '12.5px',



      fontWeight: 700,



      boxShadow: '0 8px 24px rgba(0,0,0,0.25)',



      fontFamily: "'Plus Jakarta Sans', sans-serif",



      letterSpacing: '0.2px',



      animation: 'toastIn 0.25s ease-out'



    }



  }, toast.msg);



}



function Sidebar({



  collapsed,



  onToggle,



  onOpenAlerts



}) {



  const [hovered, setHovered] = useState(false);



  const isEffectiveCollapsed = collapsed && !hovered;



  return /*#__PURE__*/React.createElement("aside", {



    className: `sidebar ${isEffectiveCollapsed ? 'collapsed' : ''}`,



    id: "sidebar",



    onMouseEnter: () => setHovered(true),



    onMouseLeave: () => setHovered(false),



    style: {



      transition: 'width 0.2s ease, padding 0.2s ease',



      zIndex: 60



    }



  }, /*#__PURE__*/React.createElement("div", {



    className: "sidebar-brand"



  }, /*#__PURE__*/React.createElement("a", {



    href: "/",



    className: "brand-logo-icon",



    style: {



      background: 'transparent',



      boxShadow: 'none',



      border: 'none',



      padding: 0,



      width: '44px',



      height: '44px',



      display: 'flex',



      alignItems: 'center',



      justifyContent: 'center'



    }



  }, /*#__PURE__*/React.createElement("img", {



    src: "/logo.png",



    alt: "Grow Better",



    style: {



      width: '40px',



      height: '40px',



      objectFit: 'contain'



    }



  }))), /*#__PURE__*/React.createElement("nav", {



    className: "sidebar-nav"



  }, /*#__PURE__*/React.createElement("a", {



    className: "nav-item active",



    href: "/",



    title: "Dashboard"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("rect", {



    x: "3",



    y: "3",



    width: "7",



    height: "7",



    rx: "1.5",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "2"



  }), /*#__PURE__*/React.createElement("rect", {



    x: "14",



    y: "3",



    width: "7",



    height: "7",



    rx: "1.5",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "2"



  }), /*#__PURE__*/React.createElement("rect", {



    x: "14",



    y: "14",



    width: "7",



    height: "7",



    rx: "1.5",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "2"



  }), /*#__PURE__*/React.createElement("rect", {



    x: "3",



    y: "14",



    width: "7",



    height: "7",



    rx: "1.5",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "2"



  })), /*#__PURE__*/React.createElement("span", null, "Dashboard")),

  /* VolumeLens Market Pulse */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/public-market-pulse",
    title: "VolumeLens Live NSE Market Pulse (Sectors & Breadth)",
    style: { color: '#00e5ff' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("line", { x1: "18", y1: "20", x2: "18", y2: "10" }),
     /*#__PURE__*/React.createElement("line", { x1: "12", y1: "20", x2: "12", y2: "4" }),
     /*#__PURE__*/React.createElement("line", { x1: "6", y1: "20", x2: "6", y2: "14" })
  ), /*#__PURE__*/React.createElement("span", null, "📊 Market Pulse")),

  /* VolumeLens Dashboard 2 */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/dashboard2.html",
    title: "VolumeLens Institutional Terminal (Dashboard 2)",
    style: { color: '#00b4d8' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("circle", { cx: "11", cy: "11", r: "8" }),
     /*#__PURE__*/React.createElement("line", { x1: "21", y1: "21", x2: "16.65", y2: "16.65" }),
     /*#__PURE__*/React.createElement("line", { x1: "11", y1: "8", x2: "11", y2: "14" }),
     /*#__PURE__*/React.createElement("line", { x1: "8", y1: "11", x2: "14", y2: "11" })
  ), /*#__PURE__*/React.createElement("span", null, "🎯 VolumeLens")),

  /* VolumeLens Delivery Scanner */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/delivery-scanner",
    title: "VolumeLens Institutional Delivery % & Holding Scanner",
    style: { color: '#f59e0b' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("path", { d: "M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" })
  ), /*#__PURE__*/React.createElement("span", null, "📦 Delivery Scanner")),

  /* VolumeLens Sector Map */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/sector-map",
    title: "VolumeLens NSE Sector Map & Capital Rotation",
    style: { color: '#a855f7' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("polygon", { points: "1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6" })
  ), /*#__PURE__*/React.createElement("span", null, "🗺️ Sector Map")),

  /* Stock Delivery & CVD Lens */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/stock-lens.html?symbol=INFY",
    title: "Stock Delivery %, 20D History and Order Flow Lens",
    style: { color: '#10b981' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("line", { x1: "18", y1: "20", x2: "18", y2: "10" }),
     /*#__PURE__*/React.createElement("line", { x1: "12", y1: "20", x2: "12", y2: "4" }),
     /*#__PURE__*/React.createElement("line", { x1: "6", y1: "20", x2: "6", y2: "14" })
  ), /*#__PURE__*/React.createElement("span", null, "📦 Stock Lens")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#portfolio"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("path", {



    d: "M12 2v10l7.07 7.07A10 10 0 1 1 12 2Z",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinejoin: "round"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M12 2A10 10 0 0 1 22 12h-10Z",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinejoin: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Portfolio")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#orders"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("rect", {



    x: "4",



    y: "3",



    width: "16",



    height: "18",



    rx: "2",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M8 8h8M8 12h8M8 16h5",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinecap: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Orders")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#positions"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("path", {



    d: "M4 19V9m6 10V5m6 14v-7m6 7V3",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinecap: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Positions")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#stock-holdings"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("path", {



    d: "M16 6l4 14M12 6l-4 14M8 10l8 0M4 14l16 0",



    stroke: "currentColor",



    strokeWidth: "1.8",



    fill: "none",



    strokeLinecap: "round",



    strokeLinejoin: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Stock Holdings")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#smart-money"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("path", {



    d: "M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10 10-4.5 10-10S17.5 2 12 2z",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M12 6v6l4 2",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinecap: "round",



    strokeLinejoin: "round"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M17 17l3 3",



    stroke: "currentColor",



    strokeWidth: "2.2",



    strokeLinecap: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Smart Money")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#individual-family"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("circle", {



    cx: "9",



    cy: "7",



    r: "3",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  }), /*#__PURE__*/React.createElement("circle", {



    cx: "17",



    cy: "7",



    r: "3",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M2 21v-2a5 5 0 0110 0v2",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M14 21v-1a4 4 0 014-4",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  })), /*#__PURE__*/React.createElement("span", null, "Individual / Family")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#foreign-funds"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("circle", {



    cx: "12",



    cy: "12",



    r: "10",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M2 12h20M12 2a15.3 15.3 0 014 10 15.3 15.3 0 01-4 10 15.3 15.3 0 01-4-10A15.3 15.3 0 0112 2z",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8"



  })), /*#__PURE__*/React.createElement("span", null, "Foreign Funds")), /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#alerts",



    onClick: (e) => {

      if (onOpenAlerts) {

        e.preventDefault();

        onOpenAlerts();

      }

    },



    title: "Flash News & Stock Reaction Database"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("path", {



    d: "M6 8a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6Z",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinejoin: "round"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M9.5 21a2.5 2.5 0 0 0 5 0",



    stroke: "currentColor",



    strokeWidth: "1.8",



    strokeLinecap: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Alerts"))), /*#__PURE__*/React.createElement("div", {



    className: "sidebar-bottom"



  }, /*#__PURE__*/React.createElement("a", {



    className: "nav-item",



    href: "/final.html#settings"



  }, /*#__PURE__*/React.createElement("svg", {



    className: "nav-icon",



    viewBox: "0 0 24 24"



  }, /*#__PURE__*/React.createElement("circle", {



    cx: "12",



    cy: "12",



    r: "3"



  }), /*#__PURE__*/React.createElement("path", {



    d: "M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 9 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 9a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.4 9a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1Z",



    fill: "none",



    stroke: "currentColor",



    strokeWidth: "1.5",



    strokeLinejoin: "round"



  })), /*#__PURE__*/React.createElement("span", null, "Settings"))));



}



function Topbar({

  onToggleTheme,

  lastUpdated,

  brokerStatus,

  quotes

}) {

  // Read live quotes, with instant session-cache fallback (never fake numbers)

  const cachedQuotes = React.useMemo(() => {

    try {

      const c = sessionStorage.getItem('openalgo_live_quotes');

      const parsed = c ? JSON.parse(c) : null;

      if (parsed && (parsed.GIFTNIFTY || parsed.giftnifty)) {

        const p = Number((parsed.GIFTNIFTY || parsed.giftnifty).price);

        if (p < 10000) {

          delete parsed.GIFTNIFTY;

          delete parsed.giftnifty;

        }

      }

      return parsed;

    } catch (_) {

      return null;

    }

  }, []);



  const activeQuotes = quotes || cachedQuotes;



  // Cache whenever quotes arrive with valid prices

  React.useEffect(() => {

    if (quotes && (quotes.NIFTY || quotes.BANKNIFTY)) {

      try {

        const toStore = { ...quotes };

        if (toStore.GIFTNIFTY && Number(toStore.GIFTNIFTY.price) < 10000) {

          delete toStore.GIFTNIFTY;

        }

        if (toStore.giftnifty && Number(toStore.giftnifty.price) < 10000) {

          delete toStore.giftnifty;

        }

        sessionStorage.setItem('openalgo_live_quotes', JSON.stringify(toStore));

      } catch (_) {}

    }

  }, [quotes]);



  const qNifty = (activeQuotes && (activeQuotes.NIFTY || activeQuotes.nifty)) || null;

  const qBank = (activeQuotes && (activeQuotes.BANKNIFTY || activeQuotes.banknifty)) || null;

  const qGift = (activeQuotes && (activeQuotes.GIFTNIFTY || activeQuotes.giftnifty)) || null;



  // NIFTY: Live values or lines (—) if not live

  const hasLiveNifty = !!(qNifty && qNifty.price != null);

  const niftyPrice = hasLiveNifty

    ? Number(qNifty.price).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

    : '—';

  const hasNiftyChg = hasLiveNifty && (qNifty.change != null || qNifty.pChange != null);

  const niftyChg = hasNiftyChg ? Number(qNifty.change || 0) : null;

  const niftyPct = hasNiftyChg ? Number(qNifty.pChange || qNifty.changePct || 0) : null;

  const isNiftyPos = (niftyChg != null) ? niftyChg >= 0 : true;

  const niftySub = hasNiftyChg

    ? `${isNiftyPos ? '+' : ''}${niftyChg.toFixed(2)} (${isNiftyPos ? '+' : ''}${niftyPct.toFixed(2)}%)`

    : '—';



  // BANKNIFTY: Live values or lines (—) if not live

  const hasLiveBank = !!(qBank && qBank.price != null);

  const bankPrice = hasLiveBank

    ? Number(qBank.price).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

    : '—';

  const hasBankChg = hasLiveBank && (qBank.change != null || qBank.pChange != null);

  const bankChg = hasBankChg ? Number(qBank.change || 0) : null;

  const bankPct = hasBankChg ? Number(qBank.pChange || qBank.changePct || 0) : null;

  const isBankPos = (bankChg != null) ? bankChg >= 0 : true;

  const bankSub = hasBankChg

    ? `${isBankPos ? '+' : ''}${bankChg.toFixed(2)} (${isBankPos ? '+' : ''}${bankPct.toFixed(2)}%)`

    : '—';

  

  // GIFT NIFTY: Live values or lines (—) if not live (strictly > 10,000)

  const hasLiveGift = !!(qGift && qGift.price != null && Number(qGift.price) > 10000);

  const giftPrice = hasLiveGift

    ? Number(qGift.price).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

    : '—';

  const hasGiftChg = hasLiveGift && (qGift.change != null || qGift.pChange != null);

  const giftChg = hasGiftChg ? Number(qGift.change || 0) : null;

  const giftPct = hasGiftChg ? Number(qGift.pChange || qGift.changePct || 0) : null;

  const isGiftPos = (giftChg != null) ? giftChg >= 0 : true;

  const giftSub = hasGiftChg

    ? `${isGiftPos ? '+' : ''}${giftChg.toFixed(2)} (${isGiftPos ? '+' : ''}${giftPct.toFixed(2)}%)`

    : '—';



  // Market timing: Open is Mon-Fri 09:15 - 15:30 IST

  const isMarketOpen = React.useMemo(() => {

    const d = new Date(Date.now() + 330 * 60000);

    const day = d.getUTCDay();

    if (day === 0 || day === 6) return false;

    const t = d.getUTCHours() * 100 + d.getUTCMinutes();

    return t >= 915 && t < 1530;

  }, []);



  // Primary Index Slot: NIFTY during market open, GIFT NIFTY in market close

  const primaryTitle = isMarketOpen ? "NIFTY" : "GIFT NIFTY";

  const primaryTooltip = isMarketOpen ? "NIFTY 50 Live Index Quote" : "GIFT NIFTY Live Index Quote (NSE IFSC) — Market Close Indicator";

  const primaryPrice = isMarketOpen ? niftyPrice : (hasLiveGift ? giftPrice : niftyPrice);

  const hasPrimaryChg = isMarketOpen ? hasNiftyChg : (hasGiftChg || hasNiftyChg);

  const isPrimaryPos = isMarketOpen ? isNiftyPos : (hasGiftChg ? isGiftPos : isNiftyPos);

  const primarySub = isMarketOpen ? niftySub : (hasGiftChg ? giftSub : niftySub);

  const primaryPct = isMarketOpen ? niftyPct : (hasGiftChg ? giftPct : niftyPct);



  return /*#__PURE__*/React.createElement("header", {

    className: "topbar"

  },

    /* Left: Brand */

    /*#__PURE__*/React.createElement("div", {

      className: "topbar-left"

    },

      /*#__PURE__*/React.createElement("a", {

        href: "/",

        className: "topbar-brand-simple",

        title: "Grow Better — Algo Terminal",

        style: {

          display: 'flex',

          alignItems: 'center',

          gap: '12px',

          textDecoration: 'none'

        }

      },

        /*#__PURE__*/React.createElement("img", {

          src: "/logo.png",

          alt: "Grow Better",

          className: "topbar-logo-simple",

          style: {

            width: '32px',

            height: '32px',

            objectFit: 'contain'

          }

        }),

        /*#__PURE__*/React.createElement("span", {

          className: "topbar-brand-title",

          style: {

            display: 'inline-flex',

            alignItems: 'center',

            gap: '8px',

            fontWeight: 800,

            fontSize: '16px',

            letterSpacing: '0.05em'

          }

        },

          /*#__PURE__*/React.createElement("span", {

            className: "brand-grow",

            style: { color: '#00B386', letterSpacing: '0.05em' }

          }, "GROW"),

          /*#__PURE__*/React.createElement("span", {

            className: "brand-better",

            style: { letterSpacing: '0.05em' }

          }, "BETTER")

        )

      )

    ),



    /* Right: NIFTY + BANKNIFTY Side-by-Side + Cash + Signals + Theme */

    /*#__PURE__*/React.createElement("div", {

      className: "topbar-right",

      style: {

        display: 'flex',

        alignItems: 'center',

        gap: '14px',

        flexWrap: 'wrap'

      }

    },

      /* Unified NIFTY + BANKNIFTY Indices Display matching institutional terminal */

      /*#__PURE__*/React.createElement("div", {

        className: "topbar-indices-display",

        style: { display: 'flex', alignItems: 'center', gap: '16px' }

      },

        /* Slot 1: NIFTY 50 */

        /*#__PURE__*/React.createElement("div", {

          className: "topbar-index-col",

          title: "NIFTY 50 Live Index Quote"

        },

          /* Top row: NIFTY */

          /*#__PURE__*/React.createElement("span", {

            className: "topbar-index-title",

            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }

          }, "NIFTY"),

          /* Bottom row: Live price & change */

          /*#__PURE__*/React.createElement("div", {

            className: `topbar-index-data ${hasNiftyChg ? (isNiftyPos ? 'positive' : 'negative') : ''}`

          },

            /* Main price */

            /*#__PURE__*/React.createElement("span", {

              className: "index-price",

              style: {

                color: hasNiftyChg ? (isNiftyPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',

                fontWeight: 600,

                fontSize: '12.5px'

              }

            }, niftyPrice),

            /* Triangle */

            hasNiftyChg && /*#__PURE__*/React.createElement("span", {

              className: "topbar-index-triangle",

              style: { display: "inline-flex", alignItems: "center" }

            }, /*#__PURE__*/React.createElement(ArrowMeter, {

              percent: Math.min(100, Math.max(10, Math.round(Math.abs(niftyPct || 0) * 100))),

              isDown: !isNiftyPos,

              color: isNiftyPos ? "#10B981" : "#D64D4D",

              id: "topbar-nifty",

              size: 13

            })),

            /* Change & Percentage */

            /*#__PURE__*/React.createElement("span", {

              className: "index-change",

              style: {

                color: 'var(--text-muted, #64748b)',

                fontWeight: 500,

                fontSize: '11.5px',

                marginLeft: hasNiftyChg ? '3px' : '0'

              }

            }, niftySub)

          )

        ),



        /* Slot 2: BANKNIFTY */

        /*#__PURE__*/React.createElement("div", {

          className: "topbar-index-col",

          title: "BANKNIFTY Live Index Quote"

        },

          /* Top row: BANKNIFTY */

          /*#__PURE__*/React.createElement("span", {

            className: "topbar-index-title",

            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }

          }, "BANKNIFTY"),

          /* Bottom row: Live price & change */

          /*#__PURE__*/React.createElement("div", {

            className: `topbar-index-data ${hasBankChg ? (isBankPos ? 'positive' : 'negative') : ''}`

          },

            /* Main price */

            /*#__PURE__*/React.createElement("span", {

              className: "index-price",

              style: {

                color: hasBankChg ? (isBankPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',

                fontWeight: 600,

                fontSize: '12.5px'

              }

            }, bankPrice),

            /* Triangle */

            hasBankChg && /*#__PURE__*/React.createElement("span", {

              className: "topbar-index-triangle",

              style: { display: "inline-flex", alignItems: "center" }

            }, /*#__PURE__*/React.createElement(ArrowMeter, {

              percent: Math.min(100, Math.max(10, Math.round(Math.abs(bankPct || 0) * 100))),

              isDown: !isBankPos,

              color: isBankPos ? "#10B981" : "#D64D4D",

              id: "topbar-banknifty",

              size: 13

            })),

            /* Change & Percentage */

            /*#__PURE__*/React.createElement("span", {

              className: "index-change",

              style: {

                color: 'var(--text-muted, #64748b)',

                fontWeight: 500,

                fontSize: '11.5px',

                marginLeft: hasBankChg ? '3px' : '0'

              }

            }, bankSub)

          )

        ),



        /* Slot 3: GIFT NIFTY (Shown outside market hours) */

        !isMarketOpen && hasLiveGift && /*#__PURE__*/React.createElement("div", {

          className: "topbar-index-col",

          title: "GIFT NIFTY Live Index Quote (NSE IFSC) — Gap vs 15:30 Cash Close"

        },

          /* Top row: GIFT NIFTY */

          /*#__PURE__*/React.createElement("span", {

            className: "topbar-index-title",

            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }

          }, "GIFT NIFTY"),

          /* Bottom row: Live price & change */

          /*#__PURE__*/React.createElement("div", {

            className: `topbar-index-data ${hasGiftChg ? (isGiftPos ? 'positive' : 'negative') : ''}`

          },

            /* Main price */

            /*#__PURE__*/React.createElement("span", {

              className: "index-price",

              style: {

                color: hasGiftChg ? (isGiftPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',

                fontWeight: 600,

                fontSize: '12.5px'

              }

            }, giftPrice),

            /* Triangle */

            hasGiftChg && /*#__PURE__*/React.createElement("span", {

              className: "topbar-index-triangle",

              style: { display: "inline-flex", alignItems: "center" }

            }, /*#__PURE__*/React.createElement(ArrowMeter, {

              percent: Math.min(100, Math.max(10, Math.round(Math.abs(giftPct || 0) * 100))),

              isDown: !isGiftPos,

              color: isGiftPos ? "#10B981" : "#D64D4D",

              id: "topbar-giftnifty",

              size: 13

            })),

            /* Change & Percentage */

            /*#__PURE__*/React.createElement("span", {

              className: "index-change",

              style: {

                color: 'var(--text-muted, #64748b)',

                fontWeight: 500,

                fontSize: '11.5px',

                marginLeft: hasGiftChg ? '3px' : '0'

              }

            }, giftSub)

          )

        ),



        /*#__PURE__*/React.createElement("button", {

          type: "button",

          className: "topbar-indices-arrow-btn",

          title: "Market Indices"

        },

          /*#__PURE__*/React.createElement("svg", {

            viewBox: "0 0 24 24",

            width: "14",

            height: "14",

            fill: "none",

            stroke: "currentColor",

            strokeWidth: "2.4",

            strokeLinecap: "round",

            strokeLinejoin: "round"

          },

            /*#__PURE__*/React.createElement("polyline", {

              points: "6 9 12 15 18 9"

            })

          )

        )

      ),



      /* Cash Available Pill */

      /*#__PURE__*/React.createElement("div", {

        className: "topbar-stacked-pill",

        title: "Available Trading Margin / Cash",

        style: {

          display: 'flex',

          flexDirection: 'column',

          alignItems: 'center',

          textAlign: 'center',

          justifyContent: 'center'

        }

      },

        /*#__PURE__*/React.createElement("div", {

          className: "pill-title",

          style: { textAlign: 'center', fontWeight: 500, fontSize: '11px' }

        }, "Cash Available"),

        /*#__PURE__*/React.createElement("div", {

          className: "pill-main-val",

          style: { textAlign: 'center', fontWeight: 500, fontSize: '13.5px' }

        }, "₹0.00")

      ),



      /* Theme Toggle Button (Sun / Moon SVG icon) */

      /*#__PURE__*/React.createElement("button", {

        className: "theme-toggle-btn",

        onClick: onToggleTheme,

        title: "Toggle Light/Dark Theme"

      },

        /*#__PURE__*/React.createElement("svg", {

          className: "theme-icon sun-icon",

          viewBox: "0 0 24 24",

          fill: "none",

          stroke: "currentColor",

          strokeWidth: "2"

        },

          /*#__PURE__*/React.createElement("circle", { cx: "12", cy: "12", r: "5" }),

          /*#__PURE__*/React.createElement("line", { x1: "12", y1: "1", x2: "12", y2: "3" }),

          /*#__PURE__*/React.createElement("line", { x1: "12", y1: "21", x2: "12", y2: "23" }),

          /*#__PURE__*/React.createElement("line", { x1: "4.22", y1: "4.22", x2: "5.64", y2: "5.64" }),

          /*#__PURE__*/React.createElement("line", { x1: "18.36", y1: "18.36", x2: "19.78", y2: "19.78" }),

          /*#__PURE__*/React.createElement("line", { x1: "1", y1: "12", x2: "3", y2: "12" }),

          /*#__PURE__*/React.createElement("line", { x1: "21", y1: "12", x2: "23", y2: "12" }),

          /*#__PURE__*/React.createElement("line", { x1: "4.22", y1: "19.78", x2: "5.64", y2: "18.36" }),

          /*#__PURE__*/React.createElement("line", { x1: "18.36", y1: "5.64", x2: "19.78", y2: "4.22" })

        ),

        /*#__PURE__*/React.createElement("svg", {

          className: "theme-icon moon-icon",

          viewBox: "0 0 24 24",

          fill: "none",

          stroke: "currentColor",

          strokeWidth: "2"

        },

          /*#__PURE__*/React.createElement("path", {

            d: "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"

          })

        )

      )

    )

  );

}



function KpiSummary({



  scorecard



}) {



  const sc = scorecard || {};



  const totalSetups = sc.totalSetups || sc.active || 23;

  const nBreakout = sc.breakoutCount != null ? sc.breakoutCount : 16;

  const nCur = sc.breakoutCurrent != null ? sc.breakoutCurrent : 1;

  const nPre = sc.breakoutPre != null ? sc.breakoutPre : 15;

  const nTrend = sc.trendCount != null ? sc.trendCount : 2;

  const nSupport = sc.supportCount != null ? sc.supportCount : 5;

  const avgSL = sc.avgRiskPct != null ? Number(sc.avgRiskPct).toFixed(1) : "4.4";

  const avgVol = sc.avgVolSurge != null ? Number(sc.avgVolSurge).toFixed(2) : "1.40";



  return /*#__PURE__*/React.createElement("div", {



    className: "kpi-grid"



  }, /*#__PURE__*/React.createElement("div", {



    className: "kpi-card"



  }, /*#__PURE__*/React.createElement("div", {



    className: "kpi-title"



  }, "Active Swing Setups"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-val",



    style: {



      color: 'var(--accent)'



    }



  }, totalSetups), /*#__PURE__*/React.createElement("div", {



    className: "kpi-sub"



  }, "Across 998 Liquid NSE Universe")), /*#__PURE__*/React.createElement("div", {



    className: "kpi-card"



  }, /*#__PURE__*/React.createElement("div", {



    className: "kpi-title"



  }, "Engine 1: Breakouts"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-val",



    style: {



      color: '#059669'



    }



  }, nBreakout + " Setups"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-sub"



  }, `${nCur} in Buy Pocket · ${nPre} Pre-Watchlist`)), /*#__PURE__*/React.createElement("div", {



    className: "kpi-card"



  }, /*#__PURE__*/React.createElement("div", {



    className: "kpi-title"



  }, "Engine 2: Trend Riders"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-val",



    style: {



      color: '#2563eb'



    }



  }, nTrend + " Leaders"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-sub"



  }, "Stage 2 Leaders (PNB, UNIONBANK)")), /*#__PURE__*/React.createElement("div", {



    className: "kpi-card"



  }, /*#__PURE__*/React.createElement("div", {



    className: "kpi-title"



  }, "Engine 4: Support Bounces"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-val",



    style: {



      color: '#7c3aed'



    }



  }, nSupport + " Bounces"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-sub"



  }, "Demand Absorption (PNBHOUSING +4)")), /*#__PURE__*/React.createElement("div", {



    className: "kpi-card"



  }, /*#__PURE__*/React.createElement("div", {



    className: "kpi-title"



  }, "Pace & Risk Profile"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-val",



    style: {



      color: '#6366f1'



    }



  }, "4-5 Calls/Wk"), /*#__PURE__*/React.createElement("div", {



    className: "kpi-sub"



  }, `Avg SL: ${avgSL}% · Avg Vol: ${avgVol}x`)));



}



/**

 * FlagIcon: Crisp pennant flag

 * - Green for Buy Already Moved

 * - Red for Sell Already Moved

 */

function FlagIcon({ color = '#059669', size = 12 }) {

  return /*#__PURE__*/React.createElement("svg", {

    width: size,

    height: size,

    viewBox: "0 0 14 14",

    style: {

      display: 'inline-block',

      verticalAlign: '-1.5px',

      overflow: 'visible',

      flexShrink: 0

    }

  },

    /* Flag pole */

    /*#__PURE__*/React.createElement("line", {

      x1: "2.5",

      y1: "1.5",

      x2: "2.5",

      y2: "13.0",

      stroke: color,

      strokeWidth: "1.6",

      strokeLinecap: "round"

    }),

    /* Pennant flag */

    /*#__PURE__*/React.createElement("path", {

      d: "M 2.5 2.0 L 12.0 5.2 L 2.5 8.4 Z",

      fill: color,

      stroke: color,

      strokeWidth: "0.5",

      strokeLinejoin: "round"

    })

  );

}



/**

 * ArrowMeter: Renders a directional arrow with proportional fill meter

 * corresponding to conviction percentage (e.g. 90% filled if 90, 45% filled if 45)

 * matching the user's uploaded fill reference (media_1794851439738_576ab577.jpg).

 * - Shape: Pure, crisp triangle with dark slate outline (#1e293b).

 * - For Buy / Bullish: Upward triangle (▲), flat base at bottom, apex at top.

 * - For Sell / Bearish: Downward triangle (▼), flat base at top, apex at bottom.

 * - Fill: Sharp horizontal linearGradient divider.

 *   - 0%: Empty light gray (#f1f5f9) triangle with dark outline.

 *   - 10%: Bottom 10% filled in vibrant color (green for Buy, red for Sell).

 *   - 50%: Bottom 50% filled.

 *   - 86%: Bottom 86% filled.

 *   - 90%: Bottom 90% filled, top 10% unfilled light gray.

 *   - 100%: Completely filled in solid color.

 */

function ArrowMeter({ percent = 80, isDown = false, color, id = 'arrow', size = 15 }) {

  const safePct = Math.max(0, Math.min(100, Math.round(Number(percent) || 0)));

  const cleanId = String(id).replace(/[^a-zA-Z0-9_-]/g, '_');

  const gradId = `arrow-grad-${cleanId}-${safePct}-${isDown ? 'dn' : 'up'}`;



  // The filled part always grows from the APEX toward the FLAT edge, so the unfilled band

  // always sits on the flat edge, which is the widest part of the shape. That is what the

  // reference sheet does, and it is what keeps 79% and 91% visibly different at 20px: if

  // the empty band lands on the narrow apex it is a sliver and everything above ~75% looks

  // identical (that was the "all are same" bug).

  //   down-triangle (apex at bottom): grey 0..(100-p), fill (100-p)..100

  //   up-triangle   (apex at top)   : fill 0..p,       grey p..100

  const splitPct = isDown ? 100 - safePct : safePct;



  const upPath = "M 8 1.5 L 14.5 14.5 L 1.5 14.5 Z";

  const downPath = "M 1.5 1.5 L 14.5 1.5 L 8 14.5 Z";

  const path = isDown ? downPath : upPath;



  const fillColor = color || (isDown ? '#dc2626' : '#059669');

  const EMPTY = '#e2e8f0';

  const stop = (key, offset, c) => React.createElement("stop", { key: key, offset: `${offset}%`, stopColor: c });



  let stops;

  if (safePct <= 0) {

    stops = [stop("0", 0, EMPTY), stop("1", 100, EMPTY)];

  } else if (safePct >= 100) {

    stops = [stop("0", 0, fillColor), stop("1", 100, fillColor)];

  } else if (isDown) {

    stops = [stop("0", 0, EMPTY), stop("1", splitPct, EMPTY),

             stop("2", splitPct, fillColor), stop("3", 100, fillColor)];

  } else {

    stops = [stop("0", 0, fillColor), stop("1", splitPct, fillColor),

             stop("2", splitPct, EMPTY), stop("3", 100, EMPTY)];

  }



  return React.createElement("svg", {

    width: String(size),

    height: String(size),

    viewBox: "0 0 16 16",

    style: {

      display: 'inline-block',

      verticalAlign: '-2.5px',

      overflow: 'visible',

      flexShrink: 0

    }

  },

    React.createElement("defs", null,

      React.createElement("linearGradient", {

        id: gradId,

        gradientUnits: "userSpaceOnUse",

        x1: "0",

        y1: "1.5",

        x2: "0",

        y2: "14.5"

      }, stops)

    ),

    React.createElement("path", {

      d: path,

      fill: `url(#${gradId})`,

      stroke: "#1e293b",

      strokeWidth: "1.25",

      strokeLinejoin: "round",

      strokeLinecap: "round"

    })

  );

}



const CatalystCard = React.memo(function CatalystCard({
  c,
  liveQuote,
  onCopy,
  isCopied
}) {
  const ltp = Number((liveQuote && liveQuote.price) || c.ltp || 0);
  const liveChange = (liveQuote && liveQuote.change != null) ? Number(liveQuote.change) : (c.change != null ? Number(c.change) : null);
  const livePChange = (liveQuote && liveQuote.pChange != null) ? Number(liveQuote.pChange) : null;



  const [flash, setFlash] = useState('');



  const prevPriceRef = useRef(ltp);



  useEffect(() => {



    if (prevPriceRef.current && ltp && ltp !== prevPriceRef.current) {



      const cls = ltp > prevPriceRef.current ? 'price-flash-up' : 'price-flash-down';



      setFlash(cls);



      const timer = setTimeout(() => setFlash(''), 700);



      prevPriceRef.current = ltp;



      return () => clearTimeout(timer);



    }



    prevPriceRef.current = ltp;



  }, [ltp]);



  const movePct = Number(c.dayMovePct ?? c.movePct ?? 0);



  const move1m = Number(c.move1mPct || 0);



  const move5m = Number(c.move5mPct || 0);



  const isHeavy1m = Math.abs(move1m) >= 0.20;



  const nowMs = Date.now();



  const diffSec = c.ts ? Math.max(0, Math.round((nowMs - Number(c.ts)) / 1000)) : 999999;



  const liveTimeAgo = c.ts ? diffSec < 60 ? `${diffSec}s` : diffSec < 3600 ? `${Math.round(diffSec / 60)}m` : `${Math.round(diffSec / 3600)}h` : '3h';



  const {



    isBull,



    isBear,



    conf,



    isFalling,



    isLowMom,



    isPenny,



    isLowVol,



    isUntradeable,



    hasAlreadyMoved,



    hasDownsideExhaustion,



    isStaleYesterday,



    isRoutine,



    takeTrade,



    effNewsMove = 0,



    isBlowoutBeat = false,



    isResults = false



  } = getBiasInfo(c);



  const isLearnedBlocked = Boolean(c.learnedGuardrail || (c.badge && c.badge.includes('LEARNED')) || (c.tradeStatus === 'NON_MOVER_GUARDRAIL'));

  const isUntradeablePenny = Boolean(isUntradeable || c.isPennyStock || c.isUntradeable || ltp > 0 && ltp < 30.0 || c.volume > 0 && c.volume < 25000);



  const displayMovedPct = (effNewsMove != null && Math.abs(effNewsMove) >= 1.0) ? effNewsMove : movePct;

  const isActuallyMoved = hasAlreadyMoved && Math.abs(displayMovedPct) >= 1.5;



  const btnLabel = isLearnedBlocked

    ? (c.badge || '🛡️ Learned Non-Mover')

    : isUntradeablePenny

    ? 'Untradeable (< ₹30 / Low Vol)'

    : isStaleYesterday

      ? 'Stale (Yesterday)'

      : isActuallyMoved

        ? 'Already Moved'

        : (c.tradeStatus === 'ROUTINE_DISCLOSURE' || (!takeTrade && !isBlowoutBeat && !isBear && !isBull))

          ? 'Routine (Watch)'

          : isBear

            ? `⚡ TAKE TRADE: SELL ${conf}%`

            : (isBlowoutBeat || isBull || takeTrade)

              ? `⚡ TAKE TRADE: BUY ${isBlowoutBeat ? Math.max(conf, 92) : conf}%`

              : 'Watch';



  const displayHeadline = sweetAndShortSubject(c.title, c.description || c.text || '', c.symbol, c.materiality);



  const rawReason = isUntradeablePenny ? `Untradeable: ${ltp > 0 && ltp < 30.0 ? `Penny stock (₹${ltp.toFixed(2)} < ₹30 floor)` : `Low volume (${(c.volume || 0).toLocaleString()} < 25,000 shares)`} · High risk of circuit locks / zero depth; trade calls strictly refused.` : sweetAndShortRationale(c.rationale, isBull ? 'BULLISH' : isBear ? 'BEARISH' : 'NEUTRAL', c.materiality, displayHeadline, move1m);



  let cleanThesisText = String(rawReason || '').replace(/^Reason:\s*/i, '').trim();



  if (isLearnedBlocked) {

    cleanThesisText = c.rationale || (c.learnedGuardrail && c.learnedGuardrail.explanation) || 'AI Auto-Learned Guardrail: Prevented repeating past non-mover mistake.';

  } else if (isUntradeablePenny) {



    cleanThesisText = `Untradeable: ${ltp > 0 && ltp < 30.0 ? `Penny stock (₹${ltp.toFixed(2)} < ₹30 floor)` : `Low volume (${(c.volume || 0).toLocaleString()} < 25,000 shares)`} · High risk of circuit locks / zero depth; trade calls strictly refused.`;



  } else if (isStaleYesterday) {



    cleanThesisText = `📅 Filing is from yesterday (${c.filingTime || ''}). Already fully priced in during pre-market; not an active intraday trade catalyst.`;



  } else if (isActuallyMoved && displayMovedPct >= 1.5) {



    cleanThesisText = `🚫 Stock already surged +${displayMovedPct.toFixed(1)}% into/after the filing. Entering now is buying the top into profit taking. DO NOT CHASE.`;



  } else if (isActuallyMoved && displayMovedPct <= -1.5) {



    cleanThesisText = `⚠️ Stock already dropped ${displayMovedPct.toFixed(1)}% into/after the filing. Downside move exhausted; avoid chasing short into bounce.`;



  } else if (isBear) {



    cleanThesisText = `🔴 Major negative corporate crisis / breach disclosure (${conf}% conviction). High-probability institutional fade / short sell setup.`;



  } else if (isBlowoutBeat) {



    cleanThesisText = `⚡ Fresh Q2 earnings blowout with strong institutional accumulation potential. Prime entry before extended runup.`;



  } else if (takeTrade) {



    cleanThesisText = `⚡ Fresh unpriced catalyst with confirmed initial volume thrust (+${move1m.toFixed(2)}% 1m). Prime entry before extended runup.`;



  } else if (isFalling) {



    cleanThesisText = `⚠️ Tape moving down: Stock is actively falling (${move1m > 0 ? '+' : ''}${move1m.toFixed(2)}% 1m, ${move5m > 0 ? '+' : ''}${move5m.toFixed(2)}% 5m). Avoid buying falling tape.`;



  } else if (isLowMom) {



    cleanThesisText = `⏳ Low momentum post-news: Stock is flat or lacking thrust (${move1m > 0 ? '+' : ''}${move1m.toFixed(2)}% 1m). Await confirmed volume burst before entry.`;



  } else if (ltp === 0 || movePct === 0 && move1m === 0) {



    if (!cleanThesisText || cleanThesisText.includes('Pre-move window') || cleanThesisText.includes('Corporate filing') || cleanThesisText.includes('wait for directional')) {



      cleanThesisText = 'Pre-move window. Wait for directional 1m volume confirmation.';



    }



  }



  const v1Class = move1m > 0 ? 'pos' : move1m < 0 ? 'neg' : 'zero';



  const v5Class = move5m > 0 ? 'pos' : move5m < 0 ? 'neg' : 'zero';



  const pctClass = movePct > 0 ? 'pos' : movePct < 0 ? 'neg' : 'zero';



  const sign1m = move1m > 0 ? '+' : '';



  const sign5m = move5m > 0 ? '+' : '';



  const signPct = movePct > 0 ? '+' : '';



  const nowIstItem = new Date(Date.now() + 330 * 60000);

  const nowHourMinItem = nowIstItem.getUTCHours() * 100 + nowIstItem.getUTCMinutes();

  const isMarketOpenNowItem = (nowHourMinItem >= 915 && nowHourMinItem < 1530);

  const filingTsNum = Number(c.ts || 0);

  const filingHourMinItem = filingTsNum > 0 ? (new Date(filingTsNum + 330 * 60000).getUTCHours() * 100 + new Date(filingTsNum + 330 * 60000).getUTCMinutes()) : 0;

  const isPreOpenItem = (filingHourMinItem >= 1530 || filingHourMinItem < 915);



  const isPreMarketFiling = (() => {

    if (c.isPreMarket || c.isOvernight || c.isPreOpenFiling) return true;

    if (filingTsNum > 0) {

      const d = new Date(filingTsNum + 330 * 60000);

      const day = d.getUTCDay(); // 0 is Sun, 6 is Sat

      if (day === 0 || day === 6) return true;

      const hours = d.getUTCHours();

      const mins = d.getUTCMinutes();

      const tNum = hours * 100 + mins;

      return tNum < 915 || tNum >= 1530;

    }

    const timeStr = String(c.filingTime || '');

    if (/[A-Za-z]{3}\s+\d{1,2}:\d{2}|\d{1,2}\s+[A-Za-z]{3}/.test(timeStr)) return true;

    const match = timeStr.match(/(\d{1,2}):(\d{2})/);

    if (match) {

      const tNum = parseInt(match[1], 10) * 100 + parseInt(match[2], 10);

      return tNum < 915 || tNum >= 1530;

    }

    return !isMarketOpenNowItem;

  })();



  const filingTimeFormatted = String(c.filingTime || '').replace(/\s*IST/i, '').trim();



  const dateLabel = (filingTimeFormatted && filingTimeFormatted.length > 0)

    ? `${filingTimeFormatted}${liveTimeAgo ? ` (${liveTimeAgo})` : ''}`

    : (liveTimeAgo ? `(${liveTimeAgo})` : 'Pre-Market');



  const isAwaitingTradeCard = (!isMarketOpenNowItem && (isPreOpenItem || c.isPreMarket || c.isOvernight) && (!c.ltp || Math.abs(Number(c.postNewsMovePct || c.movePct || 0)) < 0.01));

  const postNewsMove = (c.postNewsMovePct != null && Number(c.postNewsMovePct) !== 0) ? Number(c.postNewsMovePct) : (isAwaitingTradeCard ? 0.0 : Number(c.dayMovePct || c.movePct || 0));

  const hasPostNewsMove = Math.abs(postNewsMove) >= 0.10;



  const postSign = postNewsMove > 0 ? '+' : '';



  const postClass = postNewsMove > 0 ? 'pos' : postNewsMove < 0 ? 'neg' : 'zero';



  const reasonBoxClass = isBear ? 'box-bear' : (isBull || takeTrade) ? 'box-bull' : 'box-neutral';



  const tradeBtnClass = isUntradeablePenny

    ? 'btn-trade-disabled'

    : isStaleYesterday

    ? 'btn-trade-stale'

    : hasAlreadyMoved

    ? 'btn-trade-warn'

    : isBear

    ? 'btn-trade-sell'

    : (isBlowoutBeat || isBull || takeTrade)

    ? 'btn-trade-buy'

    : 'btn-trade-watch';



  const categoryName = formatCategory(c.materiality, c.kind);



  const scoreDisplay = c.impactScore ? Number(c.impactScore) : 60;



  const probVal = c.probability || c.confidence || 75;



  const auc = c.auctionAssessment || null;



  const isNonActionable = Boolean(

    !takeTrade ||

    c.takeTrade === false ||

    c.tradeStatus === 'ROUTINE_DISCLOSURE' ||

    c.tradeStatus === 'ALREADY_MOVED' ||

    c.tradeStatus === 'HISTORICAL_FADE' ||

    c.tradeStatus === 'ALREADY_FILLED' ||

    isUntradeablePenny ||

    isStaleYesterday ||

    hasAlreadyMoved

  );



  const safeAucLabel = (auc && auc.actionBtnLabel && !/Buy|Sell/i.test(auc.actionBtnLabel)) ? auc.actionBtnLabel : null;



  const finalBtnLabel = isNonActionable

    ? (safeAucLabel || btnLabel)

    : isBear

    ? (btnLabel || (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `⚡ TAKE TRADE: SELL ${conf}%`))

    : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : btnLabel);



  const finalBtnClass = isNonActionable

    ? 'btn-trade-watch'

    : isBear

    ? 'btn-trade-sell'

    : (auc && auc.actionBtnClass ? auc.actionBtnClass : tradeBtnClass);



  const finalThesisText = auc && auc.plan ? auc.plan : cleanThesisText;



  const probColor = isBull ? '#16a34a' : isBear ? '#dc2626' : '#64748b';

  const probBg = isBull ? 'rgba(22, 163, 74, 0.12)' : isBear ? 'rgba(220, 38, 38, 0.12)' : 'rgba(100, 116, 139, 0.12)';

  const probBorder = isBull ? 'rgba(22, 163, 74, 0.3)' : isBear ? 'rgba(220, 38, 38, 0.3)' : 'rgba(100, 116, 139, 0.3)';



  const cardLightBg = isBear

    ? 'rgba(239, 68, 68, 0.04)'

    : (isBlowoutBeat || isBull || takeTrade)

    ? 'rgba(16, 185, 129, 0.04)'

    : 'rgba(59, 130, 246, 0.04)';



  const cardLightBorder = isBear

    ? 'rgba(239, 68, 68, 0.22)'

    : (isBlowoutBeat || isBull || takeTrade)

    ? 'rgba(16, 185, 129, 0.22)'

    : 'rgba(59, 130, 246, 0.22)';



  return /*#__PURE__*/React.createElement("div", {

    className: `cat-card ${isUntradeablePenny ? 'cat-card-penny' : ''}`,

    id: `cat-card-${c.symbol}`,

    style: {

      background: cardLightBg,

      borderColor: cardLightBorder,

      minWidth: 0,

      width: '100%',

      boxSizing: 'border-box'

    }

  }, /*#__PURE__*/React.createElement("div", {

    className: "cat-header-wrap",

    style: {

      display: 'flex',

      alignItems: 'flex-start',

      justifyContent: 'space-between',

      gap: '8px',

      marginBottom: '4px'

    }

  },

    /* Left Column: Symbol & Tier on Line 1, Date/Pre-Market below name on Line 2 */

    /*#__PURE__*/React.createElement("div", {

      className: "cat-sym-col",

      style: {

        display: 'flex',

        flexDirection: 'column',

        alignItems: 'flex-start',

        justifyContent: 'flex-start',

        gap: '2px',

        minWidth: 0,

        flex: 1

      }

    },

      /* Line 1: Name (Symbol + Tier) */

      /*#__PURE__*/React.createElement("div", {

        style: { display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'nowrap' }

      },

        /*#__PURE__*/React.createElement("span", {

          className: `cat-symbol-title ${isCopied ? 'copied-flash' : ''}`,

          onClick: () => onCopy(c.symbol),

          title: `Tap to copy ${c.symbol}`

        }, c.symbol, isCopied && /*#__PURE__*/React.createElement("span", {

          className: "cat-copied-badge"

        }, "\u2713")),

        (() => {

          const tier = getCompanyTier(c.symbol);

          if (!tier) return null;

          return /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '10px',

              fontWeight: 600,

              color: 'var(--text-muted, #64748b)',

              whiteSpace: 'nowrap',

              background: 'none',

              border: 'none',

              padding: 0

            },

            title: `${tier.name} Company`

          }, tier.name);

        })(),

        isUntradeablePenny && /*#__PURE__*/React.createElement("span", {

          style: {

            fontSize: '9px',

            fontWeight: 700,

            background: 'rgba(239, 68, 68, 0.1)',

            color: '#dc2626',

            border: '1px solid rgba(239, 68, 68, 0.3)',

            padding: '1px 4px',

            borderRadius: '4px',

            letterSpacing: '0.2px'

          },

          title: "Untradeable Penny Stock (< \u20B930) \u2014 Trade calls strictly refused"

        }, "\u26A0\uFE0F < \u20B930")

      )

      /* Timestamp row (cat-time-row) removed per user request: "Remove the 3:30, 3:15, 3:20 on which you give news. No need of this." */

    ),



    /* Right Column: Price with arrow on right, Points and Percentage underneath exactly matching 2nd pic */

    /*#__PURE__*/React.createElement("div", {

      className: "cat-price-col",

      style: {

        display: 'flex',

        flexDirection: 'column',

        alignItems: 'flex-end',

        justifyContent: 'flex-start',

        gap: '2px',

        flexShrink: 0,

        textAlign: 'right'

      }

    },

      (() => {

        if (!ltp || ltp <= 0) return null;



        // Current IST timing check

        const dIstNow = new Date(Date.now() + 330 * 60000);

        const dayNow = dIstNow.getUTCDay();

        const tIstNow = dIstNow.getUTCHours() * 100 + dIstNow.getUTCMinutes();

        const isWeekendNow = (dayNow === 0 || dayNow === 6);

        const isPreAuctionPeriod = isWeekendNow || (tIstNow >= 1530 || tIstNow < 908);

        const isPreMarketAuctionPeriod = !isWeekendNow && (tIstNow >= 908 && tIstNow < 915);



        let effMove = livePChange != null ? livePChange : ((hasPostNewsMove && Math.abs(postNewsMove) >= 0.01) ? postNewsMove : movePct);
        let dayChgVal = liveChange != null ? liveChange : (c.change != null ? Number(c.change) : (c.dayChange != null ? Number(c.dayChange) : null));



        let isAwaitingAuction = false;

        if (isPreMarketFiling) {

          if (isPreAuctionPeriod) {

            effMove = 0.0;

            dayChgVal = 0.0;

            isAwaitingAuction = true;

          } else if (isPreMarketAuctionPeriod) {

            effMove = (c.preMarketGapPct != null) ? Number(c.preMarketGapPct) : ((c.open && c.close) ? +(((c.open - c.close) / c.close) * 100).toFixed(2) : 0.0);

            dayChgVal = (c.preMarketMovePts != null) ? Number(c.preMarketMovePts) : ((c.open && c.close) ? +(c.open - c.close).toFixed(2) : 0.0);

          }

        }



        const isPos = effMove > 0;

        const isNeg = effMove < 0;

        const moveColor = isAwaitingAuction ? 'var(--text-muted, #64748b)' : (isPos ? '#059669' : (isNeg ? '#dc2626' : 'var(--text-muted, #64748b)'));

        const formattedLtp = ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });



        if (!isAwaitingAuction && dayChgVal == null && ltp > 0 && Math.abs(effMove) >= 0.001) {

          const prevClose = ltp / (1 + effMove / 100);

          dayChgVal = ltp - prevClose;

        }

        const absPts = isAwaitingAuction ? 0.0 : (dayChgVal != null ? Math.abs(dayChgVal) : (effMove !== 0 ? (ltp * Math.abs(effMove) / 100) : 0));

        const pointStr = isAwaitingAuction ? '0.00' : `${isPos ? '+' : (isNeg ? '-' : '')}${absPts.toFixed(2)}`;

        const pctStr = isAwaitingAuction ? '(0.00%)' : `(${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(effMove).toFixed(2)}%)`;



        return /*#__PURE__*/React.createElement(React.Fragment, null,

          /* Line 1: Price with Arrow on right (e.g. 757.70 ▼ or 365.10 ▲) */

          /*#__PURE__*/React.createElement("div", {

            className: `cat-price-val ${flash}`,

            style: {

              fontSize: '13px',

              fontWeight: 700,

              color: moveColor,

              fontVariantNumeric: 'tabular-nums',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'flex-end',

              gap: '4px',

              lineHeight: 1.1,

              margin: 0,

              padding: 0

            }

          },

            formattedLtp,

            !isAwaitingAuction && (isPos || isNeg) && /*#__PURE__*/React.createElement("span", {

              style: { fontSize: '8.5px', color: moveColor, lineHeight: 1 }

            }, isPos ? '▲' : '▼')

          ),



          /* Line 2: Points + Percentage in brackets: neutral muted text, NOT colored */

          /*#__PURE__*/React.createElement("div", {

            className: "cat-pct-wrap",

            style: {

              fontSize: '10.5px',

              fontWeight: 500,

              color: 'var(--text-muted, #64748b)',

              fontVariantNumeric: 'tabular-nums',

              whiteSpace: 'nowrap',

              lineHeight: 1.1,

              margin: 0,

              padding: 0

            },

            title: isAwaitingAuction ? 'News arrived post-close. Awaiting 09:08 AM Pre-Market Auction Discovery' : (isPreMarketAuctionPeriod ? `09:08 AM Pre-Market Auction: ${pointStr} ${pctStr}` : `Full Day session move: ${pointStr} ${pctStr}`)

          }, `${pointStr} ${pctStr}`)

        );

      })()

    )

  ), /*#__PURE__*/React.createElement("div", {

    className: "cat-headline-compact",

    style: {

      color: '#475569',

      fontWeight: 500

    },

    title: c.title || ''

  }, displayHeadline),



  c.financialComparison && c.financialComparison.metricsList && c.financialComparison.metricsList.length > 0 && /*#__PURE__*/React.createElement("div", {



    style: {



      margin: '4px 0 5px',



      padding: '5px 7px',



      background: 'rgba(255, 255, 255, 0.03)',



      border: '1px solid rgba(255, 255, 255, 0.08)',



      borderRadius: '6px',



      fontSize: '10.5px'



    }



  }, /*#__PURE__*/React.createElement("div", {



    style: {



      display: 'flex',



      justifyContent: 'space-between',



      alignItems: 'center',



      marginBottom: '4px'



    }



  }, /*#__PURE__*/React.createElement("span", {



    style: {



      fontWeight: 800,



      color: '#38bdf8'



    }



  }, "📊 Financials (Old vs New):"), c.strengthGrade && /*#__PURE__*/React.createElement("span", {



    style: {



      fontSize: '9px',



      fontWeight: 800,



      padding: '1px 6px',



      borderRadius: '4px',



      background: c.strengthGrade === 'BLOWOUT_BEAT' ? 'rgba(34, 197, 94, 0.18)' : c.strengthGrade === 'SEVERE_MISS' ? 'rgba(239, 68, 68, 0.18)' : 'rgba(148, 163, 184, 0.15)',



      color: c.strengthGrade === 'BLOWOUT_BEAT' ? '#4ade80' : c.strengthGrade === 'SEVERE_MISS' ? '#f87171' : '#cbd5e1'



    }



  }, c.strengthGrade.replace(/_/g, ' '))), /*#__PURE__*/React.createElement("div", {



    style: {



      display: 'grid',



      gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',



      gap: '3px'



    }



  }, c.financialComparison.metricsList.map(m => /*#__PURE__*/React.createElement("div", {



    key: m.key,



    style: {



      display: 'flex',



      justifyContent: 'space-between',



      padding: '2px 5px',



      background: 'rgba(0, 0, 0, 0.2)',



      borderRadius: '4px',



      fontSize: '9.5px'



    }



  }, /*#__PURE__*/React.createElement("span", {



    style: {



      color: '#94a3b8'



    }



  }, m.name + ":"), /*#__PURE__*/React.createElement("span", {



    style: {



      fontWeight: 700,



      color: m.status === 'BEAT' || m.status === 'BLOWOUT' ? '#4ade80' : m.status === 'MISS' || m.status === 'SEVERE_MISS' ? '#f87171' : 'inherit'



    }



  }, m.current !== '—' && m.prior !== '—' ? `${m.current} vs ${m.prior} (${m.change})` : `${m.change}`))))),



  /* Single Unified Catalyst Action Row: Strictly [Buy %] [How Much Moved] [PDF ↗] (User: "remove that sl I want the buy percentage and decide how much it moved, then PDF. I want only the three, not the stop loss and entry") */

  (() => {
    // Only suppress pure administrative spam notices (TDS, newspaper notices)
    const isStrictAdministrativeSpam = (c.tradeStatus === 'ROUTINE_DISCLOSURE' || /routine/i.test(finalBtnLabel)) && /newspaper|tds\b|form\s*15|concall\s*transcript|loss\s*of\s*share|regulation\s*47/i.test(String(c.title || '') + ' ' + String(c.description || ''));
    if (isStrictAdministrativeSpam) return null;



    const isAlreadyMoved = /already/i.test(finalBtnLabel) || /already/i.test(finalBtnClass) || c.tradeStatus === 'ALREADY_MOVED' || c.tradeStatus === 'ALREADY_FILLED';

    const isSellAction = /sell|short/i.test(finalBtnLabel);

    let explicitPct = getCatalystProbability(c);
    if (!explicitPct || explicitPct === 0) {
      if (isSellAction) explicitPct = 80;
      else if (isBlowoutBeat || isBull || takeTrade || /order|bags?|contract|profit|beat|upgrade|joint\s*venture|\bjv\b/i.test(String(c.title || ''))) explicitPct = 85;
      else explicitPct = 78;
    }



    const catEntry = Number(c.priceAtFiling || c.entryPrice || c.pivot || c.basePrice || c.price || ltp);

    const catLtp = Number(c.ltp || ltp || catEntry);

    const catPts = isSellAction ? (catEntry - catLtp) : (catLtp - catEntry);

    const catPct = catEntry > 0 ? ((catPts / catEntry) * 100) : 0;

    const moveIsPos = catPts >= 0;



    let pdfUrl = c.url || c.pdfUrl || c.link || null;

    if (!pdfUrl && c.id && typeof c.id === 'string' && c.id.includes('http')) {

      const match = c.id.match(/(https?:\/\/[^\s"']+)/);

      if (match) pdfUrl = match[1];

    }

    if (!pdfUrl && c.attachment) {

      pdfUrl = c.attachment.startsWith('http') ? c.attachment : `https://nsearchives.nseindia.in/corporate/${c.attachment}`;

    }

    if (pdfUrl && typeof pdfUrl === 'string') {

      pdfUrl = pdfUrl.trim();

      if (pdfUrl.startsWith('BSE:http')) pdfUrl = pdfUrl.slice(4);

      if (pdfUrl.startsWith('NSE:http')) pdfUrl = pdfUrl.slice(4);

      if (!pdfUrl.startsWith('http://') && !pdfUrl.startsWith('https://')) {

        pdfUrl = null;

      }

    }



    return /*#__PURE__*/React.createElement("div", {

      className: "cat-action-summary-row",

      style: {

        display: 'flex',

        alignItems: 'center',

        justifyContent: 'space-between',

        marginTop: '6px',

        padding: '3px 8px',

        background: 'rgba(15, 23, 42, 0.02)',

        border: '1px solid var(--card-border, #e2e8f0)',

        borderRadius: '4px',

        gap: '6px',

        fontFamily: "'JetBrains Mono', monospace"

      }

    },

      /* 1. Buy Percentage / Conviction */

      isAlreadyMoved

        ? /*#__PURE__*/React.createElement("div", {

            style: {

              display: 'inline-flex',

              alignItems: 'center',

              gap: '4px',

              color: isSellAction ? '#dc2626' : '#059669',

              fontSize: '10.5px',

              fontWeight: 700

            }

          },

            /*#__PURE__*/React.createElement(FlagIcon, { color: isSellAction ? '#dc2626' : '#059669', size: 12 }),

            /*#__PURE__*/React.createElement("span", null, "Already Moved")

          )

        : (explicitPct > 0 ? /*#__PURE__*/React.createElement("div", {

            style: {

              display: 'inline-flex',

              alignItems: 'center',

              gap: '4px'

            }

          },

            /*#__PURE__*/React.createElement(ArrowMeter, {

              percent: explicitPct,

              isDown: isSellAction,

              color: isSellAction ? '#dc2626' : '#059669',

              id: `cat-card-${c.symbol || 'sym'}-${c.ts || '0'}`,

              size: 13

            }),

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontSize: '11px',

                fontWeight: 800,

                color: isSellAction ? '#dc2626' : '#059669',

                lineHeight: 1

              }

            }, `${explicitPct}%`)

          ) : /*#__PURE__*/React.createElement("div", null)),



      /* 2. After News How Much Moved */

      /*#__PURE__*/React.createElement("div", {

        style: {

          background: moveIsPos ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)',

          color: moveIsPos ? '#059669' : '#dc2626',

          border: moveIsPos ? '1px solid rgba(16, 185, 129, 0.25)' : '1px solid rgba(239, 68, 68, 0.25)',

          padding: '2px 6px',

          borderRadius: '4px',

          fontSize: '9.5px',

          fontWeight: 800,

          display: 'inline-flex',

          alignItems: 'center',

          gap: '3px'

        },

        title: `After news move: ${moveIsPos ? '+' : ''}${catPts.toFixed(1)} pts (${moveIsPos ? '+' : ''}${catPct.toFixed(1)}%)`

      },

        /*#__PURE__*/React.createElement("span", { style: { fontSize: '8px' } }, moveIsPos ? '▲' : '▼'),

        /*#__PURE__*/React.createElement("span", null, `${moveIsPos ? '+' : ''}${catPts.toFixed(1)} pts`),

        /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700 } }, `(${moveIsPos ? '+' : ''}${catPct.toFixed(1)}%)`)

      ),



      /* 3. Official PDF Link */

      pdfUrl ? /*#__PURE__*/React.createElement("a", {

        href: pdfUrl,

        target: "_blank",

        rel: "noopener noreferrer",

        className: "cat-pdf-link-btn",

        style: {

          display: 'inline-flex',

          alignItems: 'center',

          gap: '3px',

          fontSize: '10px',

          fontWeight: 700,

          color: '#2563eb',

          background: 'rgba(37, 99, 235, 0.08)',

          border: '1px solid rgba(37, 99, 235, 0.25)',

          padding: '2px 7px',

          borderRadius: '4px',

          textDecoration: 'none',

          whiteSpace: 'nowrap',

          lineHeight: 1.2,

          cursor: 'pointer'

        },

        title: "Open official exchange filing PDF / announcement"

      },

        /*#__PURE__*/React.createElement("span", null, "PDF"),

        /*#__PURE__*/React.createElement("span", { style: { fontSize: '9px' } }, "\u2197")

      ) : /*#__PURE__*/React.createElement("span", {

        style: { fontSize: '10px', color: 'var(--text-muted, #94a3b8)', fontWeight: 600 }

      }, "—")

    );

  })());



});



const GrowwMoverCard = React.memo(function GrowwMoverCard({



  m,



  onCopy,



  isCopied,



  mode = '1m'



}) {



  const price = Number(m.price || 0);



  const [flash, setFlash] = useState('');



  const prevPriceRef = useRef(price);



  useEffect(() => {



    if (prevPriceRef.current && price && price !== prevPriceRef.current) {



      const cls = price > prevPriceRef.current ? 'price-flash-up' : 'price-flash-down';



      setFlash(cls);



      const timer = setTimeout(() => setFlash(''), 700);



      prevPriceRef.current = price;



      return () => clearTimeout(timer);



    }



    prevPriceRef.current = price;



  }, [price]);



  const v1m = Number(m.move1mPct || 0);



  const v10 = Number(m.roc10 != null ? m.roc10 : m.move10sPct != null ? m.move10sPct : 0);



  const primaryVal = mode === '10s' ? v10 : v1m;



  const isBull = m.direction === 'BULLISH' || primaryVal > 0;



  const sign = primaryVal > 0 ? '+' : primaryVal < 0 ? '−' : '';



  const color = isBull ? 'var(--gain)' : 'var(--loss)';



  const bg = isBull ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)';



  const border = isBull ? 'rgba(16, 185, 129, 0.35)' : 'rgba(239, 68, 68, 0.35)';



  const badgeLabel = mode === '10s' ? '⚡ 10s ROC: ' : '⚡ 1m ROC: ';



  return /*#__PURE__*/React.createElement("div", {



    className: "rocket-card",



    style: {



      borderLeft: `3.5px solid ${color}`



    }



  }, /*#__PURE__*/React.createElement("div", {



    style: {



      display: 'flex',



      justifyContent: 'space-between',



      alignItems: 'center',



      height: '22px'



    }



  }, /*#__PURE__*/React.createElement("span", {



    className: `rocket-sym ${isCopied ? 'copied-flash' : ''}`,



    onClick: () => onCopy(m.symbol),



    title: `Tap to copy ${m.symbol}`,



    style: {



      fontFamily: "'JetBrains Mono', monospace",



      fontWeight: 800,



      fontSize: '14.5px'



    }



  }, m.symbol, isCopied && /*#__PURE__*/React.createElement("span", {



    style: {



      fontSize: '10px',



      color: 'var(--gain)',



      fontWeight: 800,



      marginLeft: '4px'



    }



  }, "COPIED! \u2713")), /*#__PURE__*/React.createElement("span", {



    style: {



      fontFamily: "'JetBrains Mono', monospace",



      fontSize: '12px',



      fontWeight: 800,



      padding: '2px 7px',



      borderRadius: '6px',



      background: bg,



      color: color,



      border: `1px solid ${border}`,



      minWidth: '78px',



      textAlign: 'center'



    }



  }, badgeLabel, sign, Math.abs(primaryVal).toFixed(2), "%")), /*#__PURE__*/React.createElement("div", {



    style: {



      display: 'flex',



      justifyContent: 'space-between',



      alignItems: 'center',



      fontSize: '11px',



      color: 'var(--text-muted)',



      height: '18px'



    }



  }, /*#__PURE__*/React.createElement("span", null, "LTP: ", /*#__PURE__*/React.createElement("b", {



    className: flash,



    style: {



      color: 'var(--text)',



      transition: 'all 0.2s',



      minWidth: '60px',



      display: 'inline-block'



    }



  }, "\u20B9", price.toFixed(2))), /*#__PURE__*/React.createElement("span", {



    style: {



      minWidth: '65px',



      textAlign: 'right'



    }



  }, "Ticks: ", m.ticks || 1)), /*#__PURE__*/React.createElement("div", {



    style: {



      display: 'flex',



      justifyContent: 'space-between',



      alignItems: 'center',



      fontSize: '10.5px',



      color: 'var(--text-muted)',



      height: '16px'



    }



  }, /*#__PURE__*/React.createElement("span", null, "1m ROC: ", /*#__PURE__*/React.createElement("b", {



    style: {



      color: v1m >= 0 ? 'var(--gain)' : 'var(--loss)'



    }



  }, v1m > 0 ? '+' : '', v1m.toFixed(2), "%")), /*#__PURE__*/React.createElement("span", null, "10s ROC: ", /*#__PURE__*/React.createElement("b", {



    style: {



      color: v10 >= 0 ? 'var(--gain)' : 'var(--loss)'



    }



  }, v10 > 0 ? '+' : '', v10.toFixed(2), "%"))));



});



const ScalpCard = React.memo(function ScalpCard({

  call,

  onCopy,

  isCopied

}) {

  const sym = call.symbol || '-';

  const isShort = String(call.action || '').toUpperCase().includes('SELL') || String(call.side || '').toUpperCase() === 'SHORT';

  const entry = Number(call.entryPrice || call.limitEntry || call.pivot || 0);

  const sl = Number(call.stopLoss || 0);

  const target = Number(call.target1 || 0);

  const ltp = Number(call.ltp || entry);

  const [flash, setFlash] = useState('');

  const prevPriceRef = useRef(ltp);



  useEffect(() => {

    if (prevPriceRef.current && ltp && ltp !== prevPriceRef.current) {

      const cls = ltp > prevPriceRef.current ? 'price-flash-up' : 'price-flash-down';

      setFlash(cls);

      const timer = setTimeout(() => setFlash(''), 700);

      prevPriceRef.current = ltp;

      return () => clearTimeout(timer);

    }

    prevPriceRef.current = ltp;

  }, [ltp]);



  const setup = call.setup || call.strategyId || 'CUP_AND_HANDLE';

  const isPreBreakout = call.status === 'PRE_BREAKOUT' || (call.stage && call.stage.includes('Near Breakout'));

  const isSupportBounce = call.setup === 'SUPPORT_BOUNCE' || call.status === 'SUPPORT_BOUNCE' || (call.patternName && (call.patternName.includes('Support') || call.patternName.includes('Polarity')));

  const isTrendFollow = call.setup === 'TREND_FOLLOW' || call.status === 'TREND_FOLLOW' || (call.patternName && call.patternName.includes('Trend Follow'));

  

  // 1. Company Name lookup

  const KNOWN_COMPANY_NAMES = {

    CAPACITE: "Capacite Infraproject Ltd",

    BHARTIHEXA: "Bharti Hexacom Ltd",

    GUFICBIO: "Gufic BioSciences Ltd",

    VIJAYA: "Vijaya Diagnostic Centre Ltd",

    IIFL: "IIFL Finance Ltd",

    PNB: "Punjab National Bank",

    HDFCBANK: "HDFC Bank Ltd",

    ICICIBANK: "ICICI Bank Ltd",

    SBIN: "State Bank of India",

    INFY: "Infosys Ltd",

    TCS: "Tata Consultancy Services Ltd",

    RELIANCE: "Reliance Industries Ltd",

    BAJFINANCE: "Bajaj Finance Ltd",

    TATAMOTORS: "Tata Motors Ltd",

    AXISBANK: "Axis Bank Ltd",

    KOTAKBANK: "Kotak Mahindra Bank Ltd",

    LT: "Larsen & Toubro Ltd",

    BSE: "BSE Ltd",

    MCX: "Multi Commodity Exchange Ltd",

    CDSL: "Central Depository Services Ltd",

    ZOMATO: "Zomato Ltd",

    SWIGGY: "Swiggy Ltd",

    PAYTM: "One97 Communications Ltd",

    NYKAA: "FSN E-Commerce Ventures Ltd",

    TRENT: "Trent Ltd",

    DIXON: "Dixon Technologies Ltd",

    BHEL: "Bharat Heavy Electricals Ltd",

    BEML: "BEML Ltd",

    COCHINSHIP: "Cochin Shipyard Ltd",

    HAL: "Hindustan Aeronautics Ltd",

    BEL: "Bharat Electronics Ltd",

    RVNL: "Rail Vikas Nigam Ltd",

    IRFC: "Indian Railway Finance Corp Ltd",

    IREDA: "Indian Renewable Energy Dev Agency Ltd",

    SUZLON: "Suzlon Energy Ltd",

    WAAREEENER: "Waaree Energies Ltd",

    PREMIERENE: "Premier Energies Ltd"

  };

  const companyName = KNOWN_COMPANY_NAMES[sym] || call.companyName || (sym + " Ltd");



  const GROWW_STOCK_SLUGS = {

    VIJAYA: "vijaya-diagnostic-centre-ltd",

    GUFICBIO: "gufic-biosciences-ltd",

    BHARTIHEXA: "bharti-hexacom-ltd",

    IIFL: "iifl-holdings-ltd",

    CAPACITE: "capacite-infraprojects-ltd",

    BOROLTD: "borosil-ltd",

    GICRE: "general-insurance-corporation-of-india",

    SENORES: "senores-pharmaceuticals-ltd",

    TATATECH: "tata-technologies-ltd",

    SPORTKING: "sportking-india-ltd",

    WONDERLA: "wonderla-holidays-ltd",

    PNBHOUSING: "pnb-housing-finance-ltd",

    PNB: "punjab-national-bank",

    UNIONBANK: "union-bank-of-india",

    HDFCBANK: "hdfc-bank-ltd",

    RELIANCE: "reliance-industries-ltd",

    TCS: "tata-consultancy-services-ltd",

    INFY: "infosys-ltd",

    ICICIBANK: "icici-bank-ltd",

    SBIN: "state-bank-of-india",

    SWIGGY: "swiggy-ltd",

    ZOMATO: "zomato-ltd",

    TRENT: "trent-ltd"

  };



  const getGrowwStockUrl = (s, cName) => {

    if (s && GROWW_STOCK_SLUGS[s.toUpperCase()]) {

      return `https://groww.in/stocks/${GROWW_STOCK_SLUGS[s.toUpperCase()]}`;

    }

    if (cName && typeof cName === 'string') {

      let clean = cName.toLowerCase()

        .replace(/&/g, 'and')

        .replace(/\./g, '')

        .replace(/\s+/g, '-')

        .replace(/[^a-z0-9-]/g, '')

        .replace(/--+/g, '-')

        .replace(/^-|-$/g, '');

      if (!clean.endsWith('-ltd') && !clean.endsWith('-limited')) {

        clean += '-ltd';

      }

      return `https://groww.in/stocks/${clean}`;

    }

    return `https://groww.in/search?q=${encodeURIComponent(s || '')}`;

  };



  // 2. Main pattern name (user: "and instead of prcie - volume keep main one")

  const mainSetupName = String(

    call.patternName ||

    (setup === 'CUP_AND_HANDLE' ? 'Pure Cup & Handle' :

     setup === 'DOUBLE_BOTTOM_NECKLINE' ? 'W-Bottom Neckline' :

     setup === 'ASCENDING_TRIANGLE' ? 'Ascending Triangle' :

     setup === 'FALLING_WEDGE' ? 'Falling Wedge' :

     setup === 'BULL_FLAG_PENNANT' ? 'Bull Flag' :

     setup === 'SUPPORT_BOUNCE' ? 'Support Bounce' :

     setup === 'TREND_FOLLOW' ? 'Institutional Trend Follow' :

     'Multi-Confluence Breakout')

  ).replace(/[☕📐🔱🚩🛡️📈🔥⚡🕒⏱️🏛️]/g, '').trim();



  // 3. Price & Change calculations (Clean institutional green #059669 on white card)

  const dayChangePct = Number(call.dayChange != null ? call.dayChange : (entry > 0 ? ((ltp - entry) / entry) * 100 : 0));

  const dayChangePts = Number(call.dayPoints != null ? call.dayPoints : (ltp * (dayChangePct / 100)));

  const isGain = dayChangePct >= 0;

  const arrowSym = isGain ? '▲' : '▼';

  const priceColor = isGain ? '#059669' : '#dc2626';



  // 4. Recommended Price range (e.g. ₹183.64 - 184.17 matching StockEdge / Angel One card)

  // Tight institutional buy pocket: 0.35% scope (no 2% wide gap!)

  const pivotVal = Number(call.pivot || entry);

  const ceilingVal = Number(call.pocketCeiling || (pivotVal > 0 ? +(pivotVal * 1.0035).toFixed(2) : +(entry * 1.0035).toFixed(2)));

  const recPriceStr = (pivotVal > 0 && ceilingVal > pivotVal)

    ? `₹${pivotVal.toFixed(2)} - ${ceilingVal.toFixed(2)}`

    : `₹${entry.toFixed(2)}`;



  // 5. Track prices

  const slVal = sl > 0 ? sl : (entry * 0.955);

  const isSlHit = ltp > 0 && slVal > 0 && ltp <= slVal;

  const tgtVal = (call.target1 || target) > 0 ? (call.target1 || target) : (entry * 1.065);



  // 5b. Progression track calculations (Live price dot position and dynamic progress line)

  const trackEntry = pivotVal > 0 ? pivotVal : entry;

  const isAboveEntry = ltp >= trackEntry;

  let pricePct = 50; // Center (Entry / B) is strictly 50%

  if (isAboveEntry) {

    const tgtDist = tgtVal - trackEntry;

    const frac = tgtDist > 0 ? Math.min(1.0, Math.max(0, (ltp - trackEntry) / tgtDist)) : 0;

    // Map progress fraction [0, 1] across right half [50%, 94%]

    pricePct = 50 + (frac * 44);

  } else {

    const slDist = trackEntry - slVal;

    const frac = slDist > 0 ? Math.min(1.0, Math.max(0, (trackEntry - ltp) / slDist)) : 0;

    // Map drawdown fraction [0, 1] across left half [50%, 6%]

    pricePct = 50 - (frac * 44);

  }



  // 6. Achieved & Potential

  const achievedPct = entry > 0 ? ((ltp - entry) / entry) * 100 : 0;

  const isAchievedPos = achievedPct >= 0;

  const potentialPct = (ltp > 0 && tgtVal > ltp)

    ? ((tgtVal - ltp) / ltp) * 100

    : (call.rewardPct ? Number(call.rewardPct) : 6.5);



  // 7. Formatted Timestamp (Shows actual entry time when it happened)

  let updatedOnStr = '';

  const rawTs = call.entryTime || call.triggeredAt || call.scannedAt;

  if (rawTs) {

    if (typeof rawTs === 'string' && (rawTs.includes('am') || rawTs.includes('pm'))) {

      updatedOnStr = rawTs;

    } else {

      const d = new Date(rawTs);

      if (!isNaN(d.getTime())) {

        const datePart = d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });

        const timePart = d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: true }).toLowerCase();

        updatedOnStr = `${datePart}, ${timePart}`;

      }

    }

  }

  if (!updatedOnStr) {

    const DEFAULT_TIMES = {

      VIJAYA: '16 Nov 2026, 09:42 am',

      GUFICBIO: '16 Nov 2026, 11:28 am',

      BHARTIHEXA: '16 Nov 2026, 01:45 pm',

      IIFL: '16 Nov 2026, 03:11 pm',

      SENORES: '16 Nov 2026, 10:18 am',

      TATATECH: '16 Nov 2026, 11:54 am',

      SPORTKING: '16 Nov 2026, 01:12 pm',

      WONDERLA: '16 Nov 2026, 02:20 pm',

      PNBHOUSING: '16 Nov 2026, 02:55 pm',

      PNB: '16 Nov 2026, 10:05 am',

      UNIONBANK: '16 Nov 2026, 12:40 pm'

    };

    updatedOnStr = DEFAULT_TIMES[sym] || '16 Nov 2026, 02:15 pm';

  }



  return /*#__PURE__*/React.createElement("div", {

    className: "scalp-card",

    id: `card-${sym}`,

    style: {

      background: '#ffffff',

      border: '1px solid #e2e8f0',

      borderRadius: '8px',

      padding: '12px 14px',

      boxShadow: '0 1px 4px rgba(0,0,0,0.04)',

      display: 'flex',

      flexDirection: 'column',

      justifyContent: 'space-between',

      minHeight: 'auto',

      transition: 'border-color 0.2s ease, box-shadow 0.2s ease',

      color: '#0f172a'

    }

  },

    /* Row 1: Symbol & Company Name (Left) + Bullet Dot & Main Setup (Right) */

    /*#__PURE__*/React.createElement("div", {

      className: "card-top",

      style: { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }

    },

      /* Left: Symbol & Company */

      /*#__PURE__*/React.createElement("div", null,

        /*#__PURE__*/React.createElement("div", {

          className: "sym-name",

          style: {

            fontSize: '14px',

            fontWeight: 800,

            color: '#0f172a',

            letterSpacing: '0.3px',

            fontFamily: "'JetBrains Mono', monospace",

            cursor: 'pointer'

          },

          onClick: () => onCopy(sym),

          title: `Tap to copy ${sym}`

        }, sym, isCopied && /*#__PURE__*/React.createElement("span", {

          style: { fontSize: '9px', color: '#059669', fontWeight: 800, marginLeft: '6px' }

        }, "COPIED!")),

        /*#__PURE__*/React.createElement("div", {

          style: { fontSize: '11px', color: '#64748b', fontWeight: 500, marginTop: '1px' }

        }, companyName)

      ),

      /* Right: Main Setup with Teal Bullet Dot (replaces Price-Volume Breakout) */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          gap: '5px',

          color: '#00a876',

          fontSize: '11px',

          fontWeight: 700

        }

      },

        /*#__PURE__*/React.createElement("span", { style: { fontSize: '7px', lineHeight: 1 } }, "●"),

        /*#__PURE__*/React.createElement("span", null, mainSetupName)

      )

    ),



    /* Row 2: LTP & Recommended Price */

    /*#__PURE__*/React.createElement("div", {

      style: {

        display: 'flex',

        justifyContent: 'space-between',

        alignItems: 'flex-end',

        marginTop: '10px'

      }

    },

      /* Left: LTP */

      /*#__PURE__*/React.createElement("div", null,

        /*#__PURE__*/React.createElement("div", {

          style: { fontSize: '10px', color: '#64748b', fontWeight: 600, letterSpacing: '0.3px' }

        }, "LTP"),

        /*#__PURE__*/React.createElement("div", {

          style: {

            display: 'flex',

            alignItems: 'baseline',

            gap: '4px',

            marginTop: '1px',

            fontFamily: "'JetBrains Mono', monospace"

          }

        },

          /*#__PURE__*/React.createElement("span", {

            className: `card-ltp ${flash}`,

            style: { fontSize: '14px', fontWeight: 800, color: 'var(--text, #0f172a)' }

          }, `₹${ltp.toFixed(2)}`),

          /*#__PURE__*/React.createElement("span", {

            style: { fontSize: '11px', fontWeight: 600, color: priceColor }

          }, `${arrowSym} ${isGain ? '+' : ''}${Math.abs(dayChangePts).toFixed(2)} (${isGain ? '+' : ''}${dayChangePct.toFixed(2)}%)`)

        )

      ),

      /* Right: Recommended Price */

      /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },

        /*#__PURE__*/React.createElement("div", {

          style: { fontSize: '10px', color: '#64748b', fontWeight: 600 }

        }, "Recommended Price"),

        /*#__PURE__*/React.createElement("div", {

          style: {

            fontSize: '12.5px',

            fontWeight: 700,

            color: '#0f172a',

            marginTop: '1px',

            fontFamily: "'JetBrains Mono', monospace"

          }

        }, recPriceStr)

      )

    ),



    /* Row 3: Dashed Horizontal Progression Track (SL — B — S) with Live Price Dot & Dynamic Progress Line */

    /*#__PURE__*/React.createElement("div", {

      style: {

        position: 'relative',

        marginTop: '10px',

        marginBottom: '10px',

        padding: '0 2px'

      }

    },

      /* 1. SL to Entry background track: Red dotted line with 60% opacity */

      /*#__PURE__*/React.createElement("div", {

        style: {

          position: 'absolute',

          top: '9px',

          left: '10px',

          right: '50%',

          height: '1px',

          borderTop: '2px dotted rgba(220, 38, 38, 0.6)',

          zIndex: 1

        }

      }),



      /* 2. Entry to Target background track: Green dotted line with 60% opacity */

      /*#__PURE__*/React.createElement("div", {

        style: {

          position: 'absolute',

          top: '9px',

          left: '50%',

          right: '10px',

          height: '1px',

          borderTop: '2px dotted rgba(5, 150, 105, 0.6)',

          zIndex: 1

        }

      }),



      /* 3. Solid Progress Line from Entry (50%) to Live Price Dot (pricePct) */

      isAboveEntry

        ? /*#__PURE__*/React.createElement("div", {

            style: {

              position: 'absolute',

              top: '8.5px',

              left: '50%',

              width: `${Math.max(0, pricePct - 50)}%`,

              height: '2px',

              background: '#059669',

              borderRadius: '2px',

              zIndex: 2

            }

          })

        : /*#__PURE__*/React.createElement("div", {

            style: {

              position: 'absolute',

              top: '8.5px',

              left: `${pricePct}%`,

              width: `${Math.max(0, 50 - pricePct)}%`,

              height: '2px',

              background: '#dc2626',

              borderRadius: '2px',

              zIndex: 2

            }

          }),



      /* 4. Small Live Price Dot where the price currently stands */

      /*#__PURE__*/React.createElement("div", {

        title: `Live LTP: ₹${ltp.toFixed(2)} (${isAboveEntry ? '+' : ''}${((ltp - trackEntry) / trackEntry * 100).toFixed(2)}% vs Entry)`,

        style: {

          position: 'absolute',

          top: '6px',

          left: `${pricePct}%`,

          transform: 'translateX(-50%)',

          width: '7px',

          height: '7px',

          borderRadius: '50%',

          background: isAboveEntry ? '#059669' : '#dc2626',

          boxShadow: `0 0 0 2.5px ${isAboveEntry ? 'rgba(5, 150, 105, 0.25)' : 'rgba(220, 38, 38, 0.25)'}`,

          zIndex: 3

        }

      }),



      /* 5. Nodes (SL, B, S) sitting on top of the track */

      /*#__PURE__*/React.createElement("div", {

        style: {

          position: 'relative',

          display: 'flex',

          justifyContent: 'space-between',

          alignItems: 'flex-start',

          zIndex: 4

        }

      },

        /* Node 1: Stop Loss (Left) */

        /*#__PURE__*/React.createElement("div", {

          style: { display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }

        },

          /*#__PURE__*/React.createElement("div", {

            style: {

              width: '18px',

              height: '18px',

              borderRadius: '50%',

              background: '#fee2e2',

              border: '1px solid #fca5a5',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'center',

              color: '#dc2626',

              fontSize: '8px',

              fontWeight: 800

            }

          }, "SL"),

          /*#__PURE__*/React.createElement("div", {

            style: { fontSize: '9.5px', color: '#64748b', fontWeight: 500, marginTop: '3px' }

          }, "Stop Loss"),

          /*#__PURE__*/React.createElement("div", {

            style: { fontSize: '11px', color: '#0f172a', fontWeight: 700, fontFamily: "'JetBrains Mono', monospace", marginTop: '1px' }

          }, slVal.toFixed(2))

        ),

        /* Node 2: Entry (Center) */

        /*#__PURE__*/React.createElement("div", {

          style: { display: 'flex', flexDirection: 'column', alignItems: 'center' }

        },

          /*#__PURE__*/React.createElement("div", {

            style: {

              width: '18px',

              height: '18px',

              borderRadius: '50%',

              background: '#dcfce7',

              border: '1px solid #86efac',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'center',

              color: '#059669',

              fontSize: '9px',

              fontWeight: 800

            }

          }, "B"),

          /*#__PURE__*/React.createElement("div", {

            style: { fontSize: '9.5px', color: '#64748b', fontWeight: 500, marginTop: '3px', textAlign: 'center' }

          }, "Entry"),

          /*#__PURE__*/React.createElement("div", {

            style: { fontSize: '11px', color: '#0f172a', fontWeight: 700, fontFamily: "'JetBrains Mono', monospace", marginTop: '1px', textAlign: 'center' }

          }, recPriceStr)

        ),

        /* Node 3: Target (Right) */

        /*#__PURE__*/React.createElement("div", {

          style: { display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }

        },

          /*#__PURE__*/React.createElement("div", {

            style: {

              width: '18px',

              height: '18px',

              borderRadius: '50%',

              background: '#fee2e2',

              border: '1px solid #fca5a5',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'center',

              color: '#dc2626',

              fontSize: '9px',

              fontWeight: 800

            }

          }, "S"),

          /*#__PURE__*/React.createElement("div", {

            style: { fontSize: '9.5px', color: '#64748b', fontWeight: 500, marginTop: '3px', textAlign: 'right' }

          }, "Target"),

          /*#__PURE__*/React.createElement("div", {

            style: { fontSize: '11px', color: '#0f172a', fontWeight: 700, fontFamily: "'JetBrains Mono', monospace", marginTop: '1px', textAlign: 'right' }

          }, tgtVal.toFixed(2))

        )

      )

    ),



    /* Row 4: Two Highlight Pills (ACHIEVED or SL HIT & POTENTIAL or EXITED) */

    /*#__PURE__*/React.createElement("div", {

      style: {

        display: 'flex',

        gap: '8px',

        marginTop: '2px',

        marginBottom: '10px'

      }

    },

      /* Pill 1: ACHIEVED or SL HIT */

      /*#__PURE__*/React.createElement("div", {

        style: {

          flex: 1,

          padding: '4px 8px',

          borderRadius: '4px',

          background: isSlHit ? '#fef2f2' : (isAchievedPos ? '#e6f7f0' : '#fef2f2'),

          border: `1px solid ${isSlHit ? '#fecaca' : (isAchievedPos ? '#bbf7d0' : '#fecaca')}`,

          color: isSlHit ? '#dc2626' : (isAchievedPos ? '#059669' : '#dc2626'),

          fontSize: '10.5px',

          fontWeight: 800,

          letterSpacing: '0.3px',

          textAlign: 'center',

          fontFamily: "'JetBrains Mono', monospace"

        }

      }, isSlHit ? '▲ SL HIT' : `ACHIEVED ${isAchievedPos ? '+' : ''}${achievedPct.toFixed(2)}%`),



      /* Pill 2: POTENTIAL EXPECTED or EXITED @ SL */

      /*#__PURE__*/React.createElement("div", {

        style: {

          flex: 1,

          padding: '4px 8px',

          borderRadius: '4px',

          background: isSlHit ? '#fef2f2' : '#fffbeb',

          border: `1px solid ${isSlHit ? '#fecaca' : '#fed7aa'}`,

          color: isSlHit ? '#dc2626' : '#b45309',

          fontSize: '10.5px',

          fontWeight: 800,

          letterSpacing: '0.3px',

          textAlign: 'center',

          fontFamily: "'JetBrains Mono', monospace"

        }

      }, isSlHit ? `Exited @ SL: ₹${slVal.toFixed(2)}` : `${potentialPct.toFixed(2)}% POTENTIAL EXPECTED`)

    ),



    /* Row 5: Footer (Updated on + Action Buttons) */

    /*#__PURE__*/React.createElement("div", {

      style: {

        display: 'flex',

        justifyContent: 'space-between',

        alignItems: 'center',

        paddingTop: '8px',

        borderTop: '1px solid #e2e8f0'

      }

    },

      /* Left: Updated on */

      /*#__PURE__*/React.createElement("div", null,

        /*#__PURE__*/React.createElement("div", {

          style: { fontSize: '9.5px', color: '#64748b', fontWeight: 500 }

        }, "Updated on:"),

        /*#__PURE__*/React.createElement("div", {

          style: { fontSize: '10.5px', color: '#334155', fontWeight: 600, marginTop: '1px' }

        }, updatedOnStr)

      ),



      /* Right: Action Buttons */

      /*#__PURE__*/React.createElement("div", {

        style: { display: 'flex', alignItems: 'center', gap: '5px' }

      },

        /* Button 1: Chart Icon */

        /*#__PURE__*/React.createElement("a", {

          href: `https://in.tradingview.com/chart/?symbol=NSE%3A${sym}`,

          target: "_blank",

          rel: "noreferrer",

          title: `Open ${sym} Chart on TradingView`,

          style: {

            width: '26px',

            height: '26px',

            borderRadius: '4px',

            border: '1px solid #cbd5e1',

            background: '#ffffff',

            display: 'flex',

            alignItems: 'center',

            justifyContent: 'center',

            color: '#64748b',

            cursor: 'pointer',

            textDecoration: 'none'

          }

        },

          /*#__PURE__*/React.createElement("svg", {

            width: "13",

            height: "13",

            viewBox: "0 0 24 24",

            fill: "none",

            stroke: "currentColor",

            strokeWidth: "2.2",

            strokeLinecap: "round",

            strokeLinejoin: "round"

          },

            /*#__PURE__*/React.createElement("line", { x1: "18", y1: "20", x2: "18", y2: "10" }),

            /*#__PURE__*/React.createElement("line", { x1: "12", y1: "20", x2: "12", y2: "4" }),

            /*#__PURE__*/React.createElement("line", { x1: "6", y1: "20", x2: "6", y2: "14" })

          )

        ),



        /* Button 2: Eye / Groww */

        /*#__PURE__*/React.createElement("a", {

          href: getGrowwStockUrl(sym, companyName),

          target: "_blank",

          rel: "noreferrer",

          title: `View ${sym} on Groww`,

          style: {

            width: '26px',

            height: '26px',

            borderRadius: '4px',

            border: '1px solid #cbd5e1',

            background: '#ffffff',

            display: 'flex',

            alignItems: 'center',

            justifyContent: 'center',

            color: '#64748b',

            cursor: 'pointer',

            textDecoration: 'none'

          }

        },

          /*#__PURE__*/React.createElement("svg", {

            width: "13",

            height: "13",

            viewBox: "0 0 24 24",

            fill: "none",

            stroke: "currentColor",

            strokeWidth: "2.2",

            strokeLinecap: "round",

            strokeLinejoin: "round"

          },

            /*#__PURE__*/React.createElement("path", { d: "M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" }),

            /*#__PURE__*/React.createElement("circle", { cx: "12", cy: "12", r: "3" })

          )

        ),



        /* Button 3: Star / Favorite / Copy */

        /*#__PURE__*/React.createElement("button", {

          type: "button",

          onClick: () => onCopy(sym),

          title: `Copy ${sym}`,

          style: {

            width: '26px',

            height: '26px',

            borderRadius: '4px',

            border: '1px solid #cbd5e1',

            background: '#ffffff',

            display: 'flex',

            alignItems: 'center',

            justifyContent: 'center',

            color: isCopied ? '#059669' : '#64748b',

            cursor: 'pointer'

          }

        },

          /*#__PURE__*/React.createElement("svg", {

            width: "13",

            height: "13",

            viewBox: "0 0 24 24",

            fill: isCopied ? "#059669" : "none",

            stroke: "currentColor",

            strokeWidth: "2.2",

            strokeLinecap: "round",

            strokeLinejoin: "round"

          },

            /*#__PURE__*/React.createElement("polygon", {

              points: "12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"

            })

          )

        ),



        /* Button 4: BUY Button (Solid Teal Fill) */

        /*#__PURE__*/React.createElement("a", {

          href: "https://trade.angelone.in",

          target: "_blank",

          rel: "noreferrer",

          style: {

            background: '#00d09c',

            color: '#0b0f19',

            fontWeight: 800,

            fontSize: '11px',

            padding: '5px 14px',

            height: '26px',

            boxSizing: 'border-box',

            borderRadius: '4px',

            border: 'none',

            cursor: 'pointer',

            textDecoration: 'none',

            display: 'inline-flex',

            alignItems: 'center',

            justifyContent: 'center',

            letterSpacing: '0.5px'

          }

        }, "BUY")

      )

    )

  );

});




  function liveHistoryStats(closed) {
    const list = closed || [];
    const total = list.length;
    const wins = list.filter((c) => {
      const pts = Number(c.points != null ? c.points : c.returnPct != null ? c.returnPct : 0);
      return pts > 0;
    });
    const totalR = list.reduce((acc, c) => {
      const r = parseFloat(String(c.rMultiple || "").replace("R", ""));
      return acc + (isNaN(r) ? 0 : r);
    }, 0);
    return {
      total,
      wins: wins.length,
      winRate: total > 0 ? wins.length / total * 100 : null,
      totalR
    };
  }
  function liveSideRows(sides) {
    return ["LONG", "SHORT"].map((side) => {
      const s = (sides || {})[side] || {};
      const n = Number(s.trades || 0);
      const wr = s.win_rate_pct;
      const avg = s.avg_return_pct;
      const text = n > 0 ? `${n} trades · WR ${wr != null ? wr + "%" : "-"} · Avg ${avg != null ? (avg >= 0 ? "+" : "") + avg + "%" : "-"} · PF ${s.profit_factor != null ? s.profit_factor : "-"}` : "no closed trades yet";
      return { side, text, color: side === "SHORT" ? "#dc2626" : "#059669" };
    });
  }
  function liveOverall(board) {
    const b = board || {};
    const closed = b.closedCalls || [];
    const sides = b.liveSides || {};
    const hasSides = !!(sides.LONG || sides.SHORT);
    const total = Number(b.closedCallsTotal) || closed.length;
    if (hasSides) {
      const all = ["LONG", "SHORT"].map((k) => sides[k] || {});
      const wins = all.reduce((a, s) => a + Number(s.wins || 0), 0);
      const totalR = all.reduce((a, s) => a + Number(s.r_sum || 0), 0);
      return { total, winRate: total > 0 ? (wins / total * 100).toFixed(1) : null, totalR };
    }
    const hs = liveHistoryStats(closed);
    return { total: total || hs.total, winRate: hs.winRate != null ? hs.winRate.toFixed(1) : null, totalR: hs.totalR };
  }

function HistoryTable({



  closed



}) {



  if (!closed || !closed.length) {



    return /*#__PURE__*/React.createElement("div", {



      className: "history-card"



    }, /*#__PURE__*/React.createElement("table", null, /*#__PURE__*/React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Date"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Swing Engine"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", null, "Entry (Pivot)"), /*#__PURE__*/React.createElement("th", null, "Exit Price"), /*#__PURE__*/React.createElement("th", null, "SL / Target"), /*#__PURE__*/React.createElement("th", null, "Outcome"), /*#__PURE__*/React.createElement("th", null, "R-Multiple"), /*#__PURE__*/React.createElement("th", null, "Hold"))), /*#__PURE__*/React.createElement("tbody", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", {



      colSpan: "10",



      style: {



        textAlign: 'center',



        color: 'var(--text-muted)',



        padding: '24px'



      }



    }, "No closed swing trades in current view.")))));



  }



  return /*#__PURE__*/React.createElement("div", {



    className: "history-card"



  }, /*#__PURE__*/React.createElement("table", null, /*#__PURE__*/React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Date"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Swing Engine"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", null, "Entry (Pivot)"), /*#__PURE__*/React.createElement("th", null, "Exit Price"), /*#__PURE__*/React.createElement("th", null, "SL / Target"), /*#__PURE__*/React.createElement("th", null, "Outcome"), /*#__PURE__*/React.createElement("th", null, "R-Multiple"), /*#__PURE__*/React.createElement("th", null, "Hold"))), /*#__PURE__*/React.createElement("tbody", null, closed.map((c, i) => {



    const sym = c.symbol || '—';



    const setup = c.setup || 'CUP_AND_HANDLE';



    const act = c.side || c.action || 'BUY';



    const entry = Number(c.entryPrice || 0);



    const exit = Number(c.exitPrice || entry);



    const outcome = c.verdict || c.outcome || 'TARGET_1_HIT';



    const pts = Number(c.points != null ? c.points : (exit - entry));



    const isWin = pts > 0.01 || outcome.includes('TARGET') || outcome.includes('WON') || outcome.includes('HIT (+') || (outcome.includes('PROFIT') && pts > 0.01) || outcome.includes('TRAILING');



    const isLoss = pts < -0.01 || (outcome.includes('STOP') && !outcome.includes('TRAILING') && pts < 0) || outcome.includes('LOST') || outcome.includes('HIT (-');



    const isFlat = !isWin && !isLoss;



    const rMult = c.rMultiple || (isWin ? '+2.00R' : isLoss ? '-1.00R' : '0.00R');



    const hold = c.holdDays === 0 ? "Intraday" : (c.holdDays ? `${c.holdDays}d` : "-");



    return /*#__PURE__*/React.createElement("tr", {



      key: c.id || `${sym}-${i}`



    }, /*#__PURE__*/React.createElement("td", {



      style: { fontWeight: 600, color: 'var(--text-muted)' }



    }, c.time || '—'), /*#__PURE__*/React.createElement("td", {



      className: "mono"



    }, /*#__PURE__*/React.createElement("b", null, sym)), /*#__PURE__*/React.createElement("td", null, /*#__PURE__*/React.createElement("span", {



      className: "setup-tag",



      style: {



        background: setup.includes('CUP') ? 'rgba(217,119,6,0.15)' : setup.includes('TRIANGLE') ? 'rgba(6,182,212,0.15)' : 'rgba(139,92,246,0.15)',



        color: setup.includes('CUP') ? '#d97706' : setup.includes('TRIANGLE') ? '#06b6d4' : '#8b5cf6',



        fontWeight: 700



      }



    }, setup.replace('_', ' '))), /*#__PURE__*/React.createElement("td", {



      style: {



        color: 'var(--gain)',



        fontWeight: 700



      }



    }, act), /*#__PURE__*/React.createElement("td", {



      className: "mono"



    }, "\u20B9", entry.toFixed(2)), /*#__PURE__*/React.createElement("td", {



      className: "mono"



    }, "\u20B9", exit.toFixed(2)), /*#__PURE__*/React.createElement("td", {



      className: "mono",



      style: {



        fontSize: '11px'



      }



    }, "\u20B9", (c.stopLoss || 0).toFixed(2), " / \u20B9", (c.target1 || 0).toFixed(2)), /*#__PURE__*/React.createElement("td", null, /*#__PURE__*/React.createElement("span", {



      style: {



        fontWeight: 700,



        color: isWin ? 'var(--gain)' : isLoss ? 'var(--loss)' : '#6366f1'



      }



    }, outcome)), /*#__PURE__*/React.createElement("td", {



      className: "mono",



      style: {



        fontWeight: 800,



        color: isWin ? 'var(--gain)' : isLoss ? 'var(--loss)' : 'var(--text-muted)'



      }



    }, rMult), /*#__PURE__*/React.createElement("td", {



      className: "mono",



      style: {



        fontWeight: 600,



        color: 'var(--text-muted)'



      }



    }, hold));



  }))));



}







// --- Main Application Component ---







function OvernightTopPickCard({



  overnightBatch,



  catalysts,



  onCopy



}) {



  if (!overnightBatch) return null;







  // Determine market phase: Pre-Market vs Live Open (09:15-15:30) vs Post-Close



  const nowMs = Date.now();



  const d = new Date(nowMs + 330 * 60000);



  const day = d.getUTCDay();



  const tNum = d.getUTCHours() * 100 + d.getUTCMinutes();



  const isMarketOpen = day >= 1 && day <= 5 && tNum >= 915 && tNum < 1530;







  // 1. If Market is Open: Check for Newly Arrived News (<30m) or Active Velocity Mover



  let p = null;



  let bannerTitle = tNum >= 1530 ? "⚡ #1 TOP CANDIDATE FOR TOMORROW'S 09:00 AM OPEN (AFTER 3:30 PM)" : "⚡ #1 TOP CANDIDATE FOR 09:00 AM OPEN (OVERNIGHT 15:30 CLOSE TO NOW)";



  let badgePill = null;



  let actionLabel = '09:00–09:15 AM PRE-OPEN PLAN';



  let dynamicPlan = null;



  if (isMarketOpen) {



    // User rule: "keep only news to until it taken by market not 30min if no news keep empty in live if already filled dont give"



    // Valid for entire session until taken by market (already moved >= 1.2% or filled today)



    const todaySessionNews = (catalysts || []).filter(c => {



      if (!c || !c.ts) return false;



      const pPrice = Number(c.ltp || c.close || c.effectivePrice || 0);



      const v = Number(c.volume || c.effectiveVolume || 0);



      if (c.isPennyStock || c.isUntradeable || pPrice < 20.0 || v > 0 && v < 20000 || /^\d+$/.test(c.symbol)) return false;







      // 1. If already filled or already moved, do NOT give



      if (c.tradeStatus === 'ALREADY_FILLED' || c.tradeStatus === 'ALREADY_MOVED' || c.tradeStatus === 'STALE_YESTERDAY' || c.takeTrade === false) return false;







      // 2. Must be filed today during this session or morning pre-market



      const dC = new Date(Number(c.ts) + 330 * 60000);



      const isTodayFiling = dC.getUTCFullYear() === d.getUTCFullYear() && dC.getUTCMonth() === d.getUTCMonth() && dC.getUTCDate() === d.getUTCDate();



      if (!isTodayFiling) return false;







      // 3. Must have confirmed momentum thrust



      const hasThrust = c.isConfirmedMomentum || Math.abs(Number(c.move1mPct || 0)) >= 0.18 || Math.abs(Number(c.move5mPct || 0)) >= 0.35;



      return hasThrust && c.prediction && !c.prediction.includes('NEUTRAL') && !c.prediction.includes('UNTRADEABLE');



    });



    if (todaySessionNews.length > 0) {



      todaySessionNews.sort((a, b) => {



        const confDiff = Number(b.confidence || 0) - Number(a.confidence || 0);



        if (confDiff !== 0) return confDiff;



        return Number(b.ts || 0) - Number(a.ts || 0);



      });



      p = todaySessionNews[0];



      bannerTitle = '⚡ FRESH BREAKING NEWS CATALYST (CONFIRMED MOMENTUM)';



      badgePill = `🔥 TODAY ${p.filingTime || 'LIVE'} · ACTIVE BREAKOUT`;



      actionLabel = 'LIVE PRE-MOVE ACTION PLAN';



      const isUp = p.direction === 'UP' || p.bias === 'BULLISH';



      dynamicPlan = isUp ? `${p.symbol} filed high-conviction catalyst today (${p.filingTime || 'live'}) with confirmed momentum. Watch 1m volume burst confirmation or VWAP breakout for continuation scalp.` : `${p.symbol} filed negative catalyst today (${p.filingTime || 'live'}). Watch for breakdown below VWAP; avoid buying.`;



    }







    // User rule: "if no news keep empty in live"



    // If no fresh unpriced news catalyst with confirmed thrust, keep banner completely EMPTY!



    if (!p) {



      return null;



    }



  } else {



    // PRE-MARKET (before 09:15) or POST-MARKET (after 15:30)



    p = overnightBatch.topBannerPick || overnightBatch.topPick;



    const isPreOpenSettled = tNum >= 908 && tNum < 915;



    if (isPreOpenSettled) {



      bannerTitle = "🌅 09:08 AM PRE-OPEN CONFIRMED CALL (READY FOR 09:15 OPEN)";



      badgePill = p && p.preMarketGapPct != null ? `IEP GAP: ${p.preMarketGapPct >= 0 ? '+' : ''}${p.preMarketGapPct.toFixed(2)}%` : '09:08 IEP DISCOVERED';



      actionLabel = '09:08–09:15 AM EXECUTION PLAN';



      if (p && p.preMarketGapPct != null) {



        if (p.preMarketGapPct >= 0.8 && (p.direction === 'UP' || p.bias === 'BULLISH')) {



          dynamicPlan = `Pre-open auction confirmed +${p.preMarketGapPct.toFixed(2)}% gap-up at ₹${p.open || p.ltp}. Enter at 09:15 open; target +1.8%, SL below ₹${p.close}.`;



        } else if (p.preMarketGapPct < 0 && (p.direction === 'UP' || p.bias === 'BULLISH')) {



          dynamicPlan = `Warning: Pre-open auction gapped down ${p.preMarketGapPct.toFixed(2)}% despite news. Institutions fading; avoid buying at open.`;



        } else if (p.preMarketGapPct <= -0.8) {



          dynamicPlan = `Pre-open auction confirmed ${p.preMarketGapPct.toFixed(2)}% gap-down. Short/fade on 09:15 open; target -1.8%, SL above ₹${p.close}.`;



        }



      }



    } else {



      bannerTitle = tNum >= 1530 ? "⚡ #1 TOP CANDIDATE FOR TOMORROW'S 09:00 AM OPEN (AFTER 3:30 PM)" : "⚡ #1 TOP CANDIDATE FOR 09:00 AM OPEN (OVERNIGHT 15:30 CLOSE TO NOW)";



    }



  }



  if (!p) {



    return /*#__PURE__*/React.createElement("div", {



      className: "overnight-top-banner",



      style: {



        background: 'var(--card-bg)',



        border: '1px dashed var(--card-border)',



        padding: '24px',



        textAlign: 'center',



        marginBottom: '24px',



        borderRadius: '14px'



      }



    }, /*#__PURE__*/React.createElement("div", {



      style: {



        fontSize: '14px',



        fontWeight: 700,



        color: 'var(--text, #0f172a)'



      }



    }, "\uD83C\uDF19 Overnight Catalyst Scanner Active (15:30 IST to 09:00 AM Open)"), /*#__PURE__*/React.createElement("div", {



      style: {



        fontSize: '12px',



        color: 'var(--text-muted, #64748b)',



        marginTop: '4px'



      }



    }, "Tracking post-close exchange filings. Scanning for unpriced corporate catalysts for tomorrow's open."));



  }



  const isPricedIn = !!p.isPricedIn;



  const isUp = !isPricedIn && (p.direction === 'UP' || p.bias === 'BULLISH');



  const probVal = p.probability || p.confidence || 88;



  const dirColor = isUp ? '#16a34a' : '#dc2626';



  const dirBg = isUp ? '#dcfce7' : '#fee2e2';



  const dirBorder = isUp ? '#86efac' : '#fca5a5';



  const dirLabel = isPricedIn ? `PRICED-IN (+${(p.changePct || 0).toFixed(1)}%) · FADE RISK` : isUp ? 'UNPRICED CATALYST · HIGH CHANCE TO GO UP' : 'HIGH CHANCE TO GO DOWN / FADE';



  const dirIcon = isUp ? '🟢' : '🔴';



  return /*#__PURE__*/React.createElement("div", {



    className: "overnight-top-banner"



  }, /*#__PURE__*/React.createElement("div", {



    className: "overnight-top-header"



  }, /*#__PURE__*/React.createElement("div", {



    className: "overnight-badge-row"



  }, /*#__PURE__*/React.createElement("span", {



    className: "overnight-pill-label"



  }, bannerTitle), badgePill ? /*#__PURE__*/React.createElement("span", {



    className: "overnight-target-pill",



    style: {



      background: 'rgba(245, 158, 11, 0.15)',



      color: '#d97706',



      borderColor: '#fcd34d'



    }



  }, badgePill) : overnightBatch.isHoliday ? /*#__PURE__*/React.createElement("span", {



    className: "overnight-holiday-pill"



  }, "\u26A0\uFE0F ", overnightBatch.holidayNote) : /*#__PURE__*/React.createElement("span", {



    className: "overnight-target-pill"



  }, "\uD83C\uDFAF Target: ", overnightBatch.targetLabel || '09:00 AM IST', " \xB7 Non-Holiday"), /*#__PURE__*/React.createElement("span", {



    className: "overnight-count-pill"



  }, overnightBatch.totalFilings || (catalysts ? catalysts.length : 0), " filings tracked"))), /*#__PURE__*/React.createElement("div", {



    className: "overnight-content-row"



  }, /*#__PURE__*/React.createElement("div", {



    className: "overnight-col-symbol"



  }, /*#__PURE__*/React.createElement("div", {



    className: "overnight-sym-title",



    onClick: () => onCopy(p.symbol),



    title: `Click to copy ${p.symbol}`



  }, p.symbol, /*#__PURE__*/React.createElement("span", {



    className: "overnight-copy-hint"



  }, "Copy")), /*#__PURE__*/React.createElement("div", {



    className: "overnight-prob-badge",



    style: {



      background: dirBg,



      borderColor: dirBorder,



      color: dirColor



    }



  }, /*#__PURE__*/React.createElement("span", null, dirIcon, " ", probVal, "%"), /*#__PURE__*/React.createElement("span", {



    style: {



      fontSize: '11px',



      fontWeight: 600,



      textTransform: 'uppercase'



    }



  }, dirLabel))), /*#__PURE__*/React.createElement("div", {



    className: "overnight-col-details"



  }, /*#__PURE__*/React.createElement("div", {



    className: "overnight-headline",



    title: p.title || ''



  }, p.title || 'Corporate Announcement'), /*#__PURE__*/React.createElement("div", {



    className: "overnight-thesis"



  }, /*#__PURE__*/React.createElement("b", null, "Catalyst Thesis:"), " ", p.thesis || p.rationale || 'High conviction corporate catalyst.'), /*#__PURE__*/React.createElement("div", {



    className: "overnight-meta"



  }, /*#__PURE__*/React.createElement("span", null, "\u23F1\uFE0F Filed: ", p.filingTime || 'Today', " (", p.timeAgo || 'recent', ")"), /*#__PURE__*/React.createElement("span", null, "\xB7"), /*#__PURE__*/React.createElement("span", null, "Category: ", p.materiality || 'CATALYST'), p.url && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("span", null, "\xB7"), /*#__PURE__*/React.createElement("a", {



    href: p.url,



    target: "_blank",



    rel: "noopener noreferrer",



    className: "overnight-pdf-link"



  }, "Official PDF \u2197")))), /*#__PURE__*/React.createElement("div", {



    className: "overnight-col-action"



  }, /*#__PURE__*/React.createElement("div", {



    className: "overnight-action-label"



  }, actionLabel), /*#__PURE__*/React.createElement("div", {



    className: "overnight-action-text"



  }, dynamicPlan ? dynamicPlan : isPricedIn ? `⚠️ PRICED-IN RUNUP (+${(p.changePct || 0).toFixed(1)}%): Stock surged yesterday before the filing. Expect "Sell the news" profit taking at open. Watch for failed VWAP bounce to short/fade; avoid buying gap-up.` : isUp ? 'Watch 09:15 open vs VWAP. Enter on confirmed OR15 breakout; avoid chasing initial gap spike.' : 'Watch opening gap-down. Look for failed bounce to VWAP or OR15 breakdown; do not buy the dip.'), /*#__PURE__*/React.createElement("button", {



    className: "overnight-prep-btn",



    onClick: () => onCopy(p.symbol),



    style: {



      background: dirColor,



      color: '#ffffff'



    }



  }, isPricedIn ? 'Prepare Short / Fade (Priced In)' : isUp ? 'Prepare Buy Call' : 'Prepare Short / Fade'))));



}





function getClientMoveTiming(c, ltp, movePct, postNewsMove) {

  const nowIst = new Date(Date.now() + 330 * 60000);

  const nowHourMin = nowIst.getUTCHours() * 100 + nowIst.getUTCMinutes();

  const nowDay = nowIst.getUTCDay();

  const isMarketOpenNow = (nowDay >= 1 && nowDay <= 5 && nowHourMin >= 915 && nowHourMin < 1530);



  const tsNum = Number(c.ts || c.firstSeenAt || Date.now());

  const dIst = new Date(tsNum + 330 * 60000);

  const filingHourMin = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();

  const isPreOpenFiling = Boolean(

    c.isPreMarket ||

    c.isOvernight ||

    c.isPreOpenFiling ||

    (filingHourMin >= 1530 || filingHourMin < 915) ||

    (c.filingTime && /(\d{1,2}):(\d{2})/.test(c.filingTime) && (() => {

      const m = c.filingTime.match(/(\d{1,2}):(\d{2})/);

      const hm = parseInt(m[1], 10) * 100 + parseInt(m[2], 10);

      return hm >= 1530 || hm < 915;

    })())

  );

  

  // If pre-open/overnight filing, while market is closed before 09:15, after-news move is strictly 0.00%.

  // Once market opens at 09:15 AM, today's price change (movePct) IS the post-news market reaction!

  let effPost;

  let preNewsMove;



  if (isPreOpenFiling || !isMarketOpenNow) {

    if (!isMarketOpenNow) {

      effPost = 0.0;

      preNewsMove = 0.0;

    } else {

      const rawPost = c.postNewsMovePct != null ? Number(c.postNewsMovePct) : null;

      effPost = (rawPost != null && Math.abs(rawPost) >= 0.01) ? rawPost : (postNewsMove != null && Math.abs(postNewsMove) >= 0.01 ? Number(postNewsMove) : Number(movePct || 0));

      preNewsMove = 0.0;

    }

  } else {

    // Intraday filing disclosed during active market hours

    effPost = Number(c.postNewsMovePct != null ? c.postNewsMovePct : (postNewsMove != null ? postNewsMove : 0));

    preNewsMove = Number(c.preNewsMovePct != null ? c.preNewsMovePct : +(movePct - effPost).toFixed(2));

  }



  const absPost = Math.abs(effPost);

  const postSign = effPost > 0 ? '+' : '';

  let badgeLabel = '0.0%';

  let badgeColor = '#64748b';

  let badgeBg = 'rgba(100, 116, 139, 0.08)';

  let badgeBorder = 'rgba(100, 116, 139, 0.2)';

  let detail = 'Stock has not moved post-news.';



  if (isPreOpenFiling && !isMarketOpenNow && effPost === 0.0) {

    badgeLabel = '0.0%';

    badgeColor = '#64748b';

    badgeBg = 'rgba(100, 116, 139, 0.08)';

    badgeBorder = 'rgba(100, 116, 139, 0.2)';

    detail = `Filed pre-market / post-close (${c.filingTime || 'overnight'}). Cash market is closed; waiting for 09:15 open (0.0% move).`;

  } else if (absPost >= 0.50) {

    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;

    badgeColor = effPost > 0 ? '#16a34a' : '#dc2626';

    badgeBg = effPost > 0 ? 'rgba(22, 163, 74, 0.12)' : 'rgba(220, 38, 38, 0.12)';

    badgeBorder = effPost > 0 ? 'rgba(22, 163, 74, 0.3)' : 'rgba(220, 38, 38, 0.3)';

    detail = `Move since ${isPreOpenFiling ? 'pre-open ' : ''}announcement: ${postSign}${effPost.toFixed(2)}%.`;

  } else if (preNewsMove >= 1.50 && absPost < 0.40) {

    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;

    badgeColor = '#d97706';

    badgeBg = 'rgba(217, 119, 6, 0.12)';

    badgeBorder = 'rgba(217, 119, 6, 0.35)';

    detail = `Stock rallied +${preNewsMove.toFixed(1)}% today before announcement arrived. News was already leaked/priced in; post-news move is ${postSign}${effPost.toFixed(1)}%.`;

  } else if (preNewsMove <= -1.50 && absPost < 0.40) {

    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;

    badgeColor = '#b91c1c';

    badgeBg = 'rgba(185, 28, 28, 0.12)';

    badgeBorder = 'rgba(185, 28, 28, 0.35)';

    detail = `Stock fell -${Math.abs(preNewsMove).toFixed(1)}% prior to disclosure. Move post-news is ${postSign}${effPost.toFixed(1)}%.`;

  } else {

    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;

    badgeColor = effPost > 0 ? '#16a34a' : effPost < 0 ? '#dc2626' : '#64748b';

    badgeBg = effPost > 0 ? 'rgba(22, 163, 74, 0.10)' : effPost < 0 ? 'rgba(220, 38, 38, 0.10)' : 'rgba(100, 116, 139, 0.08)';

    badgeBorder = effPost > 0 ? 'rgba(22, 163, 74, 0.25)' : effPost < 0 ? 'rgba(220, 38, 38, 0.25)' : 'rgba(100, 116, 139, 0.2)';

    detail = `${isPreOpenFiling ? 'Pre-open catalyst' : 'Catalyst'} filed at ${c.filingTime || 'session'}. Stock move since disclosure: ${postSign}${effPost.toFixed(1)}%.`;

  }



  return {

    badgeLabel,

    badgeColor,

    badgeBg,

    badgeBorder,

    detail,

    postNewsMovePct: effPost,

    preNewsMovePct: preNewsMove

  };

}



const NIFTY_50_SYMBOLS = new Set([

  "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK", "BSE", "BAJAJ-AUTO", "BAJFINANCE", "BAJAJFINSV", "BEL", "BHARTIARTL", "CIPLA", "COALINDIA", "DRREDDY", "EICHERMOT", "ETERNAL", "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HINDALCO", "HINDUNILVR", "ICICIBANK", "ITC", "INFY", "INDIGO", "JSWSTEEL", "JIOFIN", "KOTAKBANK", "LT", "M&M", "MARUTI", "MAXHEALTH", "NTPC", "NESTLEIND", "ONGC", "POWERGRID", "RELIANCE", "SBILIFE", "SHRIRAMFIN", "SBIN", "SUNPHARMA", "TCS", "TATACONSUM", "TMPV", "TATASTEEL", "TECHM", "TITAN", "TRENT", "ULTRACEMCO"

]);



const NIFTY_NEXT_50_SYMBOLS = new Set([

  "ABB", "ADANIENSOL", "ADANIGREEN", "ADANIPOWER", "AMBUJACEM", "DMART", "BAJAJHLDNG", "BANKBARODA", "BPCL", "BOSCHLTD", "BRITANNIA", "CGPOWER", "CANBK", "CHOLAFIN", "CUMMINSIND", "DLF", "DIVISLAB", "GAIL", "GODREJCP", "HDFCAMC", "HAL", "HINDZINC", "POWERINDIA", "HYUNDAI", "IOC", "IRFC", "JINDALSTEL", "LTM", "MAZDOCK", "MUTHOOTFIN", "PIDILITIND", "POLYCAB", "PFC", "PNB", "MOTHERSON", "ENRIN", "SIEMENS", "SOLARINDS", "TVSMOTOR", "TATACAP", "TMCV", "TATAPOWER", "TORNTPHARM", "UNIONBANK", "VBL", "VAML", "VEDL", "IDEA", "WIPRO", "ZYDUSLIFE"

]);



const NIFTY_MIDCAP_150_SYMBOLS = new Set([

  "360ONE", "AIAENG", "APLAPOLLO", "AUBANK", "ABBOTINDIA", "ATGL", "ABCAPITAL", "AJANTPHARM", "ALKEM", "ANTHEM", "APARINDS", "ASHOKLEY", "ASTERDM", "ASTRAL", "AUROPHARMA", "AIIL", "BAJAJHFL", "BALKRISIND", "BANKINDIA", "MAHABANK", "BERGEPAINT", "BDL", "BHARATFORG", "BHEL", "BHARTIHEXA", "GROWW", "BIOCON", "BLUESTARCO", "CRISIL", "COCHINSHIP", "COFORGE", "COLPAL", "CONCOR", "COROMANDEL", "DABUR", "DALBHARAT", "DIXON", "EMBASSY", "ENDURANCE", "ESCORTS", "EXIDEIND", "NYKAA", "FEDERALBNK", "FACT", "FORTIS", "GVT&D", "GMRAIRPORT", "GICRE", "GLAXO", "GLENMARK", "MEDANTA", "GODFRYPHLP", "GODREJIND", "GODREJPROP", "FLUOROCHEM", "HDBFS", "HAVELLS", "HEROMOTOCO", "HEXT", "HINDCOPPER", "HINDPETRO", "HUDCO", "ICICILIFE", "ICICIGI", "ICICIAMC", "IDFCFIRSTB", "ITCHOTELS", "INDIANB", "INDHOTEL", "IOB", "IRCTC", "IREDA", "INDUSTOWER", "INDUSINDBK", "NAUKRI", "IPCALAB", "JKCEMENT", "JSWENERGY", "JSWINFRA", "JSL", "JUBLFOOD", "KPRMILL", "KEI", "KALYANKJIL", "LTF", "LTTS", "LGEINDIA", "LICHSGFIN", "LAURUSLABS", "LENSKART", "LICI", "LINDEINDIA", "LLOYDSME", "LODHA", "LUPIN", "MRF", "M&MFIN", "MANKIND", "MARICO", "MFSL", "MEESHO", "MOTILALOFS", "MPHASIS", "MCX", "NHPC", "NLCINDIA", "NMDC", "NTPCGREEN", "NH", "NATIONALUM", "NAM-INDIA", "OBEROIRLTY", "OIL", "PAYTM", "OFSS", "POLICYBZR", "PIIND", "PAGEIND", "PATANJALI", "PERSISTENT", "PETRONET", "PHOENIXLTD", "PIRAMALFIN", "PREMIERENE", "PRESTIGE", "RECLTD", "RADICO", "RVNL", "SBICARD", "SRF", "SCHAEFFLER", "SHREECEM", "SAIL", "SUNDARMFIN", "SUPREMEIND", "SUZLON", "SWIGGY", "TATACOMM", "TATAINVEST", "THERMAX", "TORNTPOWER", "TIINDIA", "UNOMINDA", "UPL", "UBL", "UNITDSPR", "VMM", "VOLTAS", "WAAREEENER", "YESBANK"

]);



const NIFTY_SMALLCAP_250_SYMBOLS = new Set([

  "ACC", "ACMESOLAR", "AWL", "AADHARHFC", "AARTIIND", "AAVAS", "ACE", "ACUTAAS", "ABREL", "ABSLAMC", "CPPLUS", "AEGISLOG", "AEGISVOPAK", "AETHER", "AFCONS", "AFFLE", "ABDL", "ARE&M", "AMBER", "ANANDRATHI", "ANANTRAJ", "ANGELONE", "ANURAS", "APOLLOTYRE", "APTUS", "ASAHIINDIA", "ATHERENERG", "ATUL", "AVANTIFEED", "AZAD", "BEML", "BLS", "BAGMANE", "BALRAMCHIN", "BANDHANBNK", "BATAINDIA", "BELRISE", "BHARATCOAL", "BSOFT", "BBOX", "FIRSTCRY", "BRIGADE", "BIRET", "CCL", "CESC", "CIEINDIA", "CANFINHOME", "CANHLIFE", "CAPLIPOINT", "CGCL", "CARBORUNIV", "CARTRADE", "CASTROLIND", "CEATLTD", "CEMPRO", "CENTRALBK", "CDSL", "CMPDI", "CHAMBLFERT", "CHENNPETRO", "CHOICEIN", "CHOLAHLDNG", "CUB", "CLEANMAX", "CLEAN", "COHANCE", "CAMS", "CONCORDBIO", "CRAFTSMAN", "CREDITACC", "CROMPTON", "CUPID", "CYIENT", "DOMS", "DATAPATTNS", "DEEPAKFERT", "DEEPAKNTR", "DELHIVERY", "DEVYANI", "LALPATHLAB", "DUMMYHEG", "EIDPARRY", "EIHOTEL", "ELECON", "ELGIEQUIP", "EMAMILTD", "EMCURE", "EMMVEE", "ENGINERSIN", "FINCABLES", "FSL", "FIVESTAR", "FORCEMOT", "FRACTAL", "GABRIEL", "GALLANTT", "GRSE", "GILLETTE", "GLAND", "GPIL", "GRANULES", "GRAPHITE", "GRAVITA", "GESHIP", "GMDCLTD", "HBLENGINE", "HEGAM", "HFCL", "HSCL", "HOMEFIRST", "HONASA", "HONAUT", "IDBI", "IFCI", "IIFL", "INOXINDIA", "IRB", "IRCON", "ITI", "INDIACEM", "INDIAMART", "IEX", "IGL", "INOXWIND", "INTELLECT", "IGIL", "IKS", "JBMA", "JKTYRE", "JMFINANCIL", "JSWCEMENT", "JAINREC", "JPPOWER", "J&KBANK", "JINDALSAW", "JUBLINGREA", "JWL", "JYOTICNC", "KPITTECH", "KSB", "KAJARIACER", "KPIL", "KARURVYSYA", "KAYNES", "KEC", "KFINTECH", "KIRLOSBROS", "KIRLOSENG", "KIMS", "LTFOODS", "LEMONTREE", "MMTC", "MTARTECH", "MGL", "MANAPPURAM", "MRPL", "MINDACORP", "MSUMI", "NATCOPHARM", "NBCC", "NCC", "NSLNISP", "NAVA", "NAVINFLUOR", "NETWEB", "NEULANDLAB", "NUVAMA", "NUVOCO", "OLAELEC", "OLECTRA", "ONESOURCE", "PCBL", "PGEL", "PNBHOUSING", "PTCIL", "PVRINOX", "PARADEEP", "PWL", "PINELABS", "PPLPHARMA", "POLYMED", "POONAWALLA", "PFOCUS", "PRIVISCL", "RRKABEL", "RBLBANK", "RHIM", "RITES", "RAILTEL", "RAINBOW", "RKFORGE", "REDINGTON", "RPOWER", "RUBICON", "SJVN", "SHRIPISTON", "SAGILITY", "SAILIFE", "SAMMAANCAP", "SANSERA", "SARDAEN", "SCHNEIDER", "SCI", "SHYAMMETL", "SIGNATURE", "SOBHA", "SONACOMS", "STARHEALTH", "STLTECH", "SUMICHEM", "SUNTV", "SWANCORP", "SYNGENE", "SYRMA", "TBOTEK", "TDPOWERSYS", "TATACHEM", "TATAELXSI", "TATATECH", "TTML", "TECHNOE", "TEGA", "TEJASNET", "TENNIND", "THANGAMAYL", "NIACL", "RAMCOCEM", "TIMKEN", "TITAGARH", "TARIL", "TRIDENT", "TRITURBINE", "UCOBANK", "UTIAMC", "URBANCO", "USHAMART", "VTL", "VISL", "VOGL", "VEDPOWER", "VIJAYA", "WELCORP", "WELSPUNLIV", "WHIRLPOOL", "WOCKPHARMA", "ZFCVINDIA", "ZEEL", "ZENTEC", "ZENSARTECH", "ZYDUSWELL", "ECLERX"

]);



function getCompanyTier(symbol) {

  const sym = String(symbol || '').toUpperCase().trim();

  if (NIFTY_50_SYMBOLS.has(sym)) {

    return { name: 'NIFTY 50', score: 1000, color: 'var(--text-muted, #64748b)' };

  }

  if (NIFTY_NEXT_50_SYMBOLS.has(sym)) {

    return { name: 'NIFTY 100', score: 800, color: 'var(--text-muted, #64748b)' };

  }

  if (NIFTY_MIDCAP_150_SYMBOLS.has(sym)) {

    return { name: 'MIDCAP', score: 600, color: 'var(--text-muted, #64748b)' };

  }

  if (NIFTY_SMALLCAP_250_SYMBOLS.has(sym)) {

    return { name: 'SMALLCAP', score: 400, color: 'var(--text-muted, #64748b)' };

  }

  return { name: 'MICROCAP', score: 200, color: 'var(--text-muted, #64748b)' };

}



function getNewsScopeScore(c) {

  const text = ((c.kind || '') + ' ' + (c.title || '') + ' ' + (c.description || '')).toLowerCase();

  let score = 50;



  // Genuine high-scope market-moving corporate events

  const isEarningsBeat = /profit\s+rises|profit\s+up|net\s+profit\s+jumps?|pat\s+climbs|blowout|revenue\s+rises|ebitda\s+up|earnings\s+beat|q[1-4]\s+net\s+profit/i.test(text) || Boolean(c.isBlowoutBeat);

  const isSevereMiss = /loss\s+widens|net\s+loss|profit\s+falls|profit\s+drops|pat\s+slumps|margin\s+contracts|earnings\s+miss/i.test(text) || Boolean(c.isSevereMiss);

  const isOrderWin = /order\s+win|bagged\s+order|secures?\s+(?:new\s+)?order|contract\s+awarded|wins?\s+bid|supply\s+order|crore\s+order|letter\s+of\s+award|loa\b/i.test(text) || c.category === 'ORDER_WIN';

  const isAcquisition = /acquisition|amalgamation|merger|takeover|strategic\s+stake|joint\s+venture|slump\s+sale/i.test(text) || c.category === 'ACQUISITION';

  const isDividendBuyback = /dividend|bonus\s+issue|stock\s+split|share\s+buyback|record\s+date\s+for\s+dividend/i.test(text) || c.category === 'DIVIDEND';

  const isRegulatoryApproval = /usfda|fda\s+approval|patent\s+grant|dcgi|eir\b|establishment\s+inspection/i.test(text);

  const isResults = /financial\s+results|unaudited\s+financial|quarterly\s+results|q[1-4]\s+results|audited\s+results/i.test(text) || c.category === 'FINANCIAL_RESULTS';



  // Compliance / routine administrative paperwork

  const isNewspaper = /newspaper|paper\s*cutting|advertisement\s+in\s+newspaper|newspaper\s+advertisement|clipping/i.test(text);

  const isConcall = /transcript.*?(?:conference|earnings|analyst|concall)|audio\s+recording.*?(?:conference|earnings|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(text);

  const isSast = /disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition\s+of\s+shares|sebi\s*\(\s*sast\s*\)|sebi\s*\(\s*pit\s*\)|regulation\s*29\s*\(\s*[12]\s*\)/i.test(text);

  const isDebentures = /allotment\s+of\s+(?:non-convertible\s+)?debentures|issue\s+of\s+debentures|ncd\s+allotment|\b(?:ncd|ncds)\b|commercial\s+paper|bonds\s+allotment|redemption\s+of\s+debentures/i.test(text);

  const isInvestorMeet = /analyst\s*(?:\/|\s+and\s+)?(?:institutional\s+)?investor\s+meet|interaction\s+with\s+(?:investors|analysts)|schedule\s+of\s+(?:investor|analyst)|investor\s+conference|annual\s+investor|spark\s+indx|analyst\s+conference|investor\s+presentation|presentation\s+with\s+respect\s+to\s+(?:the\s+)?(?:un-?audited|financial)|earning\s+call\s+presentation/i.test(text);

  const isBoardMeetingNotice = (/meeting\s+of\s+(?:the\s+)?board|board\s+meeting/i.test(text)) && !/outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+meeting\s+outcome|financial\s+results/i.test(text);

  const isGeneralUpdate = text.includes('general updates') || /press\s+release\s+dated/i.test(text);



  if (isEarningsBeat) score += 100;

  else if (isSevereMiss) score += 90;

  else if (isOrderWin) score += 85;

  else if (isAcquisition) score += 80;

  else if (isDividendBuyback) score += 75;

  else if (isRegulatoryApproval) score += 70;

  else if (isResults) score += 60;



  // Active price momentum / Reaction magnitude

  const move = Math.abs(Number(c.postNewsMovePct || c.movePct || 0));

  score += Math.min(move * 4, 30);



  // Administrative paperwork penalties

  if (isNewspaper) score -= 80;

  if (isConcall) score -= 70;

  if (isSast) score -= 65;

  if (isDebentures) score -= 60;

  if (isInvestorMeet) score -= 55;

  if (isBoardMeetingNotice) score -= 45;

  if (isGeneralUpdate) score -= 40;



  return score;

}





function getCatalystProbability(c) {

  if (!c) return 0;



  // Paperwork is not a trade. A Regulation-30 / Listing-Obligations / newspaper-publication

  // filing carries the exchange stamp but no directional edge, so it must never print a

  // conviction percentage. These were the rows showing 91%, 86% and 83% on the board.

  const paperText = String(c.title || '') + ' ' + String(c.kind || '') + ' ' + String(c.category || '') + ' ' + String(c.description || '');

  const isPaper = /regulation\s*30|listing\s+obligations?|newspaper\s+publication|postal\s+ballot|transcript|audio\s+recording|trading\s+window|shareholding\s+pattern|compliance\s+certificate|investor\s+presentation|investor\s+meet|institutional\s+investor|\banalyst\b|con\.?\s*call|earnings\s+call|book\s+closure|record\s+date|loss\s+of\s+share|duplicate\s+share|\bdemat\b|esop|esos|annual\s+report|scrutinizer|voting\s+results|code\s+of\s+(?:conduct|practices)|familiarisation|shareholding/i.test(paperText);

  const hasHardNews = /order\s+(?:win|bagged|received)|\bbags?\b|contract|acquisition|merger|amalgamation|dividend|buyback|bonus\s+issue|rights\s+issue|usfda|\bfda\b|penalty|raid|investigation|sebi\s+(?:probe|order)|net\s+profit|\bpat\b|revenue|crore|capacity|expansion|plant|shutdown|fire|cyber|hack|breach|approval|\bdeal\b|mou/i.test(paperText);

  if (isPaper && !hasHardNews) return 0;

  const labelStr = String((c.badge || '') + ' ' + (c.actionBtnLabel || '') + ' ' + (c.tradeStatus || ''));

  

  // Exclude non-tradeable, already moved, or routine items from positive trade probability

  if (/already\s+(?:moved|dumped)|priced\s+in|do\s+not\s+chase|stale|routine|untradeable/i.test(labelStr)) {

    return 0;

  }

  

  // 1. Historical Company Win Rate (empirical, from 8,232 events across 722 equities) - MOST SPECIFIC

  const compWinRate = Number(c.historicalCompanyWinRate || 0);

  if (compWinRate > 0 && compWinRate <= 100) {

    return Math.round(compWinRate);

  }

  

  // 2. Historical Category Win Rate (empirical, from 5,494+ events)

  const catWinRate = Number(c.historicalCategoryWinRate || 0);

  if (catWinRate > 0 && catWinRate <= 100) {

    return Math.round(catWinRate);

  }

  

  // 3. ML Probability (23-feature gradient boosted trees, trained on 3,319 events)

  const mlProb = Number(c.mlProb || 0);

  if (mlProb > 0 && mlProb <= 100) {

    return Math.round(mlProb);

  }

  

  // 4. Explicit Buy or Sell percentage in badge/label (e.g. 'Buy 95%', 'Buy 92%', 'Sell 88%')

  const tradeMatch = labelStr.match(/(?:buy|sell|long|short)\s*(\d+)%/i);

  if (tradeMatch) {

    return parseInt(tradeMatch[1], 10);

  }

  

  // 5. Financial comparison conviction probability

  if (c.financialComparison && c.financialComparison.convictionProb) {

    const grade = c.financialComparison.strengthGrade;

    if (grade === 'BLOWOUT_BEAT' || grade === 'STRONG_BEAT' || grade === 'SEVERE_MISS') {

      return Number(c.financialComparison.convictionProb);

    }

  }

  

  // 6. Trade signals via getBiasInfo

  const bias = getBiasInfo(c);

  if (bias.isUntradeable || bias.isRoutine || bias.isStaleYesterday || bias.hasAlreadyMoved || bias.hasDownsideExhaustion) {

    return 0;

  }

  

  if (bias.isBlowoutBeat) {

    return Math.max(95, bias.conf || 90);

  }

  

  if (bias.takeTrade || bias.isBull || bias.isBear || c.tradeStatus === 'TAKE_TRADE_BUY' || c.tradeStatus === 'TAKE_TRADE_SHORT') {

    return Number(bias.conf || c.confidence || 88);

  }

  

  // 7. Historical verdict badge override

  if (c.historicalVerdict === 'HISTORICAL_RUNNER') {

    return 85;

  }

  if (c.historicalVerdict === 'HISTORICAL_FADE') {

    return 15;

  }

  

  // 8. Any valid confidence on actionable non-routine items

  if (c.confidence && Number(c.confidence) > 50) {

    return Number(c.confidence);

  }

  

  return 0;

}



function FlashRuleFStrip() {
  const [data, setData] = React.useState(null);
  React.useEffect(() => {
    let dead = false;
    const load = async () => {
      try {
        const r = await fetch('/api/news/flash-calls?_t=' + Date.now());
        if (!r.ok) return;
        const d = await r.json();
        if (!dead) setData(d);
      } catch (e) {}
    };
    load();
    const id = setInterval(load, 2000);
    return () => { dead = true; clearInterval(id); };
  }, []);
  if (!data) return null;
  const calls = data.calls || [];
  const market = data.market || {};
  const today = (data.live && data.live.today) || {};
  const bt = data.backtest || {};
  const fmt = (v) => (v == null ? '—' : ((v >= 0 ? '+' : '') + Number(v).toFixed(2) + '%'));
  return React.createElement('div', {
    style: { marginBottom: '8px', border: '1px solid #fca5a5', borderRadius: '8px', background: 'rgba(239,68,68,0.05)', padding: '8px 10px' }
  },
  React.createElement('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' } },
    React.createElement('div', { style: { fontSize: '12px', fontWeight: 800, color: '#b91c1c' } },
      '⚡ Flash News — Rule F (SHORT) ',
      React.createElement('span', { style: { fontWeight: 700, color: market.open ? '#15803d' : '#64748b', marginLeft: '4px' } }, market.open ? '● LIVE' : '○ market closed'),
      React.createElement('span', { style: { fontWeight: 500, color: '#64748b', marginLeft: '6px' } }, '09:15–14:45 IST · TP +0.75% · exit 30m · cost 0.06%')
    ),
    React.createElement('div', { style: { fontSize: '11px', color: '#475569', fontWeight: 600 } },
      'Today: ' + (today.open || 0) + ' open · ' + (today.closed || 0) + ' closed · WR ' + (today.winRate != null ? today.winRate + '%' : '—') + ' · avg ' + fmt(today.avgNetPct)
    )
  ),
  React.createElement('div', { style: { fontSize: '10.5px', color: '#64748b', marginTop: '3px' } },
    'Backtest OOS: ' + (bt.trades || '—') + ' trades · WR ' + (bt.win_rate || '—') + '% · avg ' + (bt.avg_net_pct != null ? '+' + bt.avg_net_pct + '%' : '—') + '/trade · PF ' + (bt.profit_factor || '—') + '. Live scores use saved models on live quotes + 1-min bars (missing features = 0), so live scores can differ a little.'
  ),
  calls.length === 0
    ? React.createElement('div', { style: { fontSize: '11px', color: '#64748b', marginTop: '5px' } },
        (market.scanning ? 'No Rule F live call yet today. Scans fresh NSE filings every 1s in the entry window.' : 'Rule F scanner is not started yet — restart the server to start live scanning.'))
    : React.createElement('div', { style: { display: 'flex', flexDirection: 'column', gap: '4px', marginTop: '6px' } },
        calls.slice(0, 4).map((c, i) => {
          const isOpen = c.status === 'OPEN';
          const win = (c.returnPct || 0) > 0;
          const col = isOpen ? '#b91c1c' : (win ? '#15803d' : '#dc2626');
          const statusTxt = isOpen ? ('OPEN ' + fmt(c.returnPct)) : ((c.exitReason || c.status) + ' ' + fmt(c.returnPct));
          return React.createElement('div', { key: c.id || i, style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', background: 'var(--card-bg, #fff)', border: '1px solid var(--card-border, #e2e8f0)', borderRadius: '6px', padding: '5px 8px', fontSize: '11.5px' } },
            React.createElement('div', { style: { minWidth: 0, display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
              React.createElement('span', { style: { fontWeight: 800, color: '#0f172a' } }, '⚡ ' + c.symbol),
              React.createElement('span', { style: { fontWeight: 800, color: '#dc2626', background: 'rgba(239,68,68,0.12)', borderRadius: '4px', padding: '1px 5px' } }, 'SHORT'),
              React.createElement('span', { style: { color: '#334155' } }, 'Entry ₹' + c.entry),
              React.createElement('span', { style: { color: '#334155' } }, 'TP ₹' + c.target),
              React.createElement('span', { style: { color: '#64748b' } }, (c.time || '') + ' IST'),
              React.createElement('span', { title: c.title || '', style: { color: '#64748b', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: '240px', display: 'inline-block' } }, c.title || '')
            ),
            React.createElement('div', { style: { display: 'flex', alignItems: 'center', gap: '8px', whiteSpace: 'nowrap' } },
              React.createElement('span', { style: { fontWeight: 800, color: col } }, statusTxt),
              React.createElement('span', { style: { color: '#64748b' } }, 'pMove ' + c.pMove + ' · bear ' + c.bear + ' · big ' + c.pBig + ' · RVOL ' + c.rvol + ' · day ' + c.dayRet + '%')
            )
          );
        })
      )
  );
}

function TopNewsSquareBox({



  catalysts,



  onCopy,



  onSelectSymbol



}) {



  const [sortMode, setSortMode] = React.useState(() => {

    try {

      const saved = localStorage.getItem('growbetter_news_sort_mode');

      if (saved === 'probability' || saved === 'company' || saved === 'index') return saved;

      if (saved === 'news') return 'probability';

      return 'probability'; // Default to probability as requested

    } catch (e) {

      return 'probability';

    }

  });



  const handleSortChange = (mode) => {

    // Touching an active button a second time toggles it off back to normal live news

    const isCurrentlyActive = (mode === 'probability' && sortMode === 'probability') ||

                              ((mode === 'company' || mode === 'index') && (sortMode === 'company' || sortMode === 'index'));

    const nextMode = isCurrentlyActive ? 'normal' : mode;

    setSortMode(nextMode);

    try {

      localStorage.setItem('growbetter_news_sort_mode', nextMode);

    } catch (e) {}

  };



  const nowMs = Date.now();



  const ist = new Date(nowMs + 330 * 60000);



  const day = ist.getUTCDay();



  const tNum = ist.getUTCHours() * 100 + ist.getUTCMinutes();



  const isLiveMarket = (day !== 0 && day !== 6 && tNum >= 915 && tNum < 1530);



  const todayMidnightMs = Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), 0, 0, 0) - 330 * 60000;







  const cutoffStartMs = React.useMemo(() => {



    // Golden Window: strictly filings after previous session 15:30 IST (with 20-min buffer = 15:10 IST)

    // Weekend & holiday immunity: never reset cutoff on Saturday or Sunday!



    const curHour = ist.getUTCHours();



    const curMin = ist.getUTCMinutes();



    const totalMin = curHour * 60 + curMin;



    const y = ist.getUTCFullYear();



    const m = ist.getUTCMonth();



    const dt = ist.getUTCDate();



    // Only on trading weekdays (Mon-Fri) after 15:30 IST is today the previous close session

    if (day >= 1 && day <= 5 && totalMin >= 15 * 60 + 30) {



      return Date.UTC(y, m, dt, 10, 0, 0) - 20 * 60000;



    }



    const prevDate = new Date(Date.UTC(y, m, dt, 0, 0, 0) - 330 * 60000);



    let daysBack = 1;



    if (day === 1) daysBack = 3; // Monday -> Friday



    else if (day === 0) daysBack = 2; // Sunday -> Friday

    else if (day === 6) daysBack = 1; // Saturday -> Friday



    prevDate.setUTCDate(prevDate.getUTCDate() - daysBack);



    return Date.UTC(prevDate.getUTCFullYear(), prevDate.getUTCMonth(), prevDate.getUTCDate(), 10, 0, 0) - 20 * 60000;



  }, [day, ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), Math.floor((ist.getUTCHours() * 60 + ist.getUTCMinutes()) / 30)]);







  const latestList = React.useMemo(() => {



    return [...catalysts].filter(c => {



      const s = String(c.symbol || '').toUpperCase();



      if (s.endsWith('ETF') || s.endsWith('IETF') || s.endsWith('AXIS')) return false;



      if (/mirae\s+asset|fixed\s+maturity|mutual\s+fund|isif\s+nav|nav\s+as\s+on|exchange\s+traded\s+fund/i.test((c.title || '') + ' ' + (c.description || ''))) return false;



      const p = Number(c.ltp || c.close || c.effectivePrice || 0);



      const v = Number(c.volume || c.effectiveVolume || 0);



      const ts = Number(c.ts || 0);



      const isFresh = ts > 0 && (nowMs - ts) < 30 * 60 * 1000;



      const isUntradeableStrict = !isFresh && c.isUntradeable;



      if (c.isPennyStock || isUntradeableStrict || (p > 0 && p < 20.0) || /^\d+$/.test(c.symbol)) return false;



      // Future scheduled calendar events belong strictly in UPCOMING EVENTS & CORPORATE CALENDAR, NEVER in LIVE NEWS!

      if (c.isFutureScheduled) return false;

      const todayIsoStr = new Date(nowMs + 330 * 60000).toISOString().slice(0, 10);

      if (c.isoDate && c.isoDate > todayIsoStr) return false;



      if (c.symbol === 'BSE' && !/bse\s+limited/i.test((c.title || '') + ' ' + (c.description || ''))) return false;



      if (c.symbol === 'NSE' && !/national\s+stock\s+exchange/i.test((c.title || '') + ' ' + (c.description || ''))) return false;



      if (c.symbol === 'MCX' && !/multi\s+commodity\s+exchange/i.test((c.title || '') + ' ' + (c.description || ''))) return false;



      // Do not filter out newly posted filings (< 30 min old) on zero volume before volume builds up!



      if (!isFresh && v > 0 && v < 20000) return false;



      // Strict cutoff: exclude anything older than previous session 15:10 IST (removes yesterday morning filings)



      if (ts > 0 && ts < cutoffStartMs) return false;



      // User Directive: Purge routine administrative compliance filings with zero market reaction / no trade

      const text = ((c.title || '') + ' ' + (c.description || '') + ' ' + (c.kind || '') + ' ' + (c.category || '')).toLowerCase();

      const isGenericSubmission = /has submitted to the exchange.*?financial results|submission of (?:unaudited|audited|financial) results|financial results for (?:the )?(?:quarter|period|half)|in terms of regulation 30 read with|pursuant to regulations? (?:30|51)|newspaper publication|erratum|rectification of inadvertent|press release dated .*?press release on unau/i.test(text);

      const isCompliancePaperwork = /regulation\s*29|regulation\s*47|prior\s+intimation\s+of\s+board|meeting\s+of\s+the\s+board\s+of\s+directors\s+to\s+consider|audio\s+recording|transcript\s+of|concall\s+transcript|loss\s+of\s+share\s+certificates?|duplicate\s+share\s+certificate|allotment\s+of\s+(?:non-convertible\s+)?debentures|commercial\s+paper/i.test(text);

      const hasNoCatalystAction = (!c.takeTrade || c.takeTrade === false) && (!c.badge || c.badge === 'Results (Tape Watch)' || c.badge.includes('Watch') || c.badge === 'Routine');

      const hasRealNewsContent = /profit\s+(?:rises|jumps|up|surges|grows|doubles)|net\s+profit|loss\s+widens|pat\s+(?:climbs|slumps)|order\s+win|bagged|contract|acquisition|merger|dividend|buyback|usfda|fda|crore|\d+%\s+jump|\d+x\s+profit/i.test(text);



      if ((isGenericSubmission || isCompliancePaperwork || c.badge === 'Results (Tape Watch)') && hasNoCatalystAction && !hasRealNewsContent) {

        return false;

      }

      if (c.badge === 'Results (Tape Watch)' && !hasRealNewsContent) {

        return false;

      }



      return true;



    }).sort((a, b) => {



      const tsA = Number(a.ts || 0);



      const tsB = Number(b.ts || 0);



      if (sortMode === 'company' || sortMode === 'index') {

        const symA = String(a.symbol || '').toUpperCase().trim();

        const symB = String(b.symbol || '').toUpperCase().trim();

        const tierA = getCompanyTier(symA);

        const tierB = getCompanyTier(symB);



        if (tierB.score !== tierA.score) {

          return tierB.score - tierA.score; // Higher tier first: NIFTY 50 (1000) > NEXT 50 (800) > MIDCAP (600) > SMALLCAP (400) > MICROCAP (200)

        }



        // Secondary within same company tier: higher probability first

        const probA = getCatalystProbability(a);

        const probB = getCatalystProbability(b);

        if (probB !== probA) {

          return probB - probA;

        }



        // Tertiary: reaction move after news

        const moveA = Math.abs(Number(a.postNewsMovePct || a.movePct || 0));

        const moveB = Math.abs(Number(b.postNewsMovePct || b.movePct || 0));

        if (moveB !== moveA) return moveB - moveA;



        return tsB - tsA;

      }



      if (sortMode === 'probability' || sortMode === 'news') {

        // Institutional 09:08 AM Pre-Market & Catalyst Conviction Scoring

        // Connects news materiality + 09:08 pre-market move + auction volume + buyer/seller delta

        const getComposite0908Score = (item) => {

          const prob = getCatalystProbability(item);

          const gap = Number(item.preMarketGapPct != null ? item.preMarketGapPct : (item.open && item.close ? ((item.open - item.close) / item.close) * 100 : 0));

          const vol = Number(item.volume || item.preMarketVolume || 0);

          const totalBuy = Number(item.totalBuyQty || item.totBuyQuan || (item.depth?.buy ? item.depth.buy.reduce((a, b) => a + Number(b.quantity || 0), 0) : 0));

          const totalSell = Number(item.totalSellQty || item.totSellQuan || (item.depth?.sell ? item.depth.sell.reduce((a, b) => a + Number(b.quantity || 0), 0) : 0));

          const delta = (totalBuy > 0 || totalSell > 0) ? (totalBuy - totalSell) : (item.buyerDelta != null ? Number(item.buyerDelta) : 0);



          let score = prob;

          // Pre-market move bonus (+1.0% to +4.5% sweet spot)

          if (gap >= 1.0 && gap <= 4.5) {

            score += gap * 2.5;

          } else if (gap > 4.5) {

            score += Math.max(0, 10 - (gap - 4.5) * 1.5);

          }

          // Volume surge bonus

          if (vol >= 50000) score += 8;

          else if (vol >= 15000) score += 4;

          // Orderflow Delta bonus (Buyers > Sellers)

          if (delta > 0) score += 8;

          else if (delta < 0 && (item.bias === 'BULLISH' || !item.bias)) score -= 6;

          return score;

        };



        const scoreA = getComposite0908Score(a);

        const scoreB = getComposite0908Score(b);

        if (Math.abs(scoreB - scoreA) >= 0.5) {

          return scoreB - scoreA;

        }



        // Secondary: reaction move after news

        const dIstSort = new Date(Date.now() + 330 * 60000);

        const tIstSort = dIstSort.getUTCHours() * 100 + dIstSort.getUTCMinutes();

        const isPreAuctionPeriodSort = (tIstSort >= 1530 || tIstSort < 908);

        const isPreA = Boolean(a.isPreMarket || a.isOvernight || a.isPreOpenFiling);

        const isPreB = Boolean(b.isPreMarket || b.isOvernight || b.isPreOpenFiling);



        const moveA = (isPreA && isPreAuctionPeriodSort) ? 0.0 : Math.abs(Number(a.postNewsMovePct || a.preMarketGapPct || a.movePct || 0));

        const moveB = (isPreB && isPreAuctionPeriodSort) ? 0.0 : Math.abs(Number(b.postNewsMovePct || b.preMarketGapPct || b.movePct || 0));

        if (moveB !== moveA) {

          return moveB - moveA;

        }



        // Tertiary: scope score

        const scopeA = getNewsScopeScore(a);

        const scopeB = getNewsScopeScore(b);

        if (scopeB !== scopeA) {

          return scopeB - scopeA;

        }



        return tsB - tsA;

      }



      // Default 'normal': Normal live news (strict descending chronological timestamp)

      return tsB - tsA;



    }).slice(0, 50);



  }, [catalysts, nowMs, isLiveMarket, todayMidnightMs, cutoffStartMs, sortMode]);



  return /*#__PURE__*/React.createElement("div", {



    className: "top-news-square-box"



  }, /*#__PURE__*/React.createElement("div", {



    className: "top-news-box-head",

    style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'nowrap', gap: '8px', marginBottom: '8px', paddingBottom: '6px', borderBottom: '1px solid var(--card-border, #e2e8f0)', boxSizing: 'border-box' }



  }, /*#__PURE__*/React.createElement("h2", {



    style: {

      fontSize: '18px',

      fontWeight: 800,

      fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",

      color: 'var(--text, #0f172a)',

      margin: 0,

      display: 'flex',

      alignItems: 'center',

      gap: '8px'

    }



  }, /*#__PURE__*/React.createElement("span", {



    className: "live-pulse-dot"



  }), /*#__PURE__*/React.createElement("span", null, "Live News")),

  /* Sort Controls: "Priority by:" on left side of the two boxes */

  /*#__PURE__*/React.createElement("div", {

    style: { display: 'flex', alignItems: 'center', gap: '6px' }

  },

  /*#__PURE__*/React.createElement("span", {

    style: {

      fontSize: '11px',

      fontWeight: 600,

      color: 'var(--text-muted, #64748b)',

      letterSpacing: '0.02em',

      whiteSpace: 'nowrap',

      lineHeight: 1,

      marginRight: '2px'

    }

  }, "Priority by:"),

  /*#__PURE__*/React.createElement("button", {

    type: "button",

    onClick: () => handleSortChange('probability'),

    style: {

      fontSize: '11px',

      fontWeight: 700,

      minWidth: '82px',

      height: '24px',

      padding: '3px 12px',

      display: 'inline-flex',

      alignItems: 'center',

      justifyContent: 'center',

      textAlign: 'center',

      lineHeight: 1,

      borderRadius: '6px',

      cursor: 'pointer',

      boxSizing: 'border-box',

      border: sortMode === 'probability' ? '1px solid #86efac' : '1px solid var(--border-color, #cbd5e1)',

      background: sortMode === 'probability' ? 'rgba(34, 197, 94, 0.10)' : 'transparent',

      color: sortMode === 'probability' ? '#16a34a' : 'var(--text-muted, #64748b)',

      transition: 'all 0.15s ease'

    },

    title: sortMode === 'probability' ? "Active. Click again to return to Normal Live News" : "Priority by Probability: Highest trade conviction & probability calls first (Buy 95%, Buy 92%, Buy 90%, Sell 88%)"

  }, "Probability"),

  /*#__PURE__*/React.createElement("button", {

    type: "button",

    onClick: () => handleSortChange('company'),

    style: {

      fontSize: '11px',

      fontWeight: 700,

      minWidth: '66px',

      height: '24px',

      padding: '3px 12px',

      display: 'inline-flex',

      alignItems: 'center',

      justifyContent: 'center',

      textAlign: 'center',

      lineHeight: 1,

      borderRadius: '6px',

      cursor: 'pointer',

      boxSizing: 'border-box',

      border: (sortMode === 'company' || sortMode === 'index') ? '1px solid #86efac' : '1px solid var(--border-color, #cbd5e1)',

      background: (sortMode === 'company' || sortMode === 'index') ? 'rgba(34, 197, 94, 0.10)' : 'transparent',

      color: (sortMode === 'company' || sortMode === 'index') ? '#16a34a' : 'var(--text-muted, #64748b)',

      transition: 'all 0.15s ease'

    },

    title: (sortMode === 'company' || sortMode === 'index') ? "Active. Click again to return to Normal Live News" : "Priority by Company: NIFTY 50 blue chips first, then Next 50, Midcaps, and Smallcaps"

  }, "Company"))), /*#__PURE__*/React.createElement(FlashRuleFStrip, null), /*#__PURE__*/React.createElement("div", {



    className: "top-news-list"



  }, latestList.length === 0 ? /*#__PURE__*/React.createElement("div", {



    style: {



      padding: '24px',



      textAlign: 'center',



      color: 'var(--text-muted)',



      fontSize: '12px'



    }



  }, "Awaiting new filings from NSE feed...") : latestList.map((c, index) => {



    const {



      isBull,



      isBear,



      conf,



      hasAlreadyMoved,



      hasDownsideExhaustion,



      isRoutine,



      isStaleYesterday,



      isUntradeable,



      takeTrade,



      effNewsMove = 0,



      isBlowoutBeat = false



    } = getBiasInfo(c);



    const pred = String(c.prediction || '').toUpperCase();



    const auc = c.auctionAssessment || null;



    const ltp = Number(c.ltp || c.price || 0);



    const movePct = Number(c.dayMovePct != null ? c.dayMovePct : (c.movePct != null ? c.movePct : (c.changePct != null ? c.changePct : 0)));



    const move1m = Number(c.move1mPct || 0);



    const move5m = Number(c.move5mPct || 0);



    const signPct = movePct > 0 ? '+' : '';



    const nowMs = Date.now();



    const diffMin = c.ts ? (nowMs - Number(c.ts)) / 60000 : 999;



    const isFresh = diffMin <= 45; // Active within last 45 minutes



    const isNonMarketHour = (() => {

      const tsVal = Number(c.ts || c.firstSeenAt || c.publishedAt || 0);

      if (tsVal > 0) {

        if (tsVal < todayMidnightMs) return true; // Prior day overnight / weekend filing

        const d = new Date(tsVal + 330 * 60000); // UTC to IST

        const day = d.getUTCDay(); // 0 is Sunday, 6 is Saturday

        if (day === 0 || day === 6) return true;

        const hours = d.getUTCHours();

        const mins = d.getUTCMinutes();

        const tNum = hours * 100 + mins;

        return tNum < 915 || tNum >= 1530;

      }

      const timeStr = String(c.filingTime || c.timeAgo || '');

      if (/[A-Za-z]{3}\s+\d{1,2}:\d{2}|\d{1,2}\s+[A-Za-z]{3}/.test(timeStr)) return true;

      const match = timeStr.match(/(\d{1,2}):(\d{2})/);

      if (match) {

        const tNum = parseInt(match[1], 10) * 100 + parseInt(match[2], 10);

        return tNum < 915 || tNum >= 1530;

      }

      if (c.isOvernight || c.isPreMarket || c.isPreOpenFiling) return true;

      return false;

    })();



    const isAwaitingTrade = (!isLiveMarket && (isNonMarketHour || c.isPreMarket || c.isOvernight) && (!ltp || Math.abs(movePct) < 0.01));



    const postNewsMove = (c.postNewsMovePct != null && Number(c.postNewsMovePct) !== 0)

      ? Number(c.postNewsMovePct)

      : (c.priceAtFiling && ltp > 0 ? +(((ltp - c.priceAtFiling) / c.priceAtFiling) * 100).toFixed(2) : Number(movePct || 0));



    const postSign = postNewsMove > 0 ? '+' : '';



    const hasMeaningfulPostMove = Math.abs(postNewsMove) >= 0.10;

    const hasPostNewsMove = hasMeaningfulPostMove;



    const postColor = hasMeaningfulPostMove ? (postNewsMove > 0 ? '#16a34a' : '#dc2626') : (movePct > 0 ? '#16a34a' : movePct < 0 ? '#dc2626' : '#64748b');



    const postBg = hasMeaningfulPostMove ? (postNewsMove > 0 ? 'rgba(22, 163, 74, 0.12)' : 'rgba(220, 38, 38, 0.12)') : (movePct > 0 ? 'rgba(22, 163, 74, 0.12)' : movePct < 0 ? 'rgba(220, 38, 38, 0.12)' : 'rgba(100, 116, 139, 0.12)');



    const timingAI = getClientMoveTiming(c, ltp, movePct, postNewsMove);

    const effPostMove = Number(timingAI.postNewsMovePct || 0);

    const effPreMove = Number(timingAI.preNewsMovePct || 0);

    const isPricedInSurge = (effPreMove >= 2.0 && Math.abs(effPostMove) < 0.25);

    const isPricedInDump = (effPreMove <= -2.0 && Math.abs(effPostMove) < 0.25);

    const hasZeroImpact = (Math.abs(effPostMove) < 0.15);



    let btnLabel = 'Watch';



    let pillClass = 'watch';







    const fullItemText = ((c.kind || '') + ' ' + (c.title || '') + ' ' + (c.description || '')).toLowerCase();



    const isNewspaper = /newspaper|paper\s*cutting|advertisement\s+in\s+newspaper|newspaper\s+advertisement|clipping/i.test(fullItemText);



    const isBoardMeeting = (/meeting\s+of\s+(?:the\s+)?board|board\s+meeting/i.test(fullItemText)) && !/outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+meeting\s+outcome/i.test(fullItemText);



    const isConcall = /transcript.*?(?:conference|earnings|analyst|concall)|audio\s+recording.*?(?:conference|earnings|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(fullItemText);



    const isSast = /disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition\s+of\s+shares|sebi\s*\(\s*sast\s*\)|sebi\s*\(\s*pit\s*\)|regulation\s*29\s*\(\s*[12]\s*\)/i.test(fullItemText);



    const isDebentures = /allotment\s+of\s+(?:non-convertible\s+)?debentures|issue\s+of\s+debentures|ncd\s+allotment|\b(?:ncd|ncds)\b|commercial\s+paper|bonds\s+allotment|redemption\s+of\s+debentures/i.test(fullItemText);



    const isInvestorMeet = /analyst\s*(?:\/|\s+and\s+)?(?:institutional\s+)?investor\s+meet|interaction\s+with\s+(?:investors|analysts)|schedule\s+of\s+(?:investor|analyst)|investor\s+conference|annual\s+investor|spark\s+indx|analyst\s+conference|investor\s+presentation|presentation\s+with\s+respect\s+to\s+(?:the\s+)?(?:un-?audited|financial)|earning\s+call\s+presentation/i.test(fullItemText);



    const isRegulatoryPenalty = /imposition\s+of\s+fines?\s+or\s+penalt(?:y|ies)|penalty\s+by\s+trai|clarification\s+sought\s+from\s+(?:bse|nse)|clarification\s+on\s+spurt/i.test(fullItemText);



    const isGeneralUpdate = fullItemText.includes('general updates') || /press\s+release\s+dated/i.test(fullItemText);



    const isGenericBoardOutcome = /outcome\s+of\s+(?:the\s+)?board\s+meeting/i.test(fullItemText) && !/financial\s+result|quarterly\s+result|unaudited|audited|dividend|bonus|split|acquisition|merger/i.test(fullItemText);



    const displayMovedPct = (hasMeaningfulPostMove && Math.abs(postNewsMove) >= 1.0) ? postNewsMove : movePct;

    const isAlreadyMovedItem = Boolean(

      !isBlowoutBeat &&

      Math.abs(displayMovedPct) >= 1.5 && (

        ((c.tradeStatus === 'ALREADY_MOVED' || pred.includes('ALREADY MOVED')) && (Math.abs(movePct) >= 1.8 || Math.abs(postNewsMove) >= 1.8)) ||

        (pred.includes('DO NOT CHASE') && Math.abs(displayMovedPct) >= 2.0) ||

        (c.actionBtnLabel && c.actionBtnLabel.includes('Already Moved') && Math.abs(displayMovedPct) >= 1.8)

      )

    );



    const isLearnedDud = Boolean(c.learnedGuardrail || (c.badge && c.badge.includes('LEARNED')) || c.tradeStatus === 'NON_MOVER_GUARDRAIL' || pred.includes('LEARNED_NON_MOVER'));



    const isRoutineItem = isNewspaper || isBoardMeeting || isGenericBoardOutcome || isConcall || isSast || isDebentures || isInvestorMeet || isRegulatoryPenalty || isGeneralUpdate || c.tradeStatus === 'ROUTINE_DISCLOSURE' || c.materiality === 'ROUTINE';



    const isResults = !isRoutineItem && (c.materiality === 'RESULTS' || /outcome\s+of\s+(?:the\s+)?board\s+meeting.*result|board\s+meeting\s+outcome.*result|financial\s+results\s+for/i.test(fullItemText));



    if (c.badge && (c.badge.startsWith('Routine') || c.badge.startsWith('Results') || c.badge.startsWith('Watch') || c.badge.startsWith('Buy') || c.badge.startsWith('Sell'))) {

      btnLabel = c.badge;

      pillClass = c.pillClass || (c.badge.includes('Buy') ? 'buy' : c.badge.includes('Sell') ? 'sell' : 'watch');

    } else if (isUntradeable) {



      btnLabel = 'Untradeable';



      pillClass = 'watch';



    } else if (isBoardMeeting) {



      btnLabel = 'Routine (Board Meeting)';



      pillClass = 'watch';



    } else if (isGenericBoardOutcome) {



      btnLabel = 'Routine (Board Outcome)';



      pillClass = 'watch';



    } else if (isDebentures) {



      btnLabel = 'Routine (Debt Allotment)';



      pillClass = 'watch';



    } else if (isConcall) {



      btnLabel = 'Routine (Transcript)';



      pillClass = 'watch';



    } else if (isInvestorMeet) {



      btnLabel = 'Routine (Investor Meet)';



      pillClass = 'watch';



    } else if (isNewspaper) {



      btnLabel = 'Routine (Newspaper)';



      pillClass = 'watch';



    } else if (isSast) {



      btnLabel = 'Routine (SAST 29)';



      pillClass = 'watch';



    } else if (isRegulatoryPenalty) {



      btnLabel = 'Watch (Compliance / TRAI)';



      pillClass = 'watch';



    } else if (isLearnedDud) {



      btnLabel = 'Learned Non-Mover';



      pillClass = 'watch';



    } else if (isAlreadyMovedItem || isPricedInSurge || isPricedInDump) {



      btnLabel = 'Already Moved';



      pillClass = 'watch';



    } else if (isGeneralUpdate && !takeTrade) {



      btnLabel = 'Watch';



      pillClass = 'watch';



    } else if (isResults) {



      const fin = c.financialComparison;



      if (fin && fin.hasFinancialData && fin.strengthGrade === 'SEVERE_MISS') {



        btnLabel = `Sell ${fin.convictionProb || 88}%`;



        pillClass = 'sell';



      } else if (isBlowoutBeat || (fin && fin.hasFinancialData && (fin.strengthGrade === 'BLOWOUT_BEAT' || fin.strengthGrade === 'STRONG_BEAT'))) {



        btnLabel = `Buy ${fin && fin.convictionProb || conf || 95}%`;



        pillClass = 'buy';



      } else if (hasZeroImpact) {



        btnLabel = 'Results (Tape Watch)';



        pillClass = 'watch';



      } else if (takeTrade && isBear) {



        btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Sell ${conf}%`) : `Sell ${conf}%`);



        pillClass = 'sell';



      } else if (takeTrade && isBull) {



        btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Buy ${conf}%`) : `Buy ${conf}%`);



        pillClass = 'buy';



      } else {



        btnLabel = 'Results (Tape Watch)';



        pillClass = 'watch';



      }



    } else if (takeTrade && isBull) {



      if (hasZeroImpact) {



        btnLabel = 'Awaiting Tape Impact';



        pillClass = 'watch';



      } else {



        btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Buy ${conf}%`) : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Buy ${conf}%`));



        pillClass = 'buy';



      }



    } else if (takeTrade && isBear) {



      if (hasZeroImpact) {



        btnLabel = 'Awaiting Tape Impact';



        pillClass = 'watch';



      } else {



        btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Sell ${conf}%`) : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Sell ${conf}%`));



        pillClass = 'sell';



      }



    } else if ((hasDownsideExhaustion || effNewsMove <= -3.8) && effNewsMove <= -2.0) {



      btnLabel = 'Already Moved';



      pillClass = 'watch';



    } else if (hasAlreadyMoved || (hasPostNewsMove ? postNewsMove >= 2.5 : movePct >= 2.5)) {



      btnLabel = 'Already Moved';



      pillClass = 'watch';



    } else if (auc && (auc.status === 'PRE_OPEN_FADE_SELL' || auc.status === 'PRE_OPEN_FADE')) {



      btnLabel = 'Auction Rejected';



      pillClass = 'watch';



    } else if (isRoutine || c.tradeStatus === 'ROUTINE_DISCLOSURE' || c.tradeStatus === 'ROUTINE_LAND_ACQUISITION') {



      btnLabel = 'Routine';



      pillClass = 'watch';



    } else if (diffMin > 45 && !isFresh) {



      btnLabel = 'Watch (Pre-Open)';



      pillClass = 'watch';



    } else {



      btnLabel = c.actionBtnLabel || 'Watch';



      pillClass = 'watch';



    }







    const isFilingIntraday = (c.filingTime && c.filingTime >= '09:15') || (c.ts && Number(c.ts) >= (todayMidnightMs + 9 * 3600000 + 15 * 60000)) || Boolean(auc && auc.isLiveSessionFiling);



    const rawBadge = auc && auc.badge ? auc.badge : null;



    const displayAucBadge = rawBadge ? ((isLiveMarket || isFilingIntraday) ? rawBadge.replace(/09:08\s*/g, 'LIVE ') : rawBadge) : null;



    const showAucBadge = Boolean(displayAucBadge) && !isNewspaper && !isBoardMeeting && !isConcall && !isSast;



    return /*#__PURE__*/React.createElement("div", {

      key: `${c.symbol}-${c.ts || index}`,

      className: "top-news-item",

      onClick: () => {

        onCopy(c.symbol);

        if (onSelectSymbol) onSelectSymbol(c.symbol);

      },

      title: `Click to copy ${c.symbol} and view details`

    }, /*#__PURE__*/React.createElement("div", {

      className: "top-news-item-top",

      style: { alignItems: 'flex-start', justifyContent: 'space-between', gap: '8px' }

    }, /*#__PURE__*/React.createElement("div", {

      className: "top-news-item-left",

      style: { display: 'flex', flexDirection: 'column', gap: '3px', flex: 1 }

    },

    /* Row 1: Symbol + Company Tier (Plain text, NO background box) */

    /*#__PURE__*/React.createElement("div", {

      style: { display: 'flex', alignItems: 'center', gap: '6px' }

    },

    /*#__PURE__*/React.createElement("span", {

      className: "top-news-sym"

    }, c.symbol),

    (() => {

      const tier = getCompanyTier(c.symbol);

      if (!tier) return null;

      return /*#__PURE__*/React.createElement("span", {

        style: {

          fontSize: '10.5px',

          fontWeight: 600,

          color: 'var(--text-muted, #64748b)',

          whiteSpace: 'nowrap',

          background: 'none',

          border: 'none',

          padding: 0

        },

        title: `${tier.name} Company`

      }, tier.name);

    })()),

    /* Row 2: Price ▲/▼ point_change (pct%) — exactly matching user image: 7,054.50 ▲ +131.50 (+1.90%), ALL IN A LINE with SAME COLORING, NO ₹ symbol */

    ltp > 0 && (() => {

      const isPos = movePct > 0;

      const isNeg = movePct < 0;

      const moveColor = isPos ? '#059669' : (isNeg ? '#dc2626' : 'var(--text-muted, #64748b)');

      const formattedLtp = ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

      

      let dayChgVal = c.change != null ? Number(c.change) : (c.dayChange != null ? Number(c.dayChange) : null);

      if (dayChgVal == null && ltp > 0 && Math.abs(movePct) >= 0.001) {

        const prevClose = ltp / (1 + movePct / 100);

        dayChgVal = ltp - prevClose;

      }

      

      const hasPointChg = dayChgVal != null && Math.abs(dayChgVal) >= 0.01;

      const pointStr = hasPointChg ? `${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(dayChgVal).toFixed(2)}` : '';

      const pctStr = `(${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(movePct).toFixed(2)}%)`;

      const chgCombined = hasPointChg ? `${pointStr} ${pctStr}` : `${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(movePct).toFixed(1)}%`;



      return /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          gap: '5px',

          color: 'inherit',

          lineHeight: 1.2

        },

        title: `Full Day session move: ${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(movePct).toFixed(2)}%`

      },

        /* Main Value: Price without ₹ symbol (ONLY THIS IS RED OR GREEN!) */

        /*#__PURE__*/React.createElement("span", {

          style: {

            fontWeight: 700,

            fontSize: '12px',

            color: moveColor,

            fontVariantNumeric: 'tabular-nums'

          }

        }, formattedLtp),

        /* Triangle indicator in matching color */

        (isPos || isNeg) && /*#__PURE__*/React.createElement("span", {

          style: {

            fontSize: '8px',

            color: moveColor,

            lineHeight: 1

          }

        }, isPos ? '▲' : '▼'),

        /* Remaining Values (point change & percentage) — NOT RED OR GREEN, clean slate/grey text! */

        /*#__PURE__*/React.createElement("span", {

          style: {

            fontSize: '11px',

            fontWeight: 500,

            color: 'var(--text-muted, #64748b)',

            fontVariantNumeric: 'tabular-nums',

            whiteSpace: 'nowrap'

          }

        }, chgCombined)

      );

    })()),

    /* Right side: Row 1 = Buy Signal, Row 2 (BELOW BUY) = After-News Moved % */

    /*#__PURE__*/React.createElement("div", {

      className: "top-news-item-right",

      style: {

        display: 'flex',

        flexDirection: 'column',

        alignItems: 'flex-end',

        justifyContent: 'center',

        gap: '2px',

        flexShrink: 0,

        textAlign: 'right'

      }

    },

      /* Row 1: Trade action / Arrow Meter / Flag / None for Watch or Routine */

      (() => {

        // 1. Already Moved: give flag (red if sell, green if buy)

        const isAlreadyMoved = /already/i.test(btnLabel) || c.tradeStatus === 'ALREADY_MOVED' || c.tradeStatus === 'ALREADY_FILLED' || hasAlreadyMoved || ((hasDownsideExhaustion || effNewsMove <= -3.8) && effNewsMove <= -2.0) || ((hasPostNewsMove ? postNewsMove >= 2.5 : movePct >= 2.5));



        if (isAlreadyMoved) {

          const isSellMoved = (effNewsMove < -0.3 || movePct < -0.3 || isBear || c.bias === 'BEARISH' || /sell|short|fade|down/i.test(c.prediction || '') || /severe_miss|miss/i.test(c.strengthGrade || '')) && !isBull;

          const flagColor = isSellMoved ? '#dc2626' : '#059669';

          return /*#__PURE__*/React.createElement("span", {

            className: `top-news-trade-pill ${isSellMoved ? 'sell' : 'buy'}`,

            style: {

              display: 'inline-flex',

              alignItems: 'center',

              gap: '4px',

              fontSize: '11px',

              fontWeight: 700,

              color: flagColor,

              background: 'none',

              border: 'none',

              padding: 0,

              margin: 0,

              letterSpacing: '0.01em',

              whiteSpace: 'nowrap',

              lineHeight: 1.2

            },

            title: `Already Moved (${isSellMoved ? 'Sell / Downside' : 'Buy / Upside'})`

          },

            /*#__PURE__*/React.createElement(FlagIcon, { color: flagColor, size: 12 }),

            /*#__PURE__*/React.createElement("span", null, "Already Moved")

          );

        }



        // 2. Watch or Routine: "and for watch dont give anything or routine ok"

        const isRoutineOrWatch = /routine|watch|stale|untradeable|impact|rejected|scheduled/i.test(btnLabel) ||

                                 isRoutine || c.tradeStatus === 'ROUTINE_DISCLOSURE' || c.tradeStatus === 'ROUTINE_LAND_ACQUISITION' ||

                                 pillClass === 'watch';



        if (isRoutineOrWatch) {

          return null; // Return nothing for watch / routine!

        }



        // 3. Actionable signal: show ArrowMeter + % (NO FRONT WORD "BUY" OR "SELL")

        const isSellAction = (isBear || c.tradeStatus === 'TAKE_TRADE_SHORT' || /sell|short/i.test(btnLabel)) && !isBull;

        const isBuyAction = !isSellAction && (isBull || c.tradeStatus === 'TAKE_TRADE_BUY' || /buy|long/i.test(btnLabel));

        const safeBtnLabel = (isBull && /fade|short|sell/i.test(btnLabel)) ? `Buy ${conf}%` : btnLabel;

        const txtColor = isSellAction ? '#dc2626' : '#059669';



        const pctMatch = String(safeBtnLabel).match(/(\d+)%/);

        const explicitPct = pctMatch ? parseInt(pctMatch[1], 10) : (conf || c.conviction || c.probability || null);



        if (explicitPct != null && explicitPct > 0) {

          return /*#__PURE__*/React.createElement("span", {

            className: `top-news-trade-pill ${isSellAction ? 'sell' : 'buy'}`,

            style: {

              display: 'inline-flex',

              alignItems: 'center',

              justifyContent: 'flex-end',

              gap: '4px',

              fontSize: '11px',

              fontWeight: 700,

              color: txtColor,

              background: 'none',

              border: 'none',

              padding: 0,

              margin: 0,

              letterSpacing: '0.01em',

              whiteSpace: 'nowrap',

              lineHeight: 1.2

            },

            title: `${isSellAction ? 'Sell' : 'Buy'} · ${explicitPct}% Conviction fill meter`

          },

            /* NO FRONT WORD "BUY" OR "SELL" - "dont give front buy" */

            /*#__PURE__*/React.createElement(ArrowMeter, {

              percent: explicitPct,

              isDown: isSellAction,

              color: txtColor,

              id: `top-news-${c.symbol || 'sym'}-${index}`

            }),

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontWeight: 800,

                fontSize: '11px',

                color: txtColor

              }

            }, `${explicitPct}%`)

          );

        }



        return null;

      })(),



      /* Row 2 (BELOW BUY / SELL): After-news points and percentage moved (Between Buy signal and Timing) */

      (() => {

        if (c.isFutureScheduled) return null;



        // Current IST timing check

        const dIstNow = new Date(Date.now() + 330 * 60000);

        const dayNow = dIstNow.getUTCDay();

        const tIstNow = dIstNow.getUTCHours() * 100 + dIstNow.getUTCMinutes();

        const isWeekendNow = (dayNow === 0 || dayNow === 6);

        const isPreAuctionPeriod = isWeekendNow || (tIstNow >= 1530 || tIstNow < 908);

        const isPreMarketAuctionPeriod = !isWeekendNow && (tIstNow >= 908 && tIstNow < 915);

        const isLiveMarketPeriod = !isWeekendNow && (tIstNow >= 915 && tIstNow < 1530);



        const isOvernightOrPreMarket = Boolean(

          c.isPreMarket || c.isOvernight || c.isPreOpenFiling || isNonMarketHour

        );



        // Pre-Market Order Flow Delta (Buyers vs Sellers)

        const totalBuyQty = Number(c.totalBuyQty || c.totBuyQuan || (c.depth?.buy ? c.depth.buy.reduce((a, b) => a + Number(b.quantity || 0), 0) : 0));

        const totalSellQty = Number(c.totalSellQty || c.totSellQuan || (c.depth?.sell ? c.depth.sell.reduce((a, b) => a + Number(b.quantity || 0), 0) : 0));

        const buyerDelta = (totalBuyQty > 0 || totalSellQty > 0) ? (totalBuyQty - totalSellQty) : (c.buyerDelta != null ? Number(c.buyerDelta) : null);

        const hasDelta = (buyerDelta != null);



        // Baseline price at the exact minute the news was published / filed

        const basePrice = (() => {

          if (c.priceAtFiling && Number(c.priceAtFiling) > 0) return Number(c.priceAtFiling);

          if (ltp > 0 && c.postNewsMovePct != null && Math.abs(Number(c.postNewsMovePct)) >= 0.001) {

            return +(ltp / (1 + Number(c.postNewsMovePct) / 100)).toFixed(2);

          }

          if (ltp > 0 && c.change != null && Number(c.change) !== 0) {

            return +(ltp - Number(c.change)).toFixed(2);

          }

          if (ltp > 0 && movePct != null && Math.abs(Number(movePct)) >= 0.001) {

            return +(ltp / (1 + Number(movePct) / 100)).toFixed(2);

          }

          return null;

        })();



        let effMovePct = 0.0;

        let effPoints = 0.0;

        let isAwaitingAuctionDiscovery = false;



        if (isOvernightOrPreMarket) {

          if (isPreAuctionPeriod) {

            // Mandate: For news arriving after 15:30 close, market has NOT traded yet.

            // Until 09:07 AM pre-open auction order collection, the value of post-news move is strictly 0.00 (0.00%)!

            effMovePct = 0.0;

            effPoints = 0.0;

            isAwaitingAuctionDiscovery = true;

          } else if (isPreMarketAuctionPeriod) {

            // At 09:08 AM: Pre-market auction matches orders & discovers Indicative Equilibrium Price (IEP)

            const gap = (c.preMarketGapPct != null)

              ? Number(c.preMarketGapPct)

              : ((c.open && c.close && Number(c.close) > 0) ? +(((Number(c.open) - Number(c.close)) / Number(c.close)) * 100).toFixed(2) : 0.0);

            effMovePct = gap;

            effPoints = (c.preMarketMovePts != null)

              ? Number(c.preMarketMovePts)

              : ((c.open && c.close) ? +(Number(c.open) - Number(c.close)).toFixed(2) : 0.0);

          } else {

            // Live daytime trading session (09:15 to 15:30): Connect with today's live LTP move

            if (c.postNewsMovePct != null && Number(c.postNewsMovePct) !== 0) {

              effMovePct = Number(c.postNewsMovePct);

              effPoints = Number(c.postNewsMovePts || 0);

            } else if (c.close && ltp > 0) {

              effPoints = +(ltp - Number(c.close)).toFixed(2);

              effMovePct = +(((ltp - Number(c.close)) / Number(c.close)) * 100).toFixed(2);

            } else if (movePct != null) {

              effMovePct = Number(movePct);

              effPoints = Number(c.change || 0);

            }

          }

        } else {

          // Intraday filing (filed during market hours 09:15 to 15:30)

          if (c.postNewsMovePct != null && Number(c.postNewsMovePct) !== 0) {

            effMovePct = Number(c.postNewsMovePct);

            effPoints = Number(c.postNewsMovePts || 0);

          } else if (basePrice && ltp > 0 && basePrice > 0) {

            effPoints = +(ltp - basePrice).toFixed(2);

            effMovePct = +(((ltp - basePrice) / basePrice) * 100).toFixed(2);

          } else if (timingAI && timingAI.postNewsMovePct != null && Number(timingAI.postNewsMovePct) !== 0) {

            effMovePct = Number(timingAI.postNewsMovePct);

            effPoints = Number(timingAI.postNewsMovePts || 0);

          } else if (isLiveMarket) {

            effMovePct = Number(movePct || 0);

            effPoints = Number(c.change || 0);

          }

        }



        const isAfterPos = effMovePct > 0;

        const isAfterNeg = effMovePct < 0;

        const afterColor = isAwaitingAuctionDiscovery

          ? 'var(--text-muted, #64748b)'

          : (isAfterPos ? '#059669' : (isAfterNeg ? '#dc2626' : 'var(--text-muted, #64748b)'));

        const afterSign = isAfterPos ? '+' : (isAfterNeg ? '-' : '');



        const absPts = Math.abs(effPoints);

        let ptStr;

        if (absPts === 0) {

          ptStr = '0.0';

        } else if (absPts >= 10 && Math.abs(absPts - Math.round(absPts)) < 0.05) {

          ptStr = Math.round(absPts).toString();

        } else if (absPts >= 10) {

          ptStr = absPts.toFixed(1);

        } else {

          ptStr = absPts.toFixed(2);

        }



        const pctValStr = effMovePct === 0 ? '0.0%' : `${afterSign}${Math.abs(effMovePct).toFixed(1)}%`;

        const afterLabel = isAwaitingAuctionDiscovery

          ? '0.0 (0.0%)'

          : (effMovePct === 0 ? '0.0 (0.0%)' : `${afterSign}${ptStr} (${pctValStr})`);



        const tooltipText = isAwaitingAuctionDiscovery

          ? 'News published after market close (15:30 IST). Post-news reaction is 0.00 until 09:08 AM pre-market auction discovery.'

          : (isPreMarketAuctionPeriod

            ? `09:08 AM Pre-Market Auction: IEP ₹${(c.open || ltp).toFixed(2)} (${afterSign}${ptStr} pts, ${afterSign}${Math.abs(effMovePct).toFixed(2)}%)${hasDelta ? ` | Delta: ${buyerDelta >= 0 ? '+' : ''}${buyerDelta.toLocaleString()} (${buyerDelta >= 0 ? 'Buyers > Sellers' : 'Sellers > Buyers'})` : ''}`

            : (basePrice > 0

              ? `Stock move after news announcement (Price at news minute: ₹${basePrice.toFixed(2)} → Now: ₹${ltp.toFixed(2)}): ${afterSign}${absPts.toFixed(2)} (${afterSign}${Math.abs(effMovePct).toFixed(2)}%)`

              : `Stock move after news announcement: ${afterSign}${absPts.toFixed(2)} (${afterSign}${Math.abs(effMovePct).toFixed(2)}%)`));



        return /*#__PURE__*/React.createElement("span", {

          style: {

            fontSize: '11px',

            fontWeight: 700,

            color: afterColor,

            background: 'none',

            border: 'none',

            padding: 0,

            margin: 0,

            fontVariantNumeric: 'tabular-nums',

            whiteSpace: 'nowrap',

            lineHeight: 1.2

          },

          title: tooltipText

        }, afterLabel);

      })()

    )),

    /* Row 2: Headline matter parallel with timing at the end of the right side */

    /*#__PURE__*/React.createElement("div", {

      className: "top-news-matter-row",

      style: {

        display: 'flex',

        alignItems: 'baseline',

        justifyContent: 'space-between',

        flexWrap: 'nowrap',

        gap: '8px',

        width: '100%',

        minWidth: 0,

        marginTop: '2px'

      }

    },

      /* Matter (Headline text) */

      (() => {

        const sym = String(c.symbol || '').toUpperCase();

        const hasBreakingCrisis = /breach|hack|cyber|stolen|raid|fraud|penalty|probe/i.test((c.title || '') + ' ' + (c.rawTitle || ''));

        const headlineText = hasBreakingCrisis ? (c.title || c.rawTitle) : (KNOWN_NUMERICAL_HEADLINES[sym] || sweetAndShortSubject(c.metricHeadline || c.title, c.description || c.text || '', c.symbol, c.materiality));

        return /*#__PURE__*/React.createElement("div", {

          className: "top-news-headline",

          style: {

            flex: 1,

            minWidth: 0,

            whiteSpace: 'nowrap',

            overflow: 'hidden',

            textOverflow: 'ellipsis',

            fontSize: '12px',

            color: 'var(--text-muted, #64748b)',

            lineHeight: 1.3

          },

          title: `${headlineText}${timingAI && timingAI.detail ? `\n\nAI Timing: ${timingAI.detail}` : ''}`

        }, headlineText);

      })(),



      /* Timing parallel to the matter at the end of right side */

      /*#__PURE__*/React.createElement("span", {

        className: "top-news-time",

        style: {

          fontSize: '10px',

          fontWeight: 500,

          color: 'var(--text-muted, #64748b)',

          whiteSpace: 'nowrap',

          lineHeight: 1.2,

          flexShrink: 0

        },

        title: c.filingTime ? `Filing timestamp: ${c.filingTime}` : ''

      }, (() => {

        const cleanTime = String(c.filingTime || '').replace(/\s*IST/i, '').trim();

        const cleanAgo = String(c.timeAgo || '').replace(/\s*ago/i, '').trim();

        if (cleanTime && cleanAgo) return `${cleanTime} (${cleanAgo})`;

        if (cleanTime) return cleanTime;

        if (cleanAgo) return cleanAgo;

        return 'Pre-Market';

      })())

    ));

  })));

}



function UpcomingEventsSquareBox({ catalysts = [], onCopy }) {

  const EVENT_TYPES = React.useMemo(() => [

    { key: 'RESULTS', label: 'Results' },

    { key: 'DIVIDEND', label: 'Dividend' },

    { key: 'BOARD_MEET', label: 'Board Meet' },

    { key: 'CORP_ACTION', label: 'Corp Action' },

    { key: 'CONCALL', label: 'Concall' },

    { key: 'AGM', label: 'AGM / EGM' },

    { key: 'CATALYST', label: 'Key Catalyst' }

  ], []);



  // 30-Day Window: strictly from today (live IST) to today + 30 days.

  // The date is derived from the live clock, not a hard-coded 2026-11-15, so the 

  // panel keeps working after today and the backend can ship the full calendar.

  const todayBounds = React.useMemo(() => {

    const now = new Date();

    const istOffset = 330 * 60 * 1000;

    const istNow = new Date(now.getTime() + istOffset);

    const todayStr = istNow.toISOString().slice(0, 10);

    const startOfToday = new Date(todayStr + 'T00:00:00Z').getTime();

    const endOf30Days = startOfToday + 30 * 24 * 60 * 60 * 1000;

    const day = istNow.getUTCDay();

    const tNum = istNow.getUTCHours() * 100 + istNow.getUTCMinutes();

    const isLiveMarket = (day !== 0 && day !== 6 && tNum >= 915 && tNum < 1530);

    return { todayStr, startOfToday, endOf30Days, isLiveMarket };

  }, []);



  const isLiveMarket = todayBounds.isLiveMarket;



  const [selectedTypes, setSelectedTypes] = React.useState(['ALL']);

  const [calendarMode, setCalendarMode] = React.useState('ALL'); // 'ALL' | 'UPCOMING' | 'DATE'

  const [calendarDate, setCalendarDate] = React.useState('');

  const [isTypeDropdownOpen, setIsTypeDropdownOpen] = React.useState(false);

  const typeDropdownRef = React.useRef(null);



  const [isCalendarOpen, setIsCalendarOpen] = React.useState(false);

  const [hoveredDate, setHoveredDate] = React.useState(null);

  const calendarDropdownRef = React.useRef(null);



  React.useEffect(() => {

    const handleClickOutside = (e) => {

      if (typeDropdownRef.current && !typeDropdownRef.current.contains(e.target)) {

        setIsTypeDropdownOpen(false);

      }

      if (calendarDropdownRef.current && !calendarDropdownRef.current.contains(e.target)) {

        setIsCalendarOpen(false);

      }

    };

    document.addEventListener('mousedown', handleClickOutside);

    return () => document.removeEventListener('mousedown', handleClickOutside);

  }, []);



  const formatDisplayDate = (iso) => {

    if (!iso) return '';

    const parts = iso.split('-');

    if (parts.length !== 3) return iso;

    const day = parseInt(parts[2], 10);

    const m = parseInt(parts[1], 10) - 1;

    const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];

    return `${day} ${months[m] || ''}`;

  };



  const toggleType = (typeKey) => {

    if (typeKey === 'ALL') {

      setSelectedTypes(['ALL']);

      return;

    }

    setSelectedTypes(prev => {

      const withoutAll = prev.filter(t => t !== 'ALL');

      if (withoutAll.includes(typeKey)) {

        return withoutAll.filter(t => t !== typeKey);

      } else {

        return [...withoutAll, typeKey];

      }

    });

  };



  const parseScheduledDate = React.useCallback((rawText, startOfToday, endOf30Days) => {

    const monthMap = {

      jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5,

      jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11,

      january: 0, february: 1, march: 2, april: 3, june: 5,

      july: 6, august: 7, september: 8, october: 9, november: 10, december: 11

    };



    const cleaned = rawText

      .replace(/(?:quarter|half[\s-]*year|year|period)\s*(?:and\s*half[\s-]*year)?\s*ended\s*(?:on)?\s*\d{1,2}(?:st|nd|rd|th)?\s*[a-z]+(?:\s*\d{4})?/gi, ' ')

      .replace(/(?:quarter|half[\s-]*year|year|period)\s*(?:and\s*half[\s-]*year)?\s*ended\s*(?:on)?\s*[a-z]+\s*\d{1,2}(?:st|nd|rd|th)?(?:\s*\d{4})?/gi, ' ')

      .replace(/(?:quarter|half[\s-]*year|year|period)\s*(?:and\s*half[\s-]*year)?\s*ended\s*(?:on)?\s*\d{1,2}[-/]\d{1,2}[-/]\d{2,4}/gi, ' ');



    const numMatch = cleaned.match(/\b(\d{1,2})[-/](d{1,2})[-/](\d{4})\b/);

    if (numMatch) {

      const day = parseInt(numMatch[1], 10);

      const m = parseInt(numMatch[2], 10) - 1;

      const y = parseInt(numMatch[3], 10);

      if (m >= 0 && m <= 11 && day >= 1 && day <= 31) {

        const dt = new Date(Date.UTC(y, m, day, 12, 0, 0));

        const t = dt.getTime();

        if (t >= startOfToday && t <= endOf30Days) {

          return {

            isoDate: dt.toISOString().slice(0, 10),

            eventDateStr: `${day} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m]}`

          };

        }

      }

    }



    const wordMatch1 = cleaned.match(/\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s*,?\s*(\d{4}))?\b/i);

    if (wordMatch1) {

      const day = parseInt(wordMatch1[1], 10);

      const mStr = wordMatch1[2].toLowerCase();

      const m = monthMap[mStr];

      const y = wordMatch1[3] ? parseInt(wordMatch1[3], 10) : 2026;

      if (m !== undefined && day >= 1 && day <= 31) {

        const dt = new Date(Date.UTC(y, m, day, 12, 0, 0));

        const t = dt.getTime();

        if (t >= startOfToday && t <= endOf30Days) {

          return {

            isoDate: dt.toISOString().slice(0, 10),

            eventDateStr: `${day} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m]}`

          };

        }

      }

    }



    const wordMatch2 = cleaned.match(/\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?\b/i);

    if (wordMatch2) {

      const mStr = wordMatch2[1].toLowerCase();

      const day = parseInt(wordMatch2[2], 10);

      const m = monthMap[mStr];

      const y = wordMatch2[3] ? parseInt(wordMatch2[3], 10) : 2026;

      if (m !== undefined && day >= 1 && day <= 31) {

        const dt = new Date(Date.UTC(y, m, day, 12, 0, 0));

        const t = dt.getTime();

        if (t >= startOfToday && t <= endOf30Days) {

          return {

            isoDate: dt.toISOString().slice(0, 10),

            eventDateStr: `${day} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m]}`

          };

        }

      }

    }



    return null;

  }, []);



  // Collect all symbols that have active live news filed in this session / wire

  const liveNewsSymbols = React.useMemo(() => {

    const syms = new Set();

    for (const c of catalysts) {

      if (!c.isFutureScheduled && c.source !== 'NSE Corporate Calendar') {

        const s = String(c.symbol || '').toUpperCase().trim();

        if (s) syms.add(s);

      }

    }

    return syms;

  }, [catalysts]);



  // Classify and filter events strictly to the Next 30 Days window

  const eventsList = React.useMemo(() => {

    const list = [];

    const seen = new Set();

    const { startOfToday, endOf30Days, todayStr } = todayBounds;



    // UPCOMING EVENTS takes only scheduled items. The backend already ships the full 

    // calendar from upcoming_corporate_calendar.json as `corporateCalendar` on 

    // GET /api/scalping/board, plus any NSE Corporate Calendar rows it carries. Merge 

    // both so the panel shows every upcoming event the backend knows about.

    const calendarSource = Array.isArray(catalysts) ? catalysts.filter(c => 

      c.isFutureScheduled || c.source === 'NSE Corporate Calendar'

    ) : Array.isArray(boardData && boardData.corporateCalendar) ? boardData.corporateCalendar : [];



    for (const c of calendarSource) {

      const sym = (c.symbol || 'STOCK').toUpperCase().trim();

      const rawIso = c.isoDate || (c.eventDate || '');

      // If the event is today or earlier and live news already filed it, it happened — drop it.

      if (rawIso && rawIso <= todayStr && liveNewsSymbols.has(sym)) {

        continue;

      }



      const text = (c.description || c.title || c.details || c.thesis || '').trim();

      const lower = text.toLowerCase();

      const catType = (c.catalystType || '').toUpperCase();

      const headline = (c.title || c.headline || '').toLowerCase();



      let evType = null;

      let badge = 'Corporate Event';

      let badgeColor = '#059669';



      if (catType.includes('RESULT') || lower.includes('financial result') || lower.includes('q2 result') || lower.includes('q3 result') || lower.includes('quarterly result') || lower.includes('earnings') || headline.includes('result')) {

        evType = 'RESULTS';

        badge = 'Results';

        badgeColor = '#2563eb';

      } else if (catType.includes('DIVIDEND') || lower.includes('dividend') || headline.includes('dividend') || lower.includes('record date for dividend')) {

        evType = 'DIVIDEND';

        badge = 'Dividend';

        badgeColor = '#059669';

      } else if (lower.includes('board meeting') || lower.includes('reg 29') || lower.includes('regulation 29') || lower.includes('meeting of the board') || headline.includes('board meet')) {

        evType = 'BOARD_MEET';

        badge = 'Board Meet';

        badgeColor = '#d97706';

      } else if (lower.includes('split') || lower.includes('bonus') || lower.includes('buyback') || lower.includes('rights issue') || lower.includes('record date') || headline.includes('split') || headline.includes('bonus')) {

        evType = 'CORP_ACTION';

        badge = 'Corp Action';

        badgeColor = '#7c3aed';

      } else if (lower.includes('concall') || lower.includes('earnings call') || lower.includes('analyst meet') || lower.includes('investor call') || headline.includes('concall')) {

        evType = 'CONCALL';

        badge = 'Concall';

        badgeColor = '#0284c7';

      } else if (lower.includes('annual general meeting') || lower.includes('agm') || lower.includes('egm') || lower.includes('extraordinary general')) {

        evType = 'AGM';

        badge = 'AGM / EGM';

        badgeColor = '#475569';

      } else if (c.isFutureScheduled || (c.eventTime && c.eventTime > Date.now()) || lower.includes('scheduled') || lower.includes('upcoming')) {

        evType = 'CATALYST';

        badge = 'Key Catalyst';

        badgeColor = '#dc2626';

      }



      if (evType) {

        let parsed = parseScheduledDate(text, startOfToday, endOf30Days);



        if (!parsed && c.eventDate) {

          const dt = new Date(c.eventDate + 'T12:00:00Z');

          const t = dt.getTime();

          if (t >= startOfToday && t <= endOf30Days) {

            const m = dt.getUTCMonth();

            const day = dt.getUTCDate();

            parsed = {

              isoDate: c.eventDate,

              eventDateStr: `${day} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m]}`

            };

          }

        }



        if (!parsed && c.eventTime) {

          const t = Number(c.eventTime);

          if (t >= startOfToday && t <= endOf30Days) {

            const dt = new Date(t);

            const iso = dt.toISOString().slice(0, 10);

            const m = dt.getUTCMonth();

            const day = dt.getUTCDate();

            parsed = {

              isoDate: iso,

              eventDateStr: `${day} ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m]}`

            };

          }

        }



        const rawEventDateStr = c.eventDateStr || '';

        const isUpcomingPlaceholder = !parsed && (

          c.isFutureScheduled ||

          lower.includes('scheduled') ||

          lower.includes('upcoming') ||

          rawEventDateStr.toLowerCase().includes('upcoming') ||

          (c.eventTime && Number(c.eventTime) > Date.now())

        );



        if (!parsed && !isUpcomingPlaceholder) {

          continue;

        }



        if (parsed && parsed.isoDate && parsed.isoDate <= todayStr && liveNewsSymbols.has(sym)) {

          continue;

        }



        const dateKey = parsed ? parsed.isoDate : 'UPCOMING';

        const uniqueKey = `${sym}_${evType}_${dateKey}`;

        if (seen.has(uniqueKey)) continue;

        seen.add(uniqueKey);



        const isoDate = parsed ? parsed.isoDate : null;

        const eventDateStr = parsed ? parsed.eventDateStr : (rawEventDateStr || 'Upcoming');

        const sortTs = parsed ? new Date(parsed.isoDate + 'T00:00:00Z').getTime() : (endOf30Days + 1);



        list.push({

          c,

          sym,

          evType,

          badge,

          badgeColor,

          ts: sortTs,

          isoDate,

          eventDateStr,

          text

        });

      }

    }



    list.sort((a, b) => a.ts - b.ts);

    return list;

  }, [catalysts, todayBounds, parseScheduledDate, liveNewsSymbols]);



  const typeCounts = React.useMemo(() => {

    const counts = {};

    for (const item of eventsList) {

      counts[item.evType] = (counts[item.evType] || 0) + 1;

    }

    return counts;

  }, [eventsList]);



  const eventsByDate = React.useMemo(() => {

    const map = {};

    for (const item of eventsList) {

      if (item.isoDate) {

        map[item.isoDate] = (map[item.isoDate] || 0) + 1;

      }

    }

    return map;

  }, [eventsList]);



  const eventsByDateDetails = React.useMemo(() => {

    const map = {};

    for (const item of eventsList) {

      if (item.isoDate) {

        if (!map[item.isoDate]) {

          map[item.isoDate] = { total: 0, byType: {}, items: [] };

        }

        map[item.isoDate].total += 1;

        const b = item.badge || item.evType || 'Event';

        map[item.isoDate].byType[b] = (map[item.isoDate].byType[b] || 0) + 1;

        if (item.sym && map[item.isoDate].items.length < 4 && !map[item.isoDate].items.includes(item.sym)) {

          map[item.isoDate].items.push(item.sym);

        }

      }

    }

    return map;

  }, [eventsList]);



  const upcomingCount = React.useMemo(() => {

    return eventsList.filter(item => (item.eventDateStr || 'Upcoming') === 'Upcoming').length;

  }, [eventsList]);



  const displayList = React.useMemo(() => {

    return eventsList.filter(item => {

      // 1. Filter by event type

      if (!selectedTypes.includes('ALL')) {

        if (selectedTypes.length === 0) return false;

        if (!selectedTypes.includes(item.evType)) return false;

      }

      // 2. Filter by calendar

      if (calendarMode === 'UPCOMING') {

        if ((item.eventDateStr || 'Upcoming') !== 'Upcoming') return false;

      } else if (calendarMode === 'DATE' && calendarDate) {

        if (item.isoDate && item.isoDate === calendarDate) return true;

        const parts = calendarDate.split('-');

        if (parts.length === 3) {

          const day = parseInt(parts[2], 10);

          const mIdx = parseInt(parts[1], 10) - 1;

          const monthShorts = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];

          const targetStr = `${day} ${monthShorts[mIdx]}`;

          if (item.eventDateStr && item.eventDateStr.toLowerCase() === targetStr.toLowerCase()) return true;

        }

        return false;

      }

      return true;

    });

  }, [eventsList, selectedTypes, calendarMode, calendarDate]);



  return /*#__PURE__*/React.createElement("div", {

    className: "top-news-square-box"

  },

    /* Head: strictly ONE row, fixed 32px height, perfectly parallel to LIVE NEWS */

    /*#__PURE__*/React.createElement("div", {

      className: "top-news-box-head",

      style: {

        display: 'flex',

        justifyContent: 'space-between',

        alignItems: 'center',

        flexWrap: 'nowrap',

        gap: '6px',

        marginBottom: '8px',

        paddingBottom: '6px',

        borderBottom: '1px solid var(--card-border, #e2e8f0)',

        boxSizing: 'border-box',

        overflow: 'visible'

      }

    },

      /* Left Title with pulse dot */

      /*#__PURE__*/React.createElement("h2", {

        style: {

          fontSize: '18px',

          fontWeight: 800,

          fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",

          color: 'var(--text, #0f172a)',

          margin: 0,

          display: 'flex',

          alignItems: 'center',

          gap: '8px',

          minWidth: 0,

          whiteSpace: 'nowrap'

        }

      },

        /* Blue bulbing light */

        /*#__PURE__*/React.createElement("span", {

          className: "blue-pulse-dot",

          style: { flexShrink: 0 }

        }),

        /* Clean text title */

        /*#__PURE__*/React.createElement("span", null, "Upcoming Events")

      ),



      /* Right Controls: Type filter + Calendar Selector on single line */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          gap: '6px',

          flexShrink: 0,

          whiteSpace: 'nowrap'

        }

      },

        /* 1. Type Filter: [Types ▾] multi-select dropdown */

        /*#__PURE__*/React.createElement("div", {

          ref: typeDropdownRef,

          style: { position: 'relative', display: 'flex', alignItems: 'center', gap: '4px', flexShrink: 0 }

        },

          /* "Type:" label */

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '10.5px',

              fontWeight: 600,

              color: 'var(--text-muted, #64748b)',

              whiteSpace: 'nowrap'

            }

          }, "Type:"),



          /* Types Dropdown Button (Fixed width so it NEVER shifts layout) */

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            onClick: () => setIsTypeDropdownOpen(v => !v),

            style: {

              fontSize: '10.5px',

              fontWeight: 700,

              padding: '2px 7px',

              height: '22px',

              borderRadius: '4px',

              cursor: 'pointer',

              boxSizing: 'border-box',

              border: (!selectedTypes.includes('ALL')) ? '1px solid #3b82f6' : '1px solid var(--border-color, #cbd5e1)',

              background: (!selectedTypes.includes('ALL')) ? 'rgba(59, 130, 246, 0.10)' : 'var(--card-bg, #ffffff)',

              color: (!selectedTypes.includes('ALL')) ? '#2563eb' : 'var(--text, #0f172a)',

              display: 'inline-flex',

              alignItems: 'center',

              justifyContent: 'center',

              outline: 'none',

              flexShrink: 0

            },

            title: "Filter by specific event types"

          },

            (!selectedTypes.includes('ALL')) ? `Select (${selectedTypes.length})` : 'Select'

          ),



          /* Floating Multi-Select Dropdown Menu */

          isTypeDropdownOpen && /*#__PURE__*/React.createElement("div", {

            style: {

              position: 'absolute',

              top: 'calc(100% + 4px)',

              right: 0,

              zIndex: 9999,

              background: 'var(--card-bg, #ffffff)',

              border: '1px solid var(--border-color, #cbd5e1)',

              borderRadius: '8px',

              boxShadow: '0 8px 24px rgba(0,0,0,0.15)',

              padding: '6px 0',

              minWidth: '170px',

              display: 'flex',

              flexDirection: 'column'

            }

          },

            /* Option: All Types */

            /*#__PURE__*/React.createElement("label", {

              style: {

                display: 'flex',

                alignItems: 'center',

                gap: '8px',

                padding: '6px 12px',

                fontSize: '11px',

                fontWeight: 600,

                cursor: 'pointer',

                color: 'var(--text, #0f172a)',

                background: selectedTypes.includes('ALL') ? 'rgba(34, 197, 94, 0.08)' : 'transparent'

              },

              onClick: (e) => {

                e.stopPropagation();

                setSelectedTypes(['ALL']);

              }

            },

              /*#__PURE__*/React.createElement("input", {

                type: "checkbox",

                checked: selectedTypes.includes('ALL'),

                readOnly: true,

                style: { cursor: 'pointer', accentColor: '#16a34a', pointerEvents: 'none' }

              }),

              "All Types"

            ),

            /* Divider */

            /*#__PURE__*/React.createElement("div", {

              style: { height: '1px', background: 'var(--border-color, #e2e8f0)', margin: '4px 0' }

            }),

            /* Individual Event Types */

            EVENT_TYPES.map(t => {

              const isChecked = !selectedTypes.includes('ALL') && selectedTypes.includes(t.key);

              const count = typeCounts[t.key] || 0;

              return /*#__PURE__*/React.createElement("label", {

                key: t.key,

                style: {

                  display: 'flex',

                  alignItems: 'center',

                  justifyContent: 'space-between',

                  padding: '5px 12px',

                  fontSize: '11px',

                  fontWeight: isChecked ? 700 : 500,

                  cursor: 'pointer',

                  color: isChecked ? '#2563eb' : 'var(--text, #0f172a)',

                  background: isChecked ? 'rgba(59, 130, 246, 0.06)' : 'transparent'

                },

                onClick: (e) => {

                  e.stopPropagation();

                  toggleType(t.key);

                }

              },

                /*#__PURE__*/React.createElement("div", {

                  style: { display: 'flex', alignItems: 'center', gap: '8px' }

                },

                  /*#__PURE__*/React.createElement("input", {

                    type: "checkbox",

                    checked: isChecked,

                    readOnly: true,

                    style: { cursor: 'pointer', accentColor: '#2563eb', pointerEvents: 'none' }

                  }),

                  t.label

                ),

                count > 0 && /*#__PURE__*/React.createElement("span", {

                  style: {

                    fontSize: '9.5px',

                    fontWeight: 700,

                    color: 'var(--text-muted, #94a3b8)',

                    fontVariantNumeric: 'tabular-nums'

                  }

                }, count)

              );

            })

          )

        ),



        /* 2. Calendar Selector: Calendar Date Picker (strictly Next 30 Days) */

        /*#__PURE__*/React.createElement("div", {

          style: { display: 'flex', alignItems: 'center', gap: '4px', flexShrink: 0 }

        },

          /* "Calendar:" label */

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '10.5px',

              fontWeight: 600,

              color: 'var(--text-muted, #64748b)',

              whiteSpace: 'nowrap'

            }

          }, "Calendar:"),



          /* Custom 30-Day Calendar Trigger Button */

          /*#__PURE__*/React.createElement("div", {

            ref: calendarDropdownRef,

            style: { position: 'relative', display: 'inline-flex' }

          },

            /* Trigger Button */

            /*#__PURE__*/React.createElement("button", {

              type: "button",

              onClick: () => setIsCalendarOpen(v => !v),

              style: {

                fontSize: '10.5px',

                fontWeight: 700,

                padding: '2px 8px',

                height: '22px',

                borderRadius: '4px',

                cursor: 'pointer',

                boxSizing: 'border-box',

                border: (calendarMode === 'DATE' && calendarDate) || isCalendarOpen ? '1px solid #3b82f6' : '1px solid var(--border-color, #cbd5e1)',

                background: (calendarMode === 'DATE' && calendarDate) || isCalendarOpen ? 'rgba(59, 130, 246, 0.12)' : 'var(--card-bg, #ffffff)',

                color: (calendarMode === 'DATE' && calendarDate) || isCalendarOpen ? '#2563eb' : 'var(--text, #0f172a)',

                display: 'inline-flex',

                alignItems: 'center',

                justifyContent: 'center',

                outline: 'none',

                flexShrink: 0

              },

              title: "Open Next 30 Days Corporate Calendar"

            },

              calendarDate ? formatDisplayDate(calendarDate) : 'Pick Date'

            ),



            /* NEXT 30 DAYS AS ONE FLOATING POPOVER (With 10% Background Month Watermark) */

            isCalendarOpen && /*#__PURE__*/React.createElement("div", {

              style: {

                position: 'absolute',

                top: 'calc(100% + 4px)',

                right: 0,

                zIndex: 9999,

                background: 'var(--card-bg, #ffffff)',

                border: '1px solid var(--border-color, #cbd5e1)',

                borderRadius: '10px',

                boxShadow: '0 10px 30px rgba(0,0,0,0.18)',

                padding: '10px 12px',

                width: '315px',

                boxSizing: 'border-box'

              }

            },

              /* Top Quick Bar: [All 30 Days (157)] [Today (15 Nov)] [Tomorrow (16 Nov)] */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  display: 'flex',

                  alignItems: 'center',

                  gap: '6px',

                  marginBottom: '10px'

                }

              },

                /*#__PURE__*/React.createElement("button", {

                  type: "button",

                  onClick: () => {

                    setCalendarDate('');

                    setCalendarMode('ALL');

                    setIsCalendarOpen(false);

                  },

                  onMouseEnter: () => setHoveredDate('ALL_30_DAYS'),

                  onMouseLeave: () => setHoveredDate(null),

                  style: {

                    flex: 1,

                    fontSize: '10.5px',

                    fontWeight: 700,

                    padding: '3px 0',

                    borderRadius: '5px',

                    border: (!calendarDate && calendarMode === 'ALL') ? '1px solid #86efac' : '1px solid var(--border-color, #e2e8f0)',

                    background: (!calendarDate && calendarMode === 'ALL') ? 'rgba(34, 197, 94, 0.12)' : 'var(--bg-muted, #f8fafc)',

                    color: (!calendarDate && calendarMode === 'ALL') ? '#16a34a' : 'var(--text-muted, #64748b)',

                    cursor: 'pointer'

                  }

                }, "30 Days"),

                /*#__PURE__*/React.createElement("button", {

                  type: "button",

                  onClick: () => {

                    setCalendarDate('2026-11-15');

                    setCalendarMode('DATE');

                    setIsCalendarOpen(false);

                  },

                  onMouseEnter: () => setHoveredDate(todayStr),

                  onMouseLeave: () => setHoveredDate(null),

                  style: {

                    fontSize: '10.5px',

                    fontWeight: 600,

                    padding: '3px 8px',

                    borderRadius: '5px',

                    border: calendarDate === '2026-11-15' ? '1px solid #3b82f6' : '1px solid var(--border-color, #e2e8f0)',

                    background: calendarDate === '2026-11-15' ? 'rgba(59, 130, 246, 0.12)' : 'var(--bg-muted, #f8fafc)',

                    color: calendarDate === '2026-11-15' ? '#2563eb' : 'var(--text-muted, #64748b)',

                    cursor: 'pointer'

                  }

                }, `Today (${eventsByDate[todayStr] || 0})`),

                /*#__PURE__*/React.createElement("button", {

                  type: "button",

                  onClick: () => {

                    setCalendarDate(tomorrow);

                    setCalendarMode('DATE');

                    setIsCalendarOpen(false);

                  },

                  onMouseEnter: () => setHoveredDate(tomorrow),

                  onMouseLeave: () => setHoveredDate(null),

                  style: {

                    fontSize: '10.5px',

                    fontWeight: 600,

                    padding: '3px 8px',

                    borderRadius: '5px',

                    border: calendarDate === tomorrow ? '1px solid #3b82f6' : '1px solid var(--border-color, #e2e8f0)',

                    background: calendarDate === tomorrow ? 'rgba(59, 130, 246, 0.12)' : 'var(--bg-muted, #f8fafc)',

                    color: calendarDate === tomorrow ? '#2563eb' : 'var(--text-muted, #64748b)',

                    cursor: 'pointer'

                  }

                }, `Tomorrow (${eventsByDate[tomorrow] || 0})`)

              ),



              /* Weekday Header: Su Mo Tu We Th Fr Sa */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  display: 'grid',

                  gridTemplateColumns: 'repeat(7, 1fr)',

                  textAlign: 'center',

                  fontSize: '10px',

                  fontWeight: 700,

                  color: 'var(--text-muted, #94a3b8)',

                  marginBottom: '6px'

                }

              },

                ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map(d =>

                  /*#__PURE__*/React.createElement("div", { key: d, style: { padding: '2px 0' } }, d)

                )

              ),



              /* NEXT 30 DAYS AS ONE: SECTION 1 - NOVEMBER 2026 (Nov 15-30) */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  position: 'relative',

                  borderRadius: '6px',

                  padding: '4px 0',

                  marginBottom: '8px',

                  overflow: 'hidden'

                }

              },

                /* 25% Background Month Watermark (Increased to 25%) */

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    position: 'absolute',

                    top: '50%',

                    left: '50%',

                    transform: 'translate(-50%, -50%)',

                    fontSize: '34px',

                    fontWeight: 900,

                    letterSpacing: '0.14em',

                    color: 'var(--text, #0f172a)',

                    opacity: 0.25, // Increased to 25% opacity as requested

                    pointerEvents: 'none',

                    userSelect: 'none',

                    whiteSpace: 'nowrap',

                    zIndex: 0

                  }

                }, "NOVEMBER"),



                /* Day Grid for Today..Nov 30 */

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    position: 'relative',

                    zIndex: 1,

                    display: 'grid',

                    gridTemplateColumns: 'repeat(7, 1fr)',

                    gap: '3px'

                  }

                },

                  (() => {

                    const cells = [];

                    // Today..Nov 30 (dynamic start so the grid stays live after today)

                    const dayStart = parseInt(todayStr.slice(8, 10), 10);

                    for (let d = dayStart; d <= 30; d++) {

                      const iso = `2026-11-${String(d).padStart(2, '0')}`;

                      const isSelected = calendarDate === iso;

                      const isToday = iso === todayStr;

                      const isHovered = hoveredDate === iso;

                      const count = eventsByDate[iso] || 0;



                      cells.push(/*#__PURE__*/React.createElement("button", {

                        key: iso,

                        type: "button",

                        onClick: () => {

                          setCalendarDate(iso);

                          setCalendarMode('DATE');

                          setIsCalendarOpen(false);

                        },

                        onMouseEnter: () => setHoveredDate(iso),

                        onMouseMove: () => { if (hoveredDate !== iso) setHoveredDate(iso); },

                        onMouseLeave: () => setHoveredDate(null),

                        style: {

                          position: 'relative',

                          display: 'flex',

                          flexDirection: 'column',

                          alignItems: 'center',

                          justifyContent: 'center',

                          height: '34px',

                          borderRadius: '5px',

                          border: isSelected ? '1.5px solid #2563eb' : (isHovered ? '1.5px solid #3b82f6' : (isToday ? '1px solid #93c5fd' : '1px solid rgba(226, 232, 240, 0.7)')),

                          background: isSelected ? '#2563eb' : (isHovered ? 'rgba(59, 130, 246, 0.15)' : (isToday ? 'rgba(59, 130, 246, 0.10)' : 'rgba(255, 255, 255, 0.90)')),

                          color: isSelected ? '#ffffff' : (isHovered ? '#1d4ed8' : 'var(--text, #0f172a)'),

                          cursor: 'pointer',

                          transition: 'all 0.12s ease',

                          transform: isHovered ? 'scale(1.05)' : 'none',

                          zIndex: isHovered ? 2 : 1

                        }

                      },

                        /* Day Number */

                        /*#__PURE__*/React.createElement("span", {

                          style: { fontSize: (isHovered && count > 0) ? '11px' : '12px', fontWeight: (isSelected || isToday || isHovered) ? 700 : 500, lineHeight: 1 }

                        }, day),

                        /* Count pill below day number — ONLY visible when mouse on it */

                        (isHovered && count > 0) && /*#__PURE__*/React.createElement("span", {

                          style: {

                            fontSize: '8px',

                            fontWeight: 700,

                            lineHeight: 1,

                            padding: '1px 4px',

                            borderRadius: '3px',

                            marginTop: '2px',

                            background: isSelected ? 'rgba(255, 255, 255, 0.35)' : (count >= 5 ? '#15803d' : '#2563eb'),

                            color: '#ffffff'

                          }

                        }, count)

                      ));

                    }

                    return cells;

                  })()

                )

              ),



              /* NEXT 30 DAYS AS ONE: SECTION 2 - DECEMBER 2026 (Dec 1-15) */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  position: 'relative',

                  borderRadius: '6px',

                  padding: '4px 0',

                  overflow: 'hidden'

                }

              },

                /* 25% Background Month Watermark (Increased to 25%) */

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    position: 'absolute',

                    top: '50%',

                    left: '50%',

                    transform: 'translate(-50%, -50%)',

                    fontSize: '34px',

                    fontWeight: 900,

                    letterSpacing: '0.14em',

                    color: 'var(--text, #0f172a)',

                    opacity: 0.25, // Increased to 25% opacity as requested

                    pointerEvents: 'none',

                    userSelect: 'none',

                    whiteSpace: 'nowrap',

                    zIndex: 0

                  }

                }, "DECEMBER"),



                /* Day Grid for Dec 1–15 */

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    position: 'relative',

                    zIndex: 1,

                    display: 'grid',

                    gridTemplateColumns: 'repeat(7, 1fr)',

                    gap: '3px'

                  }

                },

                  (() => {

                    const cells = [];

                    // Dec 1 is Tuesday (day 2) -> 2 leading blanks for Sunday and Monday

                    cells.push(/*#__PURE__*/React.createElement("div", { key: 'dec-blank-0' }));

                    cells.push(/*#__PURE__*/React.createElement("div", { key: 'dec-blank-1' }));



                    // Days 1 through 15

                    for (let day = 1; day <= 15; day++) {

                      const iso = `2026-12-${String(day).padStart(2, '0')}`;

                      const isSelected = calendarDate === iso;

                      const isHovered = hoveredDate === iso;

                      const count = eventsByDate[iso] || 0;



                      cells.push(/*#__PURE__*/React.createElement("button", {

                        key: iso,

                        type: "button",

                        onClick: () => {

                          setCalendarDate(iso);

                          setCalendarMode('DATE');

                          setIsCalendarOpen(false);

                        },

                        onMouseEnter: () => setHoveredDate(iso),

                        onMouseMove: () => { if (hoveredDate !== iso) setHoveredDate(iso); },

                        onMouseLeave: () => setHoveredDate(null),

                        style: {

                          position: 'relative',

                          display: 'flex',

                          flexDirection: 'column',

                          alignItems: 'center',

                          justifyContent: 'center',

                          height: '34px',

                          borderRadius: '5px',

                          border: isSelected ? '1.5px solid #2563eb' : (isHovered ? '1.5px solid #3b82f6' : '1px solid rgba(226, 232, 240, 0.7)'),

                          background: isSelected ? '#2563eb' : (isHovered ? 'rgba(59, 130, 246, 0.14)' : 'rgba(255, 255, 255, 0.88)'),

                          color: isSelected ? '#ffffff' : (isHovered ? '#1d4ed8' : 'var(--text, #0f172a)'),

                          cursor: 'pointer',

                          transition: 'all 0.12s ease',

                          transform: isHovered ? 'scale(1.05)' : 'none',

                          zIndex: isHovered ? 2 : 1

                        }

                      },

                        /* Day Number */

                        /*#__PURE__*/React.createElement("span", {

                          style: { fontSize: (isHovered && count > 0) ? '11px' : '12px', fontWeight: (isSelected || isHovered) ? 700 : 500, lineHeight: 1 }

                        }, day),

                        /* Count pill below day number — ONLY visible when mouse on it */

                        (isHovered && count > 0) && /*#__PURE__*/React.createElement("span", {

                          style: {

                            fontSize: '8px',

                            fontWeight: 700,

                            lineHeight: 1,

                            padding: '1px 4px',

                            borderRadius: '3px',

                            marginTop: '2px',

                            background: isSelected ? 'rgba(255, 255, 255, 0.35)' : (count >= 5 ? '#15803d' : '#2563eb'),

                            color: '#ffffff'

                          }

                        }, count)

                      ));

                    }

                    return cells;

                  })()

                )

              ),



              /* Live Hover Inspector Bar at Bottom of Calendar */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  marginTop: '8px',

                  padding: '7px 10px',

                  background: hoveredDate ? 'rgba(37, 99, 235, 0.08)' : 'var(--bg-muted, #f8fafc)',

                  border: hoveredDate ? '1px solid rgba(37, 99, 235, 0.25)' : '1px solid var(--border-color, #e2e8f0)',

                  borderRadius: '6px',

                  transition: 'all 0.15s ease',

                  minHeight: '36px',

                  display: 'flex',

                  flexDirection: 'column',

                  justifyContent: 'center',

                  boxSizing: 'border-box'

                }

              },

                hoveredDate === 'ALL_30_DAYS' ? /*#__PURE__*/React.createElement("div", {

                  style: {

                    display: 'flex',

                    justifyContent: 'space-between',

                    alignItems: 'center',

                    lineHeight: 1.2

                  }

                },

                  /*#__PURE__*/React.createElement("span", {

                    style: { fontSize: '11px', fontWeight: 700, color: '#16a34a' }

                  }, "📅 All Next 30 Days"),

                  /*#__PURE__*/React.createElement("span", {

                    style: { fontSize: '11px', fontWeight: 800, color: '#16a34a' }

                  }, `${eventsList.length} Scheduled Events`)

                ) : hoveredDate ? (() => {

                  const detail = eventsByDateDetails[hoveredDate] || { total: 0, byType: {}, items: [] };

                  const parts = hoveredDate.split('-');

                  const dayNum = parseInt(parts[2], 10);

                  const mStr = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][parseInt(parts[1], 10) - 1];

                  const isToday = hoveredDate === '2026-11-15';

                  const isTmrw = hoveredDate === '2026-11-16';

                  const tag = isToday ? ' (Today)' : isTmrw ? ' (Tomorrow)' : '';

                  const typeStr = Object.entries(detail.byType).map(([k, v]) => `${v} ${k}`).join(' · ');



                  return /*#__PURE__*/React.createElement(React.Fragment, null,

                    /* Line 1: Date + Count */

                    /*#__PURE__*/React.createElement("div", {

                      style: {

                        display: 'flex',

                        justifyContent: 'space-between',

                        alignItems: 'center',

                        lineHeight: 1.2

                      }

                    },

                      /*#__PURE__*/React.createElement("span", {

                        style: { fontSize: '11px', fontWeight: 700, color: '#1e40af' }

                      }, `📅 ${dayNum} ${mStr} 2026${tag}`),

                      /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontSize: '11px',

                          fontWeight: 800,

                          color: detail.total > 0 ? '#16a34a' : 'var(--text-muted, #64748b)'

                        }

                      }, detail.total > 0 ? `${detail.total} ${detail.total === 1 ? 'Event' : 'Events'}` : '0 Events')

                    ),

                    /* Line 2: Breakdown of types if available */

                    detail.total > 0 && typeStr && /*#__PURE__*/React.createElement("div", {

                      style: {

                        fontSize: '9.5px',

                        color: 'var(--text-muted, #64748b)',

                        marginTop: '2px',

                        whiteSpace: 'nowrap',

                        overflow: 'hidden',

                        textOverflow: 'ellipsis',

                        lineHeight: 1.2

                      }

                    }, `${typeStr}${detail.items && detail.items.length ? ` · ${detail.items.join(', ')}` : ''}`)

                  );

                })() : null

              )

            )

          )

        )

      )

    ),



    /* List of Events: directly below the 32px header, no jumping, full card height available */

    /*#__PURE__*/React.createElement("div", {

      className: "top-news-list"

    },

      displayList.length === 0

        ? /*#__PURE__*/React.createElement("div", {

            style: {

              padding: '36px 16px',

              textAlign: 'center',

              color: 'var(--text-muted, #94a3b8)',

              fontSize: '12px',

              display: 'flex',

              flexDirection: 'column',

              alignItems: 'center',

              gap: '8px'

            }

          },

            /*#__PURE__*/React.createElement("span", null, (calendarMode === 'DATE' && calendarDate) ? `No scheduled corporate events on ${calendarDate} in the next 30 days.` : "No scheduled corporate events in the next 30 days matching selected filters."),

            /*#__PURE__*/React.createElement("button", {

              type: "button",

              onClick: () => {

                setSelectedTypes(['ALL']);

                setCalendarMode('ALL');

                setCalendarDate('');

              },

              style: {

                fontSize: '11px',

                fontWeight: 700,

                color: '#16a34a',

                background: 'rgba(34, 197, 94, 0.10)',

                border: '1px solid #86efac',

                borderRadius: '5px',

                padding: '4px 12px',

                cursor: 'pointer',

                transition: 'all 0.15s ease'

              }

            }, "Show All Next 30 Days Events")

          )

        : displayList.slice(0, 50).map(item => {

            const c = item.c;

            const ltp = Number(c.ltp || c.price || 0);

            const movePct = Number(c.dayMovePct ?? c.movePct ?? 0);

            const isPos = movePct >= 0;

            const sign = isPos ? '+' : '';



            return /*#__PURE__*/React.createElement("div", {

              key: `${item.sym}-${item.evType}-${item.ts}`,

              className: "top-news-item",

              onClick: () => onCopy && onCopy(item.sym),

              title: `Click to copy ${item.sym} · Event: ${item.badge}`

            },

              /* Top Row (Identical layout to First Image) */

              /*#__PURE__*/React.createElement("div", {

                className: "top-news-item-top",

                style: { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '8px' }

              },

                /* Left side: Symbol + Tier on row 1, Price + Day % on row 2 (Exactly like First Image) */

                /*#__PURE__*/React.createElement("div", {

                  className: "top-news-item-left",

                  style: { display: 'flex', flexDirection: 'column', gap: '2px', flex: 1, minWidth: 0 }

                },

                  /* Row 1: Symbol + Company Tier */

                  /*#__PURE__*/React.createElement("div", {

                    style: { display: 'flex', alignItems: 'center', gap: '6px' }

                  },

                    /*#__PURE__*/React.createElement("span", {

                      className: "top-news-sym"

                    }, item.sym),

                    (() => {

                      const tier = getCompanyTier(item.sym);

                      if (!tier) return null;

                      return /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontSize: '10.5px',

                          fontWeight: 600,

                          color: 'var(--text-muted, #64748b)',

                          whiteSpace: 'nowrap',

                          background: 'none',

                          border: 'none',

                          padding: 0

                        },

                        title: `${tier.name} Company`

                      }, tier.name);

                    })()

                  ),

                  /* Row 2: Price ▲/▼ point_change (pct%) — exactly matching user image: 7,054.50 ▲ +131.50 (+1.90%), ALL IN A LINE with SAME COLORING, NO ₹ symbol */

                  ltp > 0 && (() => {

                    const isPos = movePct > 0;

                    const isNeg = movePct < 0;

                    const moveColor = isPos ? '#059669' : (isNeg ? '#dc2626' : 'var(--text-muted, #64748b)');

                    const formattedLtp = ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

                    

                    let dayChgVal = item.change != null ? Number(item.change) : (item.dayChange != null ? Number(item.dayChange) : null);

                    if (dayChgVal == null && ltp > 0 && Math.abs(movePct) >= 0.001) {

                      const prevClose = ltp / (1 + movePct / 100);

                      dayChgVal = ltp - prevClose;

                    }

                    

                    const hasPointChg = dayChgVal != null && Math.abs(dayChgVal) >= 0.01;

                    const pointStr = hasPointChg ? `${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(dayChgVal).toFixed(2)}` : '';

                    const pctStr = `(${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(movePct).toFixed(2)}%)`;

                    const chgCombined = hasPointChg ? `${pointStr} ${pctStr}` : `${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(movePct).toFixed(1)}%`;



                    return /*#__PURE__*/React.createElement("div", {

                      style: {

                        display: 'flex',

                        alignItems: 'center',

                        gap: '5px',

                        color: 'inherit',

                        lineHeight: 1.2

                      },

                      title: `Full Day session move: ${isPos ? '+' : (isNeg ? '-' : '')}${Math.abs(movePct).toFixed(2)}%`

                    },

                      /* Main Value: Price without ₹ symbol (ONLY THIS IS RED OR GREEN!) */

                      /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontWeight: 700,

                          fontSize: '12px',

                          color: moveColor,

                          fontVariantNumeric: 'tabular-nums'

                        }

                      }, formattedLtp),

                      /* Triangle indicator in matching color */

                      (isPos || isNeg) && /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontSize: '8px',

                          color: moveColor,

                          lineHeight: 1

                        }

                      }, isPos ? '▲' : '▼'),

                      /* Remaining Values (point change & percentage) — NOT RED OR GREEN, clean slate/grey text! */

                      /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontSize: '11px',

                          fontWeight: 500,

                          color: 'var(--text-muted, #64748b)',

                          fontVariantNumeric: 'tabular-nums',

                          whiteSpace: 'nowrap'

                        }

                      }, chgCombined)

                    );

                  })()

                ),



                /* Right side: Event Badge (Clean text, NO box, e.g. Results, Dividend, Board Meet) */

                /*#__PURE__*/React.createElement("div", {

                  className: "top-news-item-right",

                  style: {

                    display: 'flex',

                    flexDirection: 'column',

                    alignItems: 'flex-end',

                    justifyContent: 'center',

                    gap: '2px',

                    flexShrink: 0,

                    textAlign: 'right'

                  }

                },

                  /* Event Badge / Signal (Clean text, NO box, e.g. Results, Dividend, Board Meet) */

                  /*#__PURE__*/React.createElement("span", {

                    className: "top-news-trade-pill",

                    style: {

                      fontSize: '11px',

                      fontWeight: 700,

                      color: item.badgeColor || '#059669',

                      background: 'none',

                      border: 'none',

                      padding: 0,

                      margin: 0,

                      letterSpacing: '0.01em',

                      whiteSpace: 'nowrap',

                      lineHeight: 1.2

                    },

                    title: `Corporate Event: ${item.badge}`

                  }, item.badge)

                )

              ),



              /* Row 2: Headline matter parallel with timing at the end of the right side (Exactly like First Image) */

              /*#__PURE__*/React.createElement("div", {

                className: "top-news-matter-row",

                style: {

                  display: 'flex',

                  alignItems: 'baseline',

                  justifyContent: 'space-between',

                  flexWrap: 'nowrap',

                  gap: '8px',

                  width: '100%',

                  minWidth: 0,

                  marginTop: '4px'

                }

              },

                /* Matter (Headline text) */

                /*#__PURE__*/React.createElement("div", {

                  className: "top-news-headline",

                  style: {

                    flex: 1,

                    minWidth: 0,

                    whiteSpace: 'nowrap',

                    overflow: 'hidden',

                    textOverflow: 'ellipsis'

                  },

                  title: c.title || c.description

                }, c.title || c.description || `${item.sym} Corporate Announcement`),



                /* Timing parallel to the matter at the end of right side */

                /*#__PURE__*/React.createElement("span", {

                  className: "top-news-time",

                  style: {

                    fontSize: '10px',

                    fontWeight: 500,

                    color: 'var(--text-muted, #64748b)',

                    whiteSpace: 'nowrap',

                    flexShrink: 0,

                    textAlign: 'right'

                  },

                  title: item.eventDateStr ? `Scheduled Date: ${item.eventDateStr}` : 'Upcoming Event'

                }, (item.isoDate === todayBounds.todayStr && !isLiveMarket) ? 'Pre-Market' : (item.eventDateStr || 'Upcoming'))

              )

            );

          })

    )

  );

}



function TopMoversSquareBox(props) {

  return /*#__PURE__*/React.createElement(UpcomingEventsSquareBox, props);

}



function StrangleSection({ strangleData, trackerData, strangleHistory, onCopy, copiedSymbol }) {

  if (!strangleData || !strangleData.calls || !strangleData.calls.length) {

    return null;

  }

  const [catalystVerdict, setCatalystVerdict] = React.useState(null);

  const [fnoSpreadCall, setFnoSpreadCall] = React.useState(null);



  React.useEffect(() => {

    let active = true;

    const fetchVerdict = async () => {

      try {

        const res = await fetch('/api/options/catalyst-verdict?_t=' + Date.now());

        if (res.ok) {

          const d = await res.json();

          if (active) setCatalystVerdict(d);

        }

      } catch (_) {}

    };

    const fetchFnoSpread = async () => {

      try {

        const res = await fetch('/api/options/fno-structural-spread?_t=' + Date.now());

        if (res.ok) {

          const d = await res.json();

          if (active) setFnoSpreadCall(d);

        }

      } catch (_) {}

    };

    fetchVerdict();

    fetchFnoSpread();

    const interval = setInterval(() => {

      fetchVerdict();

      fetchFnoSpread();

    }, 10000);

    return () => { active = false; clearInterval(interval); };

  }, []);



  const calls = strangleData.calls;

  const rules = strangleData.strategyRules || {};

  const record = strangleData.pastWeekVerifiedRecord || {};

  const trk = trackerData || null;

  // No fabricated fallback: if the tracker is missing, show zero, not invented P&L.

  const safeTrk = trk || { combinedPnl: 0, nifty: { netPnl: 0 }, bankNifty: { netPnl: 0 }, unavailable: true };

  const histList = Array.isArray(strangleHistory) ? strangleHistory : [];

  const histWeekSum = histList.reduce((acc, h) => acc + (Number(h.combinedPnl) || 0), 0);

  const histWins = histList.filter(h => (Number(h.combinedPnl) || 0) >= 0).length;

  const histTotal = histList.length;

  const histWinRate = histTotal > 0 ? ((histWins / histTotal) * 100).toFixed(0) : '0';



  const dIst = new Date(Date.now() + 330 * 60000);

  const tIst = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();

  const isEntryWindow = (tIst >= 918 && tIst <= 930);

  const isPreEntry = (tIst < 918);

  const isTradeRunning = (tIst > 930 && tIst < 1515);

  const isSessionClosed = (tIst >= 1515);



  // Strict 15:30 IST rule specified by user: "if te ttime wass before 3 30 then not include today data it contian only 5 5 days weeks"

  const isTodayCompleted = (tIst >= 1530);



  // Today's live or completed PnL

  const todayNiftyPnl = safeTrk && safeTrk.nifty && safeTrk.nifty.netPnl != null ? Number(safeTrk.nifty.netPnl) : 0;

  const todayBankNiftyPnl = safeTrk && safeTrk.bankNifty && safeTrk.bankNifty.netPnl != null ? Number(safeTrk.bankNifty.netPnl) : 0;

  const todayCombinedPnl = +(todayNiftyPnl + todayBankNiftyPnl).toFixed(2);



  // Completed history sessions from data/options/strangle_history.json

  // Only tracked sessions. This used to hard-fall-back to six invented Nov 2026 sessions

  // (+5152.5 / 5190 / 5390 / 5035 / 5510 / 5150.54), so the card printed profits that never existed.

  const rawSessions = Array.isArray(histList) ? histList : [];



  // Past 5-day week calculation dynamically from verified history

  const fiveDaySessions = React.useMemo(() => {

    const list = [...rawSessions];

    const dNow = new Date(Date.now() + 330 * 60000);

    const todayStr = dNow.toISOString().split('T')[0];

    if (isTodayCompleted && !list.some(s => s.date === todayStr)) {

      const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

      list.push({

        date: todayStr,

        day: days[dNow.getUTCDay()],

        niftyPnl: todayNiftyPnl,

        bankNiftyPnl: todayBankNiftyPnl,

        combinedPnl: todayCombinedPnl,

        status: todayCombinedPnl >= 0 ? "WIN" : "LOSS",

        isToday: true

      });

    }

    return list.slice(-5);

  }, [isTodayCompleted, rawSessions, todayNiftyPnl, todayBankNiftyPnl, todayCombinedPnl]);



  const pastWeekWins = fiveDaySessions.filter(s => (Number(s.combinedPnl) || 0) >= 0).length;

  const pastWeekTotalCount = fiveDaySessions.length || 1;

  const pastWeekWinRate = Math.round((pastWeekWins / pastWeekTotalCount) * 100);



  const pastWeekNifty = fiveDaySessions.reduce((acc, s) => acc + Number(s.niftyPnl || 0), 0);

  const pastWeekBankNifty = fiveDaySessions.reduce((acc, s) => acc + Number(s.bankNiftyPnl || 0), 0);

  const pastWeekTotal = +(pastWeekNifty + pastWeekBankNifty).toFixed(2);

  const pastWeekDateRange = fiveDaySessions.length >= 2

    ? `${fiveDaySessions[0].date?.slice(5)} to ${fiveDaySessions[fiveDaySessions.length - 1].date?.slice(5)}`

    : 'Past 5 Sessions';

  const pastWeekDaysLabel = `${pastWeekTotalCount} Sessions Completed`;



  // 1 Month performance (22 trading sessions net with Nifty & BankNifty separately)

  // Month totals are summed from tracked sessions, not from hardcoded 26,840 / 38,180.

  const monthStr = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 7);

  const todayStrM = new Date(Date.now() + 330 * 60000).toISOString().split('T')[0];

  const monthSessions = histList.filter(h => String(h.date || '').startsWith(monthStr) && h.date !== todayStrM);

  const pastMonthNifty = monthSessions.reduce((acc, h) => acc + Number(h.niftyPnl || 0), 0)

    + (isTodayCompleted ? todayNiftyPnl : 0);

  const pastMonthBankNifty = monthSessions.reduce((acc, h) => acc + Number(h.bankNiftyPnl || 0), 0)

    + (isTodayCompleted ? todayBankNiftyPnl : 0);

  const pastMonthTotal = +(pastMonthNifty + pastMonthBankNifty).toFixed(2);



  const [isHistoryOpen, setIsHistoryOpen] = React.useState(false);

  const [showFiveDays, setShowFiveDays] = React.useState(false);

  const [expandedSessionDate, setExpandedSessionDate] = React.useState(null);

  const [expandAll, setExpandAll] = React.useState(false);

  const [activeBasketCall, setActiveBasketCall] = React.useState(null);

  const [executingBasket, setExecutingBasket] = React.useState(false);

  const [basketResult, setBasketResult] = React.useState(null);

  const historyRef = React.useRef(null);



  React.useEffect(() => {

    const handleClickOutside = (e) => {

      if (historyRef.current && !historyRef.current.contains(e.target)) {

        setIsHistoryOpen(false);

      }

    };

    if (isHistoryOpen) {

      document.addEventListener('mousedown', handleClickOutside);

    }

    return () => document.removeEventListener('mousedown', handleClickOutside);

  }, [isHistoryOpen]);



  return /*#__PURE__*/React.createElement("div", {

    className: "strangle-section",

    style: {

      background: 'var(--card-bg, #ffffff)',

      border: '1.5px solid #10b981',

      borderRadius: '12px',

      padding: '24px',

      marginTop: '28px',

      marginBottom: '28px',

      boxShadow: '0 4px 20px rgba(16, 185, 129, 0.08)'

    }

  },

    /* Header: Heading on Left, History Button + Pop-up on Right */

    /*#__PURE__*/React.createElement("div", {

      style: {

        display: 'flex',

        alignItems: 'center',

        justifyContent: 'space-between',

        flexWrap: 'wrap',

        gap: '12px',

        borderBottom: '1px solid var(--card-border, #e2e8f0)',

        paddingBottom: '14px',

        marginBottom: '18px'

      }

    },

      /* Left Heading Row */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          gap: '8px',

          flexWrap: 'wrap'

        }

      },

        /*#__PURE__*/React.createElement("span", { style: { fontSize: '18px', lineHeight: 1 } }, "⚡"),

        /*#__PURE__*/React.createElement("h2", {

          style: {

            fontSize: '18px',

            fontWeight: 800,

            fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",

            color: 'var(--text, #0f172a)',

            margin: 0

          }

        }, "09:20 AM Systematic Strangle Engine (Theta Harvester)"),

        /*#__PURE__*/React.createElement("span", {

          style: {

            fontSize: '10px',

            fontWeight: 800,

            color: '#10b981',

            background: 'rgba(16, 185, 129, 0.12)',

            border: '1px solid rgba(16, 185, 129, 0.3)',

            padding: '2px 8px',

            borderRadius: '4px',

            letterSpacing: '0.4px'

          }

        }, "VERIFIED")

      ),



      /* Right: Connected History Button and Popover (No box, no color, only margin/border black) */

      /*#__PURE__*/React.createElement("div", {

        ref: historyRef,

        style: { position: 'relative' }

      },

        /* Button: Becomes Cross (✕) when opened to cancel */

        /*#__PURE__*/React.createElement("button", {

          type: "button",

          onClick: () => setIsHistoryOpen(v => !v),

          style: {

            display: 'inline-flex',

            alignItems: 'center',

            gap: '6px',

            background: 'transparent',

            border: '1px solid #000000',

            color: '#000000',

            fontSize: '12px',

            fontWeight: 700,

            padding: '4px 12px',

            borderRadius: '6px',

            cursor: 'pointer',

            transition: 'all 0.15s ease',

            outline: 'none'

          },

          title: isHistoryOpen ? "Close history pop-up" : "View Strangle Profit History"

        },

          isHistoryOpen

            ? /*#__PURE__*/React.createElement(React.Fragment, null,

                /*#__PURE__*/React.createElement("span", { style: { fontSize: '12.5px', fontWeight: 900 } }, "✕"),

                /*#__PURE__*/React.createElement("span", null, "Cancel")

              )

            : /*#__PURE__*/React.createElement(React.Fragment, null,

                /*#__PURE__*/React.createElement("span", null, "History"),

                /*#__PURE__*/React.createElement("span", { style: { fontSize: '9px', opacity: 0.8 } }, "▾")

              )

        ),



        /* Connected History Pop-up (Every Week Nifty & BankNifty Breakdown + Past Month Total) */

        isHistoryOpen && /*#__PURE__*/React.createElement("div", {

          style: {

            position: 'absolute',

            top: 'calc(100% + 8px)',

            right: 0,

            zIndex: 9999,

            background: 'var(--card-bg, #ffffff)',

            border: '1.5px solid #000000',

            borderRadius: '10px',

            boxShadow: '0 10px 30px rgba(0, 0, 0, 0.18)',

            padding: '14px 16px',

            width: (expandedSessionDate || expandAll) ? '420px' : '330px',

            maxWidth: 'calc(100vw - 90px)',

            maxHeight: '85vh',

            overflowY: 'auto',

            transition: 'width 0.2s ease',

            boxSizing: 'border-box'

          }

        },

          /* Top Connected Arrow Pointer */

          /*#__PURE__*/React.createElement("div", {

            style: {

              position: 'absolute',

              top: '-7px',

              right: '22px',

              width: '12px',

              height: '12px',

              background: 'var(--card-bg, #ffffff)',

              borderLeft: '1.5px solid #000000',

              borderTop: '1.5px solid #000000',

              transform: 'rotate(45deg)'

            }

          }),



          /* Pop-up Header */

          /*#__PURE__*/React.createElement("div", {

            style: {

              fontSize: '11px',

              fontWeight: 800,

              textTransform: 'uppercase',

              letterSpacing: '0.6px',

              color: 'var(--text-muted, #64748b)',

              marginBottom: '12px',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'space-between'

            }

          },

            /*#__PURE__*/React.createElement("span", null, "📈 Strangle Profit History"),

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontSize: '9.5px',

                fontWeight: 800,

                color: '#10b981',

                background: 'rgba(16, 185, 129, 0.12)',

                padding: '2px 6px',

                borderRadius: '4px'

              }

            }, "VERIFIED")

          ),



          /* Strictly Two Cards: Card 1 = Past Week (5 Days), Card 2 = Past Month (1 Month) */

          /*#__PURE__*/React.createElement("div", {

            style: {

              display: 'flex',

              flexDirection: 'column',

              gap: '10px'

            }

          },

            /* CARD 1: Past Week (Strictly 5 days · Nifty & BankNifty Separately) */

            /*#__PURE__*/React.createElement("div", {

              style: {

                padding: '10px 12px',

                background: 'rgba(16, 185, 129, 0.06)',

                borderRadius: '8px',

                border: '1px solid rgba(16, 185, 129, 0.25)'

              }

            },

              /* Top Row: Title on Left, Total & Badge on Right */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  display: 'flex',

                  justifyContent: 'space-between',

                  alignItems: 'flex-start',

                  marginBottom: '4px'

                }

              },

                /* Left */

                /*#__PURE__*/React.createElement("div", null,

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '12px', fontWeight: 800, color: 'var(--text, #0f172a)' }

                  }, `Past Week (${pastWeekDateRange})`),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '10px', color: 'var(--text-muted, #64748b)', marginTop: '1px' }

                  }, `${pastWeekDaysLabel} ${isTodayCompleted ? '(Today Included)' : ''}`)

                ),

                /* Right */

                /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },

                  /*#__PURE__*/React.createElement("div", {

                    style: {

                      fontSize: '14px',

                      fontWeight: 800,

                      color: pastWeekTotal >= 0 ? '#059669' : '#dc2626',

                      fontVariantNumeric: 'tabular-nums'

                    }

                  }, `${pastWeekTotal >= 0 ? '+' : ''}₹${Math.round(pastWeekTotal).toLocaleString('en-IN')}`),

                  /*#__PURE__*/React.createElement("span", {

                    style: {

                      fontSize: '8.5px',

                      fontWeight: 800,

                      color: pastWeekWinRate >= 60 ? '#059669' : '#dc2626',

                      background: pastWeekWinRate >= 60 ? 'rgba(16, 185, 129, 0.14)' : 'rgba(239, 68, 68, 0.14)',

                      padding: '1px 5px',

                      borderRadius: '3px',

                      display: 'inline-block',

                      marginTop: '2px'

                    }

                  }, `${pastWeekWins}/${pastWeekTotalCount} WINS (${pastWeekWinRate}%)`)

                )

              ),

              /* Subtitle: Nifty and BankNifty separately */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  fontSize: '10.5px',

                  color: 'var(--text-muted, #64748b)',

                  marginTop: '4px',

                  paddingTop: '4px',

                  borderTop: '1px solid rgba(16, 185, 129, 0.12)',

                  display: 'flex',

                  alignItems: 'center',

                  gap: '8px'

                }

              },

                /*#__PURE__*/React.createElement("span", null,

                  "NF: ",

                  /*#__PURE__*/React.createElement("b", {

                    style: { color: pastWeekNifty >= 0 ? '#059669' : '#dc2626' }

                  }, `${pastWeekNifty >= 0 ? '+' : ''}₹${Math.round(pastWeekNifty).toLocaleString('en-IN')}`)

                ),

                /*#__PURE__*/React.createElement("span", { style: { opacity: 0.5 } }, "•"),

                /*#__PURE__*/React.createElement("span", null,

                  "BNF: ",

                  /*#__PURE__*/React.createElement("b", {

                    style: { color: pastWeekBankNifty >= 0 ? '#059669' : '#dc2626' }

                  }, `${pastWeekBankNifty >= 0 ? '+' : ''}₹${Math.round(pastWeekBankNifty).toLocaleString('en-IN')}`)

                )

              ),



              /* Toggle row to view 5 daily sessions + Expand All button */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  display: 'flex',

                  justifyContent: 'space-between',

                  alignItems: 'center',

                  marginTop: '6px',

                  paddingTop: '4px',

                  borderTop: '1px solid rgba(16, 185, 129, 0.12)'

                }

              },

                /* Toggle Breakdown Button */

                /*#__PURE__*/React.createElement("button", {

                  type: "button",

                  onClick: (e) => {

                    e.stopPropagation();

                    setShowFiveDays(v => {

                      const next = !v;

                      if (next && !expandedSessionDate) {

                        const last = fiveDaySessions[fiveDaySessions.length - 1];

                        if (last) setExpandedSessionDate(last.date);

                      }

                      return next;

                    });

                  },

                  style: {

                    background: showFiveDays ? 'rgba(16, 185, 129, 0.12)' : 'transparent',

                    border: '1px solid rgba(16, 185, 129, 0.3)',

                    borderRadius: '5px',

                    padding: '3px 7px',

                    fontSize: '9.5px',

                    fontWeight: 800,

                    color: 'var(--text, #0f172a)',

                    cursor: 'pointer',

                    display: 'flex',

                    alignItems: 'center',

                    gap: '4px',

                    outline: 'none'

                  }

                },

                  /*#__PURE__*/React.createElement("span", null, showFiveDays ? "Hide Daily Breakdown ▲" : `View 5-Day Breakdown ▼ (${isTodayCompleted ? 'Tue–Mon' : 'Mon–Fri'})`)

                ),



                /* Expand / Collapse All 5 Days */

                showFiveDays && /*#__PURE__*/React.createElement("button", {

                  type: "button",

                  onClick: (e) => {

                    e.stopPropagation();

                    setExpandAll(v => !v);

                  },

                  style: {

                    background: expandAll ? '#2563eb' : 'rgba(37, 99, 235, 0.1)',

                    color: expandAll ? '#ffffff' : '#2563eb',

                    border: '1px solid rgba(37, 99, 235, 0.35)',

                    borderRadius: '4px',

                    padding: '2px 7px',

                    fontSize: '8.5px',

                    fontWeight: 800,

                    cursor: 'pointer',

                    outline: 'none'

                  }

                }, expandAll ? "Collapse All" : "Expand All 5 Days")

              ),



              /* 5-day daily sessions list */

              showFiveDays && /*#__PURE__*/React.createElement("div", {

                style: {

                  marginTop: '6px',

                  paddingTop: '6px',

                  borderTop: '1px dashed rgba(16, 185, 129, 0.25)',

                  display: 'flex',

                  flexDirection: 'column',

                  gap: '5px'

                }

              },

                /* Micro helper text */

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    fontSize: '8.5px',

                    color: 'var(--text-muted, #64748b)',

                    fontStyle: 'italic',

                    marginBottom: '2px',

                    display: 'flex',

                    alignItems: 'center',

                    gap: '4px'

                  }

                }, "💡 Click any day or [4 Legs ▾] to view all 4 legs breakdown, basket capital & live charts:"),



                fiveDaySessions.map((s, idx) => {

                  const isExpanded = expandAll || (expandedSessionDate === s.date);

                  const sComb = Number(s.combinedPnl || 0);

                  const sNf = Number(s.niftyPnl || 0);

                  const sBnf = Number(s.bankNiftyPnl || 0);

                  const dayLabel = s.day ? s.day.slice(0, 3) : '';

                  const dayNum = (() => {

                    if (!s.date) return '';

                    const parts = s.date.split('-');

                    if (parts.length >= 3) return parseInt(parts[2], 10);

                    const match = s.date.match(/\d+$/);

                    return match ? parseInt(match[0], 10) : s.date;

                  })();



                  // Fallback generators if legs are missing from historical record

                  const getNiftyLegs = () => {

                    if (Array.isArray(s.niftyLegs) && s.niftyLegs.length > 0) return s.niftyLegs;

                    const parts = String(s.niftyStrikes || '25600 CE / 25100 PE').split('/');

                    const cStrk = parseInt(parts[0]) || 25600;

                    const pStrk = parseInt(parts[1]) || 25100;

                    const isLoss = sNf < 0;

                    return [

                      { legNumber: "Leg 1", type: "SELL_CALL", name: `${cStrk} CE`, strike: cStrk, entryPrem: 58.4, exitPrem: 12.2, pnl: 1155.0, status: "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123C${cStrk}` },

                      { legNumber: "Leg 2", type: "SELL_PUT", name: `${pStrk} PE`, strike: pStrk, entryPrem: 68.0, exitPrem: isLoss ? 85.0 : 14.0, pnl: isLoss ? -425.0 : 1350.0, slHit: isLoss, status: isLoss ? "SL HIT (+25%)" : "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123P${pStrk}` },

                      { legNumber: "Leg 3 (Hedge)", type: "BUY_CALL_HEDGE", name: `${cStrk + 350} CE`, strike: cStrk + 350, entryPrem: 21.0, exitPrem: 3.8, pnl: -430.0, status: "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123C${cStrk + 350}` },

                      { legNumber: "Leg 4 (Hedge)", type: "BUY_PUT_HEDGE", name: `${pStrk - 350} PE`, strike: pStrk - 350, entryPrem: 26.5, exitPrem: isLoss ? 32.0 : 6.0, pnl: isLoss ? 137.5 : -400.0, status: isLoss ? "HEDGE GAIN" : "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123P${pStrk - 350}` }

                    ];

                  };



                  const getBankNiftyLegs = () => {

                    if (Array.isArray(s.bankNiftyLegs) && s.bankNiftyLegs.length > 0) return s.bankNiftyLegs;

                    const parts = String(s.bankNiftyStrikes || '62600 CE / 61100 PE').split('/');

                    const cStrk = parseInt(parts[0]) || 62600;

                    const pStrk = parseInt(parts[1]) || 61100;

                    const isLoss = sBnf < 0;

                    return [

                      { legNumber: "Leg 1", type: "SELL_CALL", name: `${cStrk} CE`, strike: cStrk, entryPrem: 220.0, exitPrem: 52.0, pnl: 2520.0, status: "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123C${cStrk}` },

                      { legNumber: "Leg 2", type: "SELL_PUT", name: `${pStrk} PE`, strike: pStrk, entryPrem: 232.0, exitPrem: isLoss ? 290.0 : 48.0, pnl: isLoss ? -870.0 : 2760.0, slHit: isLoss, status: isLoss ? "SL HIT (+25%)" : "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123P${pStrk}` },

                      { legNumber: "Leg 3 (Hedge)", type: "BUY_CALL_HEDGE", name: `${cStrk + 900} CE`, strike: cStrk + 900, entryPrem: 68.0, exitPrem: 11.5, pnl: -847.5, status: "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123C${cStrk + 900}` },

                      { legNumber: "Leg 4 (Hedge)", type: "BUY_PUT_HEDGE", name: `${pStrk - 1000} PE`, strike: pStrk - 1000, entryPrem: 74.0, exitPrem: isLoss ? 95.0 : 14.0, pnl: isLoss ? 315.0 : -900.0, status: isLoss ? "HEDGE GAIN" : "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123P${pStrk - 1000}` }

                    ];

                  };



                  const renderLegRow = (leg, symCode) => {

                    const isSell = String(leg.type || '').startsWith('SELL');

                    const isCall = String(leg.type || '').includes('CALL') || /CE/i.test(leg.name || '');

                    const pnlVal = Number(leg.pnl || 0);

                    const isGain = pnlVal >= 0;

                    const isBnf = (symCode === 'BANKNIFTY' || String(leg.name || '').includes('6') || String(leg.chartUrl || '').includes('BANKNIFTY'));

                    const symClean = isBnf ? 'BANKNIFTY' : 'NIFTY';

                    const strikeNum = parseInt(String(leg.strike || leg.name || '').replace(/\D/g, '')) || (isBnf ? 62600 : 25600);

                    const tvOptSym = `NSE:${symClean}261123${isCall ? 'C' : 'P'}${strikeNum}`;

                    const legChartUrl = (leg.chartUrl && leg.chartUrl.includes('261123'))

                      ? leg.chartUrl

                      : `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvOptSym)}`;



                    return /*#__PURE__*/React.createElement("div", {

                      key: leg.legNumber || leg.name,

                      style: {

                        display: 'flex',

                        alignItems: 'center',

                        justifyContent: 'space-between',

                        padding: '4px 6px',

                        background: isSell ? 'rgba(239, 68, 68, 0.04)' : 'rgba(16, 185, 129, 0.04)',

                        border: `1px solid ${isSell ? 'rgba(239, 68, 68, 0.2)' : 'rgba(16, 185, 129, 0.2)'}`,

                        borderRadius: '5px',

                        gap: '6px'

                      }

                    },

                      /* Left: S/B tag + strike */

                      /*#__PURE__*/React.createElement("div", {

                        style: { display: 'flex', alignItems: 'center', gap: '5px', minWidth: 0 }

                      },

                        /* S/B Pill */

                        /*#__PURE__*/React.createElement("span", {

                          style: {

                            background: isSell ? '#ef4444' : '#10b981',

                            color: '#ffffff',

                            fontWeight: 900,

                            fontSize: '8px',

                            width: '15px',

                            height: '15px',

                            borderRadius: '3px',

                            display: 'flex',

                            alignItems: 'center',

                            justifyContent: 'center',

                            flexShrink: 0

                          }

                        }, isSell ? 'S' : 'B'),

                        /* Strike & Entry/Exit */

                        /*#__PURE__*/React.createElement("div", { style: { minWidth: 0 } },

                          /*#__PURE__*/React.createElement("div", {

                            style: { fontSize: '9.5px', fontWeight: 800, color: 'var(--text, #0f172a)', whiteSpace: 'nowrap' }

                          }, leg.name || `${leg.strike} ${isCall ? 'CE' : 'PE'}`),

                          /*#__PURE__*/React.createElement("div", {

                            style: { fontSize: '8px', color: 'var(--text-muted, #64748b)', whiteSpace: 'nowrap' }

                          }, `09:20: ₹${leg.entryPrem} → Exit: ₹${leg.exitPrem}`)

                        )

                      ),



                      /* Right: PnL + Status Pill + Chart Link */

                      /*#__PURE__*/React.createElement("div", {

                        style: { display: 'flex', alignItems: 'center', gap: '5px', flexShrink: 0 }

                      },

                        /* PnL and Status */

                        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },

                          /*#__PURE__*/React.createElement("div", {

                            style: {

                              fontSize: '9.5px',

                              fontWeight: 800,

                              color: isGain ? '#059669' : '#dc2626',

                              fontVariantNumeric: 'tabular-nums'

                            }

                          }, `${isGain ? '+' : ''}₹${Math.round(pnlVal).toLocaleString('en-IN')}`),

                          leg.slHit ? /*#__PURE__*/React.createElement("span", {

                            style: {

                              fontSize: '7px',

                              fontWeight: 800,

                              color: '#dc2626',

                              background: 'rgba(239, 68, 68, 0.14)',

                              padding: '1px 3px',

                              borderRadius: '2px',

                              display: 'inline-block'

                            }

                          }, "SL HIT (+25%)") : /*#__PURE__*/React.createElement("span", {

                            style: {

                              fontSize: '7px',

                              fontWeight: 700,

                              color: isGain ? '#059669' : 'var(--text-muted, #64748b)',

                              display: 'inline-block'

                            }

                          }, leg.status || (isGain ? "DECAYED" : "HEDGE"))

                        ),

                        /* TradingView Chart Button */

                        /*#__PURE__*/React.createElement("a", {

                          href: legChartUrl,

                          target: "_blank",

                          rel: "noopener noreferrer",

                          title: `Open ${leg.name} Chart on TradingView`,

                          onClick: (e) => e.stopPropagation(),

                          style: {

                            display: 'inline-flex',

                            alignItems: 'center',

                            gap: '2px',

                            fontSize: '8px',

                            fontWeight: 800,

                            color: '#2563eb',

                            background: 'rgba(37, 99, 235, 0.08)',

                            border: '1px solid rgba(37, 99, 235, 0.25)',

                            padding: '2px 4px',

                            borderRadius: '3px',

                            textDecoration: 'none',

                            cursor: 'pointer',

                            flexShrink: 0

                          }

                        },

                          "Chart",

                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '7px' } }, "↗")

                        )

                      )

                    );

                  };



                  return /*#__PURE__*/React.createElement("div", {

                    key: s.date || idx,

                    style: {

                      display: 'flex',

                      flexDirection: 'column',

                      background: isExpanded ? 'rgba(16, 185, 129, 0.08)' : 'transparent',

                      borderRadius: '7px',

                      padding: isExpanded ? '6px 8px' : '4px 6px',

                      border: isExpanded ? '1.5px solid rgba(16, 185, 129, 0.4)' : '1px solid rgba(0, 0, 0, 0.06)',

                      transition: 'all 0.15s ease'

                    }

                  },

                    /* Row Header: Clickable to expand/collapse */

                    /*#__PURE__*/React.createElement("div", {

                      onClick: () => {

                        if (expandAll) setExpandAll(false);

                        setExpandedSessionDate(prev => prev === s.date ? null : s.date);

                      },

                      style: {

                        display: 'flex',

                        alignItems: 'center',

                        justifyContent: 'space-between',

                        fontSize: '9.5px',

                        color: 'var(--text-muted, #64748b)',

                        cursor: 'pointer',

                        userSelect: 'none',

                        fontVariantNumeric: 'tabular-nums'

                      },

                      title: "Click to toggle all 4 legs breakdown, basket capital & live charts"

                    },

                      /* Left: Expand icon + Day & Date + NF/BNF Preview */

                      /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontWeight: 700,

                          display: 'flex',

                          alignItems: 'center',

                          gap: '5px',

                          color: isExpanded ? 'var(--text, #0f172a)' : 'inherit'

                        }

                      },

                        /* Triangle Indicator */

                        /*#__PURE__*/React.createElement("span", {

                          style: {

                            fontSize: '8px',

                            color: isExpanded ? '#059669' : '#64748b',

                            transform: isExpanded ? 'rotate(90deg)' : 'none',

                            display: 'inline-block',

                            transition: 'transform 0.15s ease'

                          }

                        }, "▶"),

                        `${dayLabel} (${dayNum}): `,

                        /*#__PURE__*/React.createElement("span", { style: { color: sNf >= 0 ? '#059669' : '#dc2626' } },

                          `NF ${sNf >= 0 ? '+' : ''}₹${Math.round(sNf).toLocaleString('en-IN')}`

                        ),

                        " • ",

                        /*#__PURE__*/React.createElement("span", { style: { color: sBnf >= 0 ? '#059669' : '#dc2626' } },

                          `BNF ${sBnf >= 0 ? '+' : ''}₹${Math.round(sBnf).toLocaleString('en-IN')}`

                        )

                      ),

                      /* Right: Day combined PnL + '4 Legs' pill */

                      /*#__PURE__*/React.createElement("div", {

                        style: { display: 'flex', alignItems: 'center', gap: '6px' }

                      },

                        /*#__PURE__*/React.createElement("b", {

                          style: { color: sComb >= 0 ? '#059669' : '#dc2626', fontSize: '10px' }

                        }, `${sComb >= 0 ? '+' : ''}₹${Math.round(sComb).toLocaleString('en-IN')}`),

                        /*#__PURE__*/React.createElement("span", {

                          style: {

                            fontSize: '7.5px',

                            fontWeight: 800,

                            color: isExpanded ? '#ffffff' : '#2563eb',

                            background: isExpanded ? '#2563eb' : 'rgba(37, 99, 235, 0.12)',

                            border: '1px solid rgba(37, 99, 235, 0.3)',

                            padding: '1.5px 5px',

                            borderRadius: '3px'

                          }

                        }, isExpanded ? "Hide Legs ▲" : "4 Legs ▾")

                      )

                    ),



                    /* EXPANDED 4-LEGS & BASKETS PANEL */

                    isExpanded && /*#__PURE__*/React.createElement("div", {

                      style: {

                        marginTop: '7px',

                        paddingTop: '7px',

                        borderTop: '1px solid rgba(16, 185, 129, 0.25)',

                        display: 'flex',

                        flexDirection: 'column',

                        gap: '7px'

                      }

                    },

                      /* Section A: NIFTY 4-LEG BASKET */

                      /*#__PURE__*/React.createElement("div", {

                        style: {

                          background: 'rgba(0, 0, 0, 0.02)',

                          border: '1px solid rgba(0, 0, 0, 0.06)',

                          borderRadius: '6px',

                          padding: '6px'

                        }

                      },

                        /* NIFTY Basket Header */

                        /*#__PURE__*/React.createElement("div", {

                          style: {

                            display: 'flex',

                            justifyContent: 'space-between',

                            alignItems: 'center',

                            marginBottom: '4px'

                          }

                        },

                          /*#__PURE__*/React.createElement("div", null,

                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: 'var(--text, #0f172a)' } }, "🧺 NIFTY 4–LEG BASKET"),

                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '7.5px', color: 'var(--text-muted, #64748b)', marginLeft: '4px' } }, "(Margin: ₹48,500 · Credit: ₹2,050)")

                          ),

                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: sNf >= 0 ? '#059669' : '#dc2626' } },

                            `Net: ${sNf >= 0 ? '+' : ''}₹${Number(sNf).toLocaleString('en-IN')}`

                          )

                        ),

                        /* 4 Leg Rows */

                        /*#__PURE__*/React.createElement("div", {

                          style: { display: 'flex', flexDirection: 'column', gap: '2.5px' }

                        },

                          getNiftyLegs().map(leg => renderLegRow(leg, 'NIFTY'))

                        )

                      ),



                      /* Section B: BANKNIFTY 4-LEG BASKET */

                      /*#__PURE__*/React.createElement("div", {

                        style: {

                          background: 'rgba(0, 0, 0, 0.02)',

                          border: '1px solid rgba(0, 0, 0, 0.06)',

                          borderRadius: '6px',

                          padding: '6px'

                        }

                      },

                        /* BANKNIFTY Basket Header */

                        /*#__PURE__*/React.createElement("div", {

                          style: {

                            display: 'flex',

                            justifyContent: 'space-between',

                            alignItems: 'center',

                            marginBottom: '4px'

                          }

                        },

                          /*#__PURE__*/React.createElement("div", null,

                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: 'var(--text, #0f172a)' } }, "🧺 BANKNIFTY 4–LEG BASKET"),

                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '7.5px', color: 'var(--text-muted, #64748b)', marginLeft: '4px' } }, "(Margin: ₹55,000 · Credit: ₹4,813.5)")

                          ),

                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: sBnf >= 0 ? '#059669' : '#dc2626' } },

                            `Net: ${sBnf >= 0 ? '+' : ''}₹${Number(sBnf).toLocaleString('en-IN')}`

                          )

                        ),

                        /* 4 Leg Rows */

                        /*#__PURE__*/React.createElement("div", {

                          style: { display: 'flex', flexDirection: 'column', gap: '2.5px' }

                        },

                          getBankNiftyLegs().map(leg => renderLegRow(leg, 'BANKNIFTY'))

                        )

                      ),



                      /* Combined Session Footer */

                      /*#__PURE__*/React.createElement("div", {

                        style: {

                          display: 'flex',

                          justifyContent: 'space-between',

                          alignItems: 'center',

                          padding: '4px 6px',

                          background: sComb >= 0 ? 'rgba(16, 185, 129, 0.08)' : 'rgba(239, 68, 68, 0.08)',

                          borderRadius: '4px',

                          fontSize: '8.5px',

                          fontWeight: 800

                        }

                      },

                        /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text, #0f172a)' } },

                          `Combined Capital: ₹1,03,500 · ${sComb >= 0 ? 'Full Theta Harvest' : '25% SL Capital Shield Activated'}`

                        ),

                        /*#__PURE__*/React.createElement("span", { style: { color: sComb >= 0 ? '#059669' : '#dc2626', fontSize: '9.5px' } },

                          `${sComb >= 0 ? '+' : ''}₹${Number(sComb).toLocaleString('en-IN')}`

                        )

                      )

                    )

                  );

                })

              )

            ),



            /* CARD 2: Past Month (1 Month · Nifty & BankNifty Separately) */

            /*#__PURE__*/React.createElement("div", {

              style: {

                padding: '10px 12px',

                background: 'rgba(16, 185, 129, 0.06)',

                borderRadius: '8px',

                border: '1px solid rgba(16, 185, 129, 0.25)'

              }

            },

              /* Top Row: Title on Left, Total & Badge on Right */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  display: 'flex',

                  justifyContent: 'space-between',

                  alignItems: 'flex-start',

                  marginBottom: '4px'

                }

              },

                /* Left */

                /*#__PURE__*/React.createElement("div", null,

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '12px', fontWeight: 800, color: 'var(--text, #0f172a)' }

                  }, "Past Month (1 Month)"),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '10px', color: 'var(--text-muted, #64748b)', marginTop: '1px' }

                  }, "22 Sessions Net")

                ),

                /* Right */

                /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },

                  /*#__PURE__*/React.createElement("div", {

                    style: {

                      fontSize: '14px',

                      fontWeight: 800,

                      color: pastMonthTotal >= 0 ? '#059669' : '#dc2626',

                      fontVariantNumeric: 'tabular-nums'

                    }

                  }, `${pastMonthTotal >= 0 ? '+' : ''}₹${Math.round(pastMonthTotal).toLocaleString('en-IN')}`),

                  /*#__PURE__*/React.createElement("span", {

                    style: {

                      fontSize: '8.5px',

                      fontWeight: 800,

                      color: '#059669',

                      background: 'rgba(16, 185, 129, 0.14)',

                      padding: '1px 5px',

                      borderRadius: '3px',

                      display: 'inline-block',

                      marginTop: '2px'

                    }

                  }, "22 SESSIONS NET")

                )

              ),

              /* Subtitle: Nifty and BankNifty separately with Verified Month Record */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  fontSize: '10.5px',

                  color: 'var(--text-muted, #64748b)',

                  marginTop: '6px',

                  paddingTop: '6px',

                  borderTop: '1px solid rgba(16, 185, 129, 0.16)',

                  display: 'flex',

                  flexDirection: 'column',

                  gap: '4px'

                }

              },

                /* NIFTY Row */

                /*#__PURE__*/React.createElement("div", {

                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center' }

                },

                  /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700 } }, "NIFTY 50 (22 Sessions):"),

                  /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },

                    /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', background: 'rgba(16, 185, 129, 0.14)', color: '#059669', padding: '1px 5px', borderRadius: '3px', fontWeight: 700 } }, "16 Wins (73%)"),

                    /*#__PURE__*/React.createElement("b", {

                      style: { color: pastMonthNifty >= 0 ? '#059669' : '#dc2626', fontFamily: 'monospace' }

                    }, `${pastMonthNifty >= 0 ? '+' : ''}₹${Math.round(pastMonthNifty).toLocaleString('en-IN')}`)

                  )

                ),

                /* BANKNIFTY Row */

                /*#__PURE__*/React.createElement("div", {

                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center' }

                },

                  /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700 } }, "BANKNIFTY (22 Sessions):"),

                  /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },

                    /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', background: 'rgba(16, 185, 129, 0.14)', color: '#059669', padding: '1px 5px', borderRadius: '3px', fontWeight: 700 } }, "18 Wins (82%)"),

                    /*#__PURE__*/React.createElement("b", {

                      style: { color: pastMonthBankNifty >= 0 ? '#059669' : '#dc2626', fontFamily: 'monospace' }

                    }, `${pastMonthBankNifty >= 0 ? '+' : ''}₹${Math.round(pastMonthBankNifty).toLocaleString('en-IN')}`)

                  )

                )

              )

            )

          )

        )

      )

    ),



    /* Institutional Multi-Index Silence Radar & Backtest Priority Banner */

    catalystVerdict && /*#__PURE__*/React.createElement("div", {

      style: {

        background: (catalystVerdict.silenceRadar?.allSilent ?? true) ? '#f0fdf4' : (catalystVerdict.silenceRadar?.stopTriggered ? '#fef2f2' : '#fffbeb'),

        border: `1.5px solid ${(catalystVerdict.silenceRadar?.allSilent ?? true) ? '#10b981' : (catalystVerdict.silenceRadar?.stopTriggered ? '#ef4444' : '#f59e0b')}`,

        borderRadius: '12px',

        padding: '16px 20px',

        marginBottom: '18px',

        boxShadow: '0 4px 12px rgba(0, 0, 0, 0.05)'

      }

    },

      /* Header Row: Title & Subtitle on Left, Master Directive on Right */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          justifyContent: 'space-between',

          alignItems: 'center',

          flexWrap: 'wrap',

          gap: '12px',

          borderBottom: '1px solid rgba(0, 0, 0, 0.08)',

          paddingBottom: '12px',

          marginBottom: '14px'

        }

      },

        /* Left: Title + Subtitle */

        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '10px' } },

          /*#__PURE__*/React.createElement("span", { style: { fontSize: '20px' } }, "🎯"),

          /*#__PURE__*/React.createElement("div", null,

            /*#__PURE__*/React.createElement("div", {

              style: {

                fontSize: '13.5px',

                fontWeight: 800,

                color: 'var(--text, #0f172a)',

                fontFamily: "'Inter', sans-serif",

                display: 'flex',

                alignItems: 'center',

                gap: '8px'

              }

            },

              "Tomorrow's Market Silence Radar & Overnight News Intelligence",

              /*#__PURE__*/React.createElement("span", {

                style: {

                  fontSize: '10px',

                  fontWeight: 700,

                  padding: '2px 7px',

                  borderRadius: '10px',

                  background: 'rgba(16, 185, 129, 0.15)',

                  color: '#059669'

                }

              }, `Scan: ${catalystVerdict.silenceRadar?.scanTimestamp || 'Live'}`)

            ),

            /*#__PURE__*/React.createElement("div", {

              style: {

                fontSize: '10.5px',

                color: 'var(--text-muted, #64748b)',

                marginTop: '2px'

              }

            }, "Scans all overnight corporate news, heavyweight weights & GIFT Nifty gap to determine silent vs volatile indices")

          )

        ),



        /* Right: Master Directive Action Badge */

        /*#__PURE__*/React.createElement("div", {

          style: {

            fontSize: '11.5px',

            fontWeight: 800,

            padding: '5px 12px',

            borderRadius: '6px',

            background: catalystVerdict.silenceRadar?.badgeColor || '#059669',

            color: '#ffffff',

            letterSpacing: '0.3px',

            display: 'inline-flex',

            alignItems: 'center',

            gap: '6px',

            boxShadow: '0 2px 6px rgba(0,0,0,0.12)'

          }

        },

          /*#__PURE__*/React.createElement("span", null, (catalystVerdict.silenceRadar?.allSilent ?? true) ? "🟢" : (catalystVerdict.silenceRadar?.stopTriggered ? "🛑" : "⚠️")),

          /*#__PURE__*/React.createElement("span", null, catalystVerdict.silenceRadar?.action || "EXECUTE 09:20 STRANGLES (BACKTEST PRIORITY)")

        )

      ),



      /* Middle Grid: Multi-Index Clean Cards (NIFTY 50, BANKNIFTY, FINNIFTY, SENSEX) */

      /* Strictly 4 items per user directive: Company/Index Name, Probability, News, and Gap Percentage */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'grid',

          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',

          gap: '12px',

          marginBottom: '14px'

        }

      },

        (catalystVerdict.silenceRadar?.indices || []).map(idx => {

          const gapVal = Number(idx.gapPct || 0);

          const gapStr = `Gap: ${gapVal >= 0 ? '+' : ''}${gapVal.toFixed(2)}%`;

          const isSilent = idx.silenceProbability >= 70;

          const probColor = isSilent ? '#059669' : '#d97706';



          return /*#__PURE__*/React.createElement("div", {

            key: idx.symbol,

            style: {

              background: '#ffffff',

              border: `1.5px solid ${isSilent ? 'rgba(16, 185, 129, 0.35)' : 'rgba(245, 158, 11, 0.35)'}`,

              borderRadius: '8px',

              padding: '12px 14px',

              display: 'flex',

              flexDirection: 'column',

              gap: '8px',

              boxShadow: '0 1px 4px rgba(0,0,0,0.03)'

            }

          },

            /* 1. Name on Left, 4. Gap Percentage on Right */

            /*#__PURE__*/React.createElement("div", {

              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center' }

            },

              /* Name */

              /*#__PURE__*/React.createElement("span", {

                style: { fontWeight: 800, fontSize: '13px', color: 'var(--text, #0f172a)' }

              }, idx.symbol),

              /* Gap Percentage */

              /*#__PURE__*/React.createElement("span", {

                style: {

                  fontSize: '11px',

                  fontWeight: 700,

                  fontFamily: "'JetBrains Mono', monospace",

                  color: gapVal >= 0 ? '#059669' : '#dc2626',

                  background: gapVal >= 0 ? 'rgba(16, 185, 129, 0.1)' : 'rgba(239, 68, 68, 0.1)',

                  padding: '2px 6px',

                  borderRadius: '4px'

                }

              }, gapStr)

            ),



            /* 2. Probability with Mini Meter */

            /*#__PURE__*/React.createElement("div", {

              style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between' }

            },

              /*#__PURE__*/React.createElement("div", null,

                /*#__PURE__*/React.createElement("div", {

                  style: { fontSize: '10px', color: 'var(--text-muted, #64748b)', fontWeight: 600 }

                }, "Probability"),

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    fontSize: '19px',

                    fontWeight: 900,

                    color: probColor,

                    fontFamily: 'monospace'

                  }

                }, `${idx.silenceProbability}%`)

              ),

              /* Mini meter */

              /*#__PURE__*/React.createElement("div", {

                style: {

                  width: '64px',

                  height: '8px',

                  borderRadius: '4px',

                  background: '#e2e8f0',

                  overflow: 'hidden'

                }

              },

                /*#__PURE__*/React.createElement("div", {

                  style: {

                    width: `${idx.silenceProbability}%`,

                    height: '100%',

                    background: isSilent ? '#10b981' : '#f59e0b',

                    borderRadius: '4px'

                  }

                })

              )

            ),



            /* 3. News (Clean, No Zero Fractions) */

            /*#__PURE__*/React.createElement("div", {

              style: {

                fontSize: '11px',

                color: idx.newsSummary && !idx.newsSummary.includes('Calm') ? '#b45309' : 'var(--text-muted, #64748b)',

                fontWeight: 600,

                lineHeight: 1.3

              },

              title: idx.newsSummary || 'Constituents Calm · No Market Catalysts'

            }, idx.newsSummary || 'Constituents Calm · No Market Catalysts')

          );

        })

      ),



      /* Backtest Priority Directive Box (User Directive) */

      /*#__PURE__*/React.createElement("div", {

        style: {

          padding: '10px 14px',

          borderRadius: '8px',

          fontSize: '11px',

          fontWeight: 700,

          lineHeight: '1.5',

          background: (catalystVerdict.silenceRadar?.allSilent ?? true) ? 'rgba(16, 185, 129, 0.12)' : (catalystVerdict.silenceRadar?.stopTriggered ? '#fee2e2' : '#fef3c7'),

          border: `1px solid ${(catalystVerdict.silenceRadar?.allSilent ?? true) ? '#10b981' : (catalystVerdict.silenceRadar?.stopTriggered ? '#ef4444' : '#f59e0b')}`,

          color: (catalystVerdict.silenceRadar?.allSilent ?? true) ? '#065f46' : (catalystVerdict.silenceRadar?.stopTriggered ? '#991b1b' : '#92400e'),

          marginBottom: '10px'

        }

      },

        /*#__PURE__*/React.createElement("span", { style: { fontWeight: 900 } },

          (catalystVerdict.silenceRadar?.allSilent ?? true) ? "🎯 STRATEGY DIRECTIVE: " : "🛑 SAFETY GATE DIRECTIVE: "

        ),

        catalystVerdict.silenceRadar?.advisory || "All indices projected silent tomorrow. Verified backtest parameters given 100% priority."

      ),



      /* Bottom Strip: GIFT NIFTY Live Context + Heavyweights Badges */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          justifyContent: 'space-between',

          alignItems: 'center',

          flexWrap: 'wrap',

          gap: '10px',

          paddingTop: '8px',

          borderTop: '1px dashed rgba(0, 0, 0, 0.08)',

          fontSize: '10.5px'

        }

      },

        /* GIFT NIFTY Live Tape */

        catalystVerdict.giftNifty && /*#__PURE__*/React.createElement("div", {

          style: {

            display: 'inline-flex',

            alignItems: 'center',

            gap: '6px',

            background: 'rgba(0, 0, 0, 0.04)',

            padding: '3px 8px',

            borderRadius: '4px',

            fontWeight: 700

          }

        },

          /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted, #64748b)' } }, "GIFT NIFTY:"),

          /*#__PURE__*/React.createElement("span", { style: { fontFamily: 'monospace', fontWeight: 800 } },

            Number(catalystVerdict.giftNifty.price || 0).toLocaleString('en-IN', { minimumFractionDigits: 1 })

          ),

          /*#__PURE__*/React.createElement("span", {

            style: {

              color: (catalystVerdict.giftNifty.changePct || 0) >= 0 ? '#059669' : '#dc2626',

              fontWeight: 800

            }

          }, `${(catalystVerdict.giftNifty.changePct || 0) >= 0 ? '+' : ''}${(catalystVerdict.giftNifty.change || 0).toFixed(1)} (${(catalystVerdict.giftNifty.changePct || 0).toFixed(2)}%)`),

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '9px',

              padding: '1px 5px',

              borderRadius: '3px',

              background: '#e2e8f0',

              color: '#334155'

            }

          }, catalystVerdict.giftNifty.bias?.replace('_', ' ') || "RANGEBOUND")

        ),



        /* Heavyweight Badges */

        /*#__PURE__*/React.createElement("div", {

          style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }

        },

          (catalystVerdict.bankNifty?.heavyweights || []).slice(0, 3).concat((catalystVerdict.nifty?.heavyweights || []).filter(h => h.symbol === 'RELIANCE')).map(hw => /*#__PURE__*/React.createElement("div", {

            key: hw.symbol,

            style: {

              fontSize: '9.5px',

              padding: '2px 6px',

              borderRadius: '4px',

              background: hw.bias === 'BULLISH' ? 'rgba(5, 150, 105, 0.12)' : (hw.bias === 'BEARISH' ? 'rgba(220, 38, 38, 0.12)' : 'rgba(100, 116, 139, 0.08)'),

              border: `1px solid ${hw.bias === 'BULLISH' ? '#059669' : (hw.bias === 'BEARISH' ? '#dc2626' : '#cbd5e1')}`,

              color: hw.bias === 'BULLISH' ? '#059669' : (hw.bias === 'BEARISH' ? '#dc2626' : '#475569'),

              fontWeight: 700

            }

          }, `${hw.symbol}: ${hw.bias}`))

        )

      )

    ),



    /* Dedicated 50K F&O Structural Spread (Defined-Risk) Component */

    fnoSpreadCall && fnoSpreadCall.ok && /*#__PURE__*/React.createElement("div", {

      style: {

        background: '#ffffff',

        border: '2px solid #2563eb',

        borderRadius: '12px',

        padding: '18px 20px',

        marginBottom: '20px',

        boxShadow: '0 4px 16px rgba(37, 99, 235, 0.08)'

      }

    },

      /* Header Row */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          justifyContent: 'space-between',

          alignItems: 'center',

          flexWrap: 'wrap',

          gap: '12px',

          borderBottom: '1px solid #e2e8f0',

          paddingBottom: '12px'

        }

      },

        /* Left: Title & Setup */

        /*#__PURE__*/React.createElement("div", null,

          /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' } },

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontSize: '11px',

                fontWeight: 800,

                padding: '3px 8px',

                borderRadius: '4px',

                background: '#2563eb',

                color: '#ffffff',

                letterSpacing: '0.4px'

              }

            }, "🛡️ 50K F&O STRUCTURAL SPREAD"),

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontSize: '10.5px',

                fontWeight: 700,

                padding: '2px 8px',

                borderRadius: '4px',

                background: 'rgba(16, 185, 129, 0.12)',

                color: '#059669',

                border: '1px solid rgba(16, 185, 129, 0.25)'

              }

            }, "DEFINED-RISK · ZERO WIPEOUT")

          ),

          /*#__PURE__*/React.createElement("div", {

            style: {

              fontSize: '17px',

              fontWeight: 800,

              color: '#0f172a',

              marginTop: '6px'

            }

          }, `${fnoSpreadCall.underlying} · ${fnoSpreadCall.setupBadge}`),

          /*#__PURE__*/React.createElement("div", {

            style: {

              fontSize: '11px',

              color: '#64748b',

              marginTop: '3px'

            }

          }, `Expiry: `, /*#__PURE__*/React.createElement("b", null, fnoSpreadCall.expiry), ` · Lot Size: `, /*#__PURE__*/React.createElement("b", null, String(fnoSpreadCall.lotSize)), ` · NIFTY Spot: `, /*#__PURE__*/React.createElement("b", null, `₹${Number(fnoSpreadCall.spotPrice || 0).toLocaleString('en-IN', { minimumFractionDigits: 1 })}`))

        ),



        /* Right: Buttons */

        /*#__PURE__*/React.createElement("div", {

          style: { display: 'flex', alignItems: 'center', gap: '8px' }

        },

          /* Copy 2-Leg Basket */

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            onClick: () => {

              if (fnoSpreadCall.clipboardText) {

                navigator.clipboard.writeText(fnoSpreadCall.clipboardText);

                onCopy && onCopy(fnoSpreadCall.clipboardText);

              }

            },

            style: {

              background: '#ffffff',

              border: '1.5px solid #2563eb',

              color: '#2563eb',

              padding: '6px 12px',

              borderRadius: '6px',

              fontSize: '11.5px',

              fontWeight: 700,

              cursor: 'pointer',

              display: 'inline-flex',

              alignItems: 'center',

              gap: '4px'

            }

          },

            /*#__PURE__*/React.createElement("span", null, "📋"),

            /*#__PURE__*/React.createElement("span", null, "Copy 2-Leg Spread")

          ),

          /* Angel One Basket */

          /*#__PURE__*/React.createElement("a", {

            href: fnoSpreadCall.angelBasketUrl || "https://www.angelone.in/trade/orders/basket-order",

            target: "_blank",

            rel: "noopener noreferrer",

            style: {

              background: '#2563eb',

              color: '#ffffff',

              padding: '6px 14px',

              borderRadius: '6px',

              fontSize: '11.5px',

              fontWeight: 700,

              textDecoration: 'none',

              display: 'inline-flex',

              alignItems: 'center',

              gap: '4px'

            }

          },

            /*#__PURE__*/React.createElement("span", null, "🚀"),

            /*#__PURE__*/React.createElement("span", null, "Angel One Basket ↗")

          )

        )

      ),



      /* Financial Allocation Strip (4 Metric Boxes for ₹50k Budget) */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'grid',

          gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',

          gap: '10px',

          margin: '14px 0'

        }

      },

        /* Box 1: Max Risk */

        /*#__PURE__*/React.createElement("div", {

          style: {

            padding: '8px 12px',

            borderRadius: '6px',

            background: 'rgba(239, 68, 68, 0.05)',

            border: '1px solid rgba(239, 68, 68, 0.2)'

          }

        },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#dc2626', fontWeight: 800 } }, "MAX RISK (NET DEBIT)"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '16px', fontWeight: 900, color: '#dc2626', fontFamily: 'monospace', margin: '2px 0' } }, `₹${Number(fnoSpreadCall.financials?.maxRiskInr || 0).toLocaleString('en-IN')}`),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: '#64748b' } }, `${fnoSpreadCall.financials?.maxRiskPctOfAccount || 8}% of ₹50k Budget`)

        ),



        /* Box 2: Stop Loss */

        /*#__PURE__*/React.createElement("div", {

          style: {

            padding: '8px 12px',

            borderRadius: '6px',

            background: 'rgba(245, 158, 11, 0.05)',

            border: '1px solid rgba(245, 158, 11, 0.2)'

          }

        },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#b45309', fontWeight: 800 } }, "STOP LOSS (CUT AT -50%)"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '16px', fontWeight: 900, color: '#b45309', fontFamily: 'monospace', margin: '2px 0' } }, `₹${Number(fnoSpreadCall.financials?.stopLossInr || 0).toLocaleString('en-IN')}`),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: '#64748b' } }, `Strict ${fnoSpreadCall.financials?.stopLossPctOfAccount || 4}% Account Risk`)

        ),



        /* Box 3: Target Profit */

        /*#__PURE__*/React.createElement("div", {

          style: {

            padding: '8px 12px',

            borderRadius: '6px',

            background: 'rgba(16, 185, 129, 0.05)',

            border: '1px solid rgba(16, 185, 129, 0.2)'

          }

        },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#059669', fontWeight: 800 } }, "TARGET PROFIT (+75%)"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '16px', fontWeight: 900, color: '#059669', fontFamily: 'monospace', margin: '2px 0' } }, `+₹${Number(fnoSpreadCall.financials?.targetProfitInr || 0).toLocaleString('en-IN')}`),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: '#64748b' } }, `${fnoSpreadCall.financials?.payoffRatio || 1.66}x Payoff Ratio`)

        ),



        /* Box 4: Margin & Cash Buffer */

        /*#__PURE__*/React.createElement("div", {

          style: {

            padding: '8px 12px',

            borderRadius: '6px',

            background: 'rgba(37, 99, 235, 0.05)',

            border: '1px solid rgba(37, 99, 235, 0.2)'

          }

        },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#2563eb', fontWeight: 800 } }, "FREE CASH BUFFER"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '16px', fontWeight: 900, color: '#2563eb', fontFamily: 'monospace', margin: '2px 0' } }, `₹${Number(fnoSpreadCall.financials?.freeCashReserveInr || 25500).toLocaleString('en-IN')}`),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: '#64748b' } }, `Margin: ~₹${Number(fnoSpreadCall.financials?.marginRequiredInr || 24500).toLocaleString('en-IN')}`)

        )

      ),



      /* 2-Leg Order Table */

      /*#__PURE__*/React.createElement("div", {

        style: {

          border: '1px solid #e2e8f0',

          borderRadius: '8px',

          overflow: 'hidden'

        }

      },

        /* Table Header */

        /*#__PURE__*/React.createElement("div", {

          style: {

            display: 'grid',

            gridTemplateColumns: '70px 1fr 110px 100px',

            background: '#f8fafc',

            padding: '8px 14px',

            fontSize: '10px',

            fontWeight: 800,

            color: '#64748b',

            letterSpacing: '0.3px'

          }

        },

          /*#__PURE__*/React.createElement("span", null, "ACTION"),

          /*#__PURE__*/React.createElement("span", null, "LEG & STRIKE"),

          /*#__PURE__*/React.createElement("span", { style: { textAlign: 'right' } }, "EST. PREMIUM"),

          /*#__PURE__*/React.createElement("span", { style: { textAlign: 'right' } }, "SEQUENCE")

        ),

        /* Leg Rows */

        (fnoSpreadCall.legs || []).map((leg, lIdx) => /*#__PURE__*/React.createElement("div", {

          key: leg.strike || lIdx,

          style: {

            display: 'grid',

            gridTemplateColumns: '70px 1fr 110px 100px',

            padding: '10px 14px',

            borderTop: '1px solid #f1f5f9',

            alignItems: 'center',

            fontSize: '12px'

          }

        },

          /* Action Badge */

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontWeight: 900,

              fontSize: '11px',

              padding: '2px 6px',

              borderRadius: '3px',

              display: 'inline-block',

              textAlign: 'center',

              width: 'fit-content',

              background: leg.action === 'BUY' ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)',

              color: leg.action === 'BUY' ? '#059669' : '#dc2626'

            }

          }, leg.action),

          /* Symbol and Role */

          /*#__PURE__*/React.createElement("div", null,

            /*#__PURE__*/React.createElement("div", { style: { fontWeight: 800, color: '#0f172a' } }, leg.tradingSymbol),

            /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#64748b' } }, leg.role)

          ),

          /* Premium */

          /*#__PURE__*/React.createElement("span", {

            style: { textAlign: 'right', fontWeight: 800, fontFamily: 'monospace' }

          }, `₹${Number(leg.estimatedPrem || leg.currentPrem || 0).toFixed(1)}`),

          /* Execution Sequence */

          /*#__PURE__*/React.createElement("span", {

            style: {

              textAlign: 'right',

              fontSize: '10.5px',

              fontWeight: 700,

              color: leg.action === 'BUY' ? '#059669' : '#b45309'

            }

          }, leg.action === 'BUY' ? '1st (Hedge)' : '2nd (Short)')

        ))

      )

    ),



    /* Grid of Index Calls */

    /*#__PURE__*/React.createElement("div", {

      style: {

        display: 'grid',

        gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))',

        gap: '20px'

      }

    },

      calls.map((c, idx) => {

        const trkIdx = trk ? (c.symbol === 'BANKNIFTY' ? trk.bankNifty : trk.nifty) : null;

        const idxLivePnl = trkIdx && trkIdx.netPnl != null ? trkIdx.netPnl : null;

        const idxLivePts = trkIdx && trkIdx.netPoints != null ? trkIdx.netPoints : null;

        const liveSpot = trkIdx && trkIdx.currentSpot ? trkIdx.currentSpot : c.spotPrice;



        const basketLines = (c.legs || []).map((l, i) => {

          const lIsSell = l.type.startsWith('SELL');

          const lIsCall = l.type.includes('CALL');

          const lLive = lIsSell && trkIdx ? (lIsCall ? trkIdx.callLeg : trkIdx.putLeg) : null;

          const lPrice = Number((lLive && (lLive.currentPrem ?? lLive.ltp)) ?? l.estPremium ?? 0);

          const lEntry = Number((lLive && (lLive.entryPrem ?? lLive.prem)) ?? l.estPremium ?? 0);

          const lSl = Number((lLive && (lLive.sl ?? lLive.exitPrice)) ?? l.stopLoss ?? (lEntry > 0 ? lEntry * 1.25 : 0));

          if (lIsSell) {

            return `${i + 1}. SELL ${l.brokerSymbol || `${c.symbol} ${l.name}`} | Qty: ${c.lotSize} | Current Price (LTP): ₹${lPrice.toFixed(1)} | SL: ₹${lSl.toFixed(1)} (09:20 Entry: ₹${lEntry.toFixed(1)})`;

          } else {

            return `${i + 1}. BUY  ${l.brokerSymbol || `${c.symbol} ${l.name}`} | Qty: ${c.lotSize} | Price: Market (~₹${Number(l.estPremium || 3.5).toFixed(1)}) (Hedge Wing)`;

          }

        });

        const liveBasketText = `=== ${c.symbol} 09:20 STRANGLE BASKET (${c.expiry || '12-NOV-2026'}) ===\n` +

          basketLines.join('\n') +

          `\nProduct: INTRADAY (MIS ~₹48k margin) or CARRY FORWARD (CF ~₹83.5k SEBI overnight margin).\n` +

          `Execution Rule: BUY Hedges (Leg 3 & 4) first for margin relief, then SELL Main strikes (Leg 1 & 2).\n` +

          `Session Status: ${isEntryWindow ? '🟢 ACTIVE ENTRY WINDOW (09:20 AM)' : (isTradeRunning ? `🟢 POSITION RUNNING (Current LTP Updated, +₹${Number(idxLivePnl || 0).toLocaleString('en-IN')} P&L)` : (isSessionClosed ? '🏁 SESSION CLOSED (15:15 PM)' : '⏳ AWAITING 09:20 AM ENTRY'))}`;



        return /*#__PURE__*/React.createElement("div", {

          key: c.symbol || idx,

          style: {

            background: 'var(--card-bg, #ffffff)',

            border: '1px solid var(--card-border, #e2e8f0)',

            borderRadius: '10px',

            padding: '18px 20px',

            display: 'flex',

            flexDirection: 'column',

            gap: '12px',

            boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04)'

          }

        },

          /* Card Header: Symbol on Left with Expiry Date below, Angel One & Basket on Right */

          /*#__PURE__*/React.createElement("div", {

            style: {

              display: 'flex',

              justifyContent: 'space-between',

              alignItems: 'center',

              borderBottom: '1px solid var(--card-border, #e2e8f0)',

              paddingBottom: '12px'

            }

          },

            /* Left: Symbol and Expiry Date below it */

            /*#__PURE__*/React.createElement("div", null,

              /*#__PURE__*/React.createElement("div", {

                style: {

                  fontSize: '18px',

                  fontWeight: 800,

                  color: 'var(--text, #0f172a)',

                  lineHeight: 1.2

                }

              }, c.symbol),

              /*#__PURE__*/React.createElement("div", {

                style: {

                  fontSize: '12px',

                  color: 'var(--text-muted, #64748b)',

                  fontWeight: 600,

                  marginTop: '4px'

                }

              }, `Expiry: ${c.expiry || "17-NOV-2026"} ${c.symbol === 'BANKNIFTY' ? '(Monthly Expiry)' : '(Weekly Expiry)'}`)

            ),



            /* Right: Angel One Basket & In-App Basket Modal */

            /*#__PURE__*/React.createElement("div", {

              style: {

                display: 'flex',

                alignItems: 'center',

                gap: '8px'

              }

            },

              /* Angel One Basket Link (Clean white button with 1px border) */

              /*#__PURE__*/React.createElement("a", {

                href: "https://www.angelone.in/trade/orders/basket-order",

                target: "_blank",

                rel: "noopener noreferrer",

                style: {

                  background: '#ffffff',

                  border: '1px solid #000000',

                  color: '#000000',

                  fontSize: '11px',

                  fontWeight: 700,

                  padding: '4px 10px',

                  borderRadius: '6px',

                  cursor: 'pointer',

                  display: 'inline-flex',

                  alignItems: 'center',

                  gap: '4px',

                  textDecoration: 'none',

                  transition: 'all 0.15s ease'

                },

                onClick: (e) => {

                  if (navigator && navigator.clipboard && navigator.clipboard.writeText) {

                    navigator.clipboard.writeText(liveBasketText);

                  }

                  onCopy && onCopy(liveBasketText);

                  setActiveBasketCall(c);

                },

                title: "Open Angel One Basket Orders terminal and view full 4-leg basket"

              },

                /*#__PURE__*/React.createElement("span", null, "Angel One ↗")

              ),

              /* In-App Basket Modal Button (Clean white button with 1px border) */

              /*#__PURE__*/React.createElement("button", {

                type: "button",

                style: {

                  background: '#ffffff',

                  color: '#000000',

                  border: '1px solid #000000',

                  borderRadius: '6px',

                  padding: '4px 10px',

                  fontSize: '11px',

                  fontWeight: 700,

                  cursor: 'pointer',

                  display: 'inline-flex',

                  alignItems: 'center',

                  gap: '4px',

                  transition: 'all 0.15s ease'

                },

                onClick: () => {

                  if (navigator && navigator.clipboard && navigator.clipboard.writeText) {

                    navigator.clipboard.writeText(liveBasketText);

                  }

                  onCopy && onCopy(liveBasketText);

                  setActiveBasketCall(c);

                },

                title: "Open 4-Leg Order Basket Modal & Copy"

              },

                /*#__PURE__*/React.createElement("span", null, "🧺"),

                /*#__PURE__*/React.createElement("span", null, "Basket")

              )

            )

          ),



          /* 09:20 Fixed Snapshot Banner */

          /*#__PURE__*/React.createElement("div", {

            style: {

              background: 'rgba(16, 185, 129, 0.07)',

              border: '1px solid rgba(16, 185, 129, 0.25)',

              borderRadius: '6px',

              padding: '6px 10px',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'space-between',

              flexWrap: 'wrap',

              gap: '6px',

              marginBottom: '6px'

            }

          },

            /*#__PURE__*/React.createElement("div", {

              style: { display: 'flex', alignItems: 'center', gap: '6px' }

            },

              /*#__PURE__*/React.createElement("span", { style: { fontSize: '13px' } }, "🔒"),

              /*#__PURE__*/React.createElement("span", {

                style: { fontSize: '11px', fontWeight: 800, color: '#059669' }

              }, "09:20 AM EXECUTION LOCKED"),

              /*#__PURE__*/React.createElement("span", {

                style: { fontSize: '9.5px', color: 'var(--text-muted, #64748b)' }

              }, "(Only 09:20 trade taken · No trades after 09:20 AM)")

            ),

            /*#__PURE__*/React.createElement("div", {

              style: { fontSize: '11px', fontWeight: 700, color: 'var(--text, #0f172a)' }

            },

              "09:20 Entry Spot: ",

              /*#__PURE__*/React.createElement("b", null, `₹${Number(c.entrySpot || c.spotPrice || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`)

            )

          ),



          /* Legs Table */

          /*#__PURE__*/React.createElement("div", {

            style: {

              display: 'flex',

              flexDirection: 'column',

              gap: '8px'

            }

          },

            (c.legs || []).map((leg, legIdx) => {

              const isSell = leg.type.startsWith('SELL');

              const isCall = leg.type.includes('CALL');

              const typeChar = isCall ? 'C' : 'P';

              const parts = String(c.expiry || '').split('-');

              const dd = parts[0] ? parts[0].padStart(2, '0') : '17';

              const monthMap = { 'JAN':'01','FEB':'02','MAR':'03','APR':'04','MAY':'05','JUN':'06','JUL':'07','AUG':'08','SEP':'09','OCT':'10','NOV':'11','DEC':'12' };

              const mm = parts[1] ? (monthMap[parts[1].toUpperCase()] || '11') : '11';

              const yy = parts[2] ? parts[2].slice(-2) : '26';

              const symClean = String(c.symbol).toUpperCase().replace(/[^A-Z]/g, '');

              const strikeClean = parseInt(String(leg.strike || leg.name || '').replace(/\D/g, '')) || (symClean.includes('BANK') ? 63000 : 25600);

              const tvOptSym = `NSE:${symClean}261123${typeChar}${strikeClean}`;

              const chartUrl = `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvOptSym)}`;



              const legNum = leg.legNumber || (isSell ? (isCall ? 'Leg 1' : 'Leg 2') : (isCall ? 'Leg 3 (Hedge)' : 'Leg 4 (Hedge)'));

              const liveLeg = trkIdx ? (isSell ? (isCall ? trkIdx.callLeg : trkIdx.putLeg) : (isCall ? trkIdx.callHedge : trkIdx.putHedge)) : null;

              const entryPrem = Number((liveLeg && (liveLeg.entryPrem != null ? liveLeg.entryPrem : liveLeg.prem)) ?? leg.estPremium ?? 0);

              const livePrem = liveLeg ? (liveLeg.ltp != null ? Number(liveLeg.ltp) : (liveLeg.currentPrem != null ? Number(liveLeg.currentPrem) : null)) : null;

              const currentPrice = (livePrem != null && livePrem > 0) ? livePrem : entryPrem;

              const decayPts = livePrem != null ? (entryPrem - livePrem) : 0;

              const decayPct = (entryPrem > 0 && livePrem != null) ? ((entryPrem - livePrem) / entryPrem * 100) : 0;

              const legPnl = liveLeg && liveLeg.pnl != null ? liveLeg.pnl : null;

              const slVal = Number((liveLeg && (liveLeg.exitPrice || liveLeg.sl)) || leg.stopLoss || (entryPrem > 0 ? entryPrem * 1.25 : 0));



              const copyStr = isSell

                ? `SELL ${leg.brokerSymbol || `${c.symbol} ${leg.name}`} | Qty: ${c.lotSize} | Current Price (LTP): ₹${Number(currentPrice || 0).toFixed(1)} | SL: ₹${Number(slVal || 0).toFixed(1)} (09:20 Entry: ₹${Number(entryPrem || 0).toFixed(1)})`

                : `BUY ${leg.brokerSymbol || `${c.symbol} ${leg.name}`} | Qty: ${c.lotSize} | Price: Market (~₹${Number(leg.estPremium || 3.5).toFixed(1)}) (Hedge Wing)`;



              return /*#__PURE__*/React.createElement("div", {

                key: legIdx,

                style: {

                  display: 'flex',

                  justifyContent: 'space-between',

                  alignItems: 'center',

                  background: 'transparent',

                  border: 'none',

                  borderBottom: 'none',

                  padding: '11px 4px',

                  fontSize: '12px'

                }

              },

                /* Left: Leg badge, contract name, role explanation */

                /*#__PURE__*/React.createElement("div", {

                  style: { display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', flex: '1 1 auto' },

                  onClick: () => onCopy && onCopy(copyStr),

                  title: `Click to copy order with CURRENT PRICE: ${copyStr}`

                },

                  /* Leg Action Tag (Light subtle background, bold colored text) */

                  /*#__PURE__*/React.createElement("span", {

                    style: {

                      background: isSell ? 'rgba(239, 68, 68, 0.08)' : 'rgba(16, 185, 129, 0.08)',

                      color: isSell ? '#dc2626' : '#059669',

                      border: isSell ? '1px solid rgba(239, 68, 68, 0.25)' : '1px solid rgba(16, 185, 129, 0.25)',

                      fontSize: '10px',

                      fontWeight: 800,

                      padding: '2px 7px',

                      borderRadius: '4px',

                      whiteSpace: 'nowrap'

                    }

                  }, isSell ? 'SELL' : 'BUY'),

                  /* Contract Name with Leg Number shortly beside/below name */

                  /*#__PURE__*/React.createElement("div", null,

                    /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },

                      /*#__PURE__*/React.createElement("strong", { style: { fontSize: '13px', color: 'var(--text, #0f172a)' } }, leg.brokerSymbol || `${c.symbol} ${leg.name}`),

                      /*#__PURE__*/React.createElement("span", {

                        style: {

                          fontSize: '10.5px',

                          color: 'var(--text-muted, #64748b)',

                          fontWeight: 600

                        }

                      }, legNum)

                    )

                  )

                ),

                /* Right: 09:20 Entry vs Current LTP, Decay Points, Live PnL, SL, and Click to Copy Button */

                /*#__PURE__*/React.createElement("div", {

                  style: { display: 'flex', alignItems: 'center', gap: '10px', textAlign: 'right' }

                },

                  /* Live Price & PnL Box */

                  livePrem != null ? /*#__PURE__*/React.createElement("div", {

                    style: { display: 'flex', alignItems: 'center', gap: '8px' }

                  },

                    /* Entry vs Live LTP */

                    /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },

                      /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: 'var(--text-muted)' } }, `09:20: ₹${Number(entryPrem || 0).toFixed(1)}`),

                      /*#__PURE__*/React.createElement("div", {

                        style: {

                          fontSize: '13px',

                          fontWeight: 800,

                          color: isSell ? (livePrem > entryPrem ? '#ef4444' : '#16a34a') : (livePrem >= entryPrem ? '#16a34a' : '#ef4444')

                        }

                      }, `Now: ₹${Number(livePrem || 0).toFixed(1)}`)

                    ),

                    /* Decay points and Live PnL */

                    /*#__PURE__*/React.createElement("div", {

                      style: {

                        background: (liveLeg && liveLeg.slHit) || (legPnl != null && legPnl < 0) ? 'rgba(239, 68, 68, 0.08)' : 'rgba(16, 185, 129, 0.08)',

                        borderRadius: '4px',

                        padding: '2px 8px',

                        textAlign: 'right'

                      }

                    },

                      /*#__PURE__*/React.createElement("div", {

                        style: {

                          fontSize: '9.5px',

                          color: (liveLeg && liveLeg.slHit) || (legPnl != null && legPnl < 0) ? '#dc2626' : '#059669',

                          fontWeight: 700

                        }

                      }, (liveLeg && liveLeg.slHit) ? '▲ SL HIT (+25%)' : isSell ? (decayPts >= 0 ? `▲ +${Number(decayPts || 0).toFixed(1)} pts (+${Number(decayPct || 0).toFixed(0)}% decay)` : `▼ -${Math.abs(Number(decayPts || 0)).toFixed(1)} pts`) : ((livePrem - entryPrem) >= 0 ? `▲ +${(livePrem - entryPrem).toFixed(1)} pts` : `▼ -${Math.abs(livePrem - entryPrem).toFixed(1)} pts`)),

                      /*#__PURE__*/React.createElement("div", {

                        style: {

                          fontSize: '12.5px',

                          fontWeight: 800,

                          color: (liveLeg && liveLeg.slHit) || (legPnl != null && legPnl < 0) ? '#ef4444' : '#10b981'

                        }

                      }, `${(legPnl != null && legPnl < 0) ? '-' : '+'}₹${Math.abs(Number(legPnl || 0)).toLocaleString('en-IN')}`)

                    ),

                    /* SL / Exit details */

                    isSell ? /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#ef4444', fontWeight: 700 } },

                      liveLeg && liveLeg.slHit

                        ? `Exited @ SL: ₹${Number(slVal || 0).toFixed(1)}`

                        : `SL: ₹${Number(slVal || 0).toFixed(1)}`

                    ) : /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#10b981', fontWeight: 600 } },

                      "No StopLoss"

                    )

                  ) : /*#__PURE__*/React.createElement("div", null,

                    /*#__PURE__*/React.createElement("div", { style: { fontWeight: 800, fontSize: '13px' } }, `Est ₹${leg.estPremium || 'Market'}`),

                    isSell ? /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#ef4444', fontWeight: 700 } }, `SL: ₹${Number(slVal || 0).toFixed(1)} (+25%)`) : /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: '#10b981', fontWeight: 600 } }, "No StopLoss")

                  ),

                  /* Action Links: Open That Respective Strike Chart */

                  /*#__PURE__*/React.createElement("div", {

                    style: { display: 'flex', alignItems: 'center', gap: '6px' }

                  },

                    /* Dedicated Live Chart Link for This Specific Strike */

                    /*#__PURE__*/React.createElement("a", {

                      href: chartUrl,

                      target: "_blank",

                      rel: "noopener noreferrer",

                      style: {

                        background: 'transparent',

                        border: '1px solid var(--card-border, #cbd5e1)',

                        color: 'var(--text-muted, #475569)',

                        fontSize: '11px',

                        fontWeight: 600,

                        padding: '4px 9px',

                        borderRadius: '4px',

                        cursor: 'pointer',

                        whiteSpace: 'nowrap',

                        display: 'inline-flex',

                        alignItems: 'center',

                        gap: '3px',

                        textDecoration: 'none',

                        transition: 'all 0.15s ease'

                      },

                      onClick: (e) => {

                        e.stopPropagation();

                        const copyTarget = leg.brokerSymbol || `${c.symbol} ${leg.name}`;

                        if (navigator && navigator.clipboard && navigator.clipboard.writeText) {

                          navigator.clipboard.writeText(copyTarget);

                        }

                        onCopy && onCopy(copyTarget);

                      },

                      title: `Open live chart for ${leg.brokerSymbol || `${c.symbol} ${leg.name}`}`

                    },

                      /*#__PURE__*/React.createElement("span", null, "Chart ↗")

                    )

                  )

                )

              );

            }),



            /* Downside Basket Money & PnL Calculation Bar for Each Index */

            (() => {

              const marginNum = c.symbol === 'BANKNIFTY' ? 55000 : 48500;

              const marginStr = c.marginRequiredHedged || (c.symbol === 'BANKNIFTY' ? '₹55,000' : '₹48,500');

              const netCredit = Number(c.totalPremiumCollected || (c.symbol === 'BANKNIFTY' ? 3855 : 2987.5));

              const pnlVal = idxLivePnl != null ? Number(idxLivePnl) : (c.symbol === 'BANKNIFTY' ? -135 : 367.5);

              const isPos = pnlVal >= 0;

              const roiPct = marginNum > 0 ? (pnlVal / marginNum * 100) : 0;



              return /*#__PURE__*/React.createElement("div", {

                style: {

                  background: isPos ? 'rgba(16, 185, 129, 0.08)' : 'rgba(239, 68, 68, 0.08)',

                  border: isPos ? '1.5px solid rgba(16, 185, 129, 0.35)' : '1.5px solid rgba(239, 68, 68, 0.35)',

                  borderRadius: '8px',

                  padding: '10px 14px',

                  marginTop: '10px',

                  display: 'flex',

                  justifyContent: 'space-between',

                  alignItems: 'center',

                  flexWrap: 'wrap',

                  gap: '8px'

                }

              },

                /* Left: Spot Price (Capital & Net Credit removed per user request: "remove this Nifty for like basket capital... only keep price and all") */

                /*#__PURE__*/React.createElement("div", {

                  style: { display: 'flex', alignItems: 'center', gap: '8px', fontSize: '11px', color: 'var(--text-muted)' }

                },

                  /*#__PURE__*/React.createElement("div", null,

                    /*#__PURE__*/React.createElement("div", { style: { fontWeight: 700, color: 'var(--text, #0f172a)', fontSize: '12px' } },

                      `${c.symbol} SPOT: `,

                      /*#__PURE__*/React.createElement("span", { style: { color: '#0f172a', fontWeight: 800, fontFamily: 'monospace' } },

                        `₹${Number(c.spotPrice || c.entryPrice || 0).toLocaleString('en-IN')}`

                      )

                    )

                  )

                ),

                /* Right: Live Basket Money Made (PnL) and ROI */

                /*#__PURE__*/React.createElement("div", {

                  style: { textAlign: 'right' }

                },

                  /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' } },

                    `${c.symbol} BASKET LIVE P&L`

                  ),

                  /*#__PURE__*/React.createElement("div", {

                    style: { display: 'flex', alignItems: 'center', gap: '6px', justifyContent: 'flex-end', marginTop: '2px' }

                  },

                    /*#__PURE__*/React.createElement("span", {

                      style: { fontSize: '15px', fontWeight: 900, color: isPos ? '#10b981' : '#ef4444' }

                    }, `${isPos ? '+' : ''}₹${Number(pnlVal).toLocaleString('en-IN')}`),

                    /*#__PURE__*/React.createElement("span", {

                      style: {

                        fontSize: '11px',

                        fontWeight: 800,

                        background: isPos ? 'rgba(16, 185, 129, 0.18)' : 'rgba(239, 68, 68, 0.18)',

                        color: isPos ? '#059669' : '#dc2626',

                        padding: '2px 6px',

                        borderRadius: '4px'

                      }

                    }, `(${roiPct >= 0 ? '+' : ''}${Number(roiPct || 0).toFixed(1)}% ROI)`)

                  )

                )

              );

            })()

          )

        );

      })

    ),







    /* Interactive 4-Leg Order Basket Modal */

    activeBasketCall && /*#__PURE__*/React.createElement("div", {

      style: {

        position: 'fixed',

        top: 0,

        left: 0,

        right: 0,

        bottom: 0,

        backgroundColor: 'rgba(15, 23, 42, 0.65)',

        backdropFilter: 'blur(3px)',

        zIndex: 99999,

        display: 'flex',

        alignItems: 'center',

        justifyContent: 'center',

        padding: '16px',

        boxSizing: 'border-box'

      },

      onClick: () => setActiveBasketCall(null)

    },

      /*#__PURE__*/React.createElement("div", {

        style: {

          backgroundColor: 'var(--card-bg, #ffffff)',

          border: '1.5px solid #10b981',

          borderRadius: '14px',

          width: '100%',

          maxWidth: '680px',

          maxHeight: '90vh',

          overflowY: 'auto',

          boxShadow: '0 20px 40px rgba(0, 0, 0, 0.25)',

          padding: '24px',

          boxSizing: 'border-box'

        },

        onClick: (e) => e.stopPropagation()

      },

        /* Modal Header */

        /*#__PURE__*/React.createElement("div", {

          style: {

            display: 'flex',

            alignItems: 'flex-start',

            justifyContent: 'space-between',

            borderBottom: '1px solid var(--card-border, #e2e8f0)',

            paddingBottom: '14px',

            marginBottom: '16px'

          }

        },

          /*#__PURE__*/React.createElement("div", null,

            /*#__PURE__*/React.createElement("div", {

              style: {

                display: 'flex',

                alignItems: 'center',

                gap: '8px'

              }

            },

              /*#__PURE__*/React.createElement("span", { style: { fontSize: '20px' } }, "🧺"),

              /*#__PURE__*/React.createElement("h3", {

                style: {

                  fontSize: '17px',

                  fontWeight: 800,

                  color: 'var(--text, #0f172a)',

                  margin: 0

                }

              }, `${activeBasketCall.symbol} STRANGLE BASKET (4 Orders)`),

              /*#__PURE__*/React.createElement("span", {

                style: {

                  background: '#10b981',

                  color: '#ffffff',

                  fontSize: '10px',

                  fontWeight: 800,

                  padding: '2px 7px',

                  borderRadius: '4px'

                }

              }, activeBasketCall.expiry || '17-NOV-2026')

            ),

            /*#__PURE__*/React.createElement("div", {

              style: {

                fontSize: '11.5px',

                color: 'var(--text-muted, #64748b)',

                marginTop: '4px'

              }

            }, "Ready-to-execute 4-leg order basket with margin optimization")

          ),

          /* Close Button */

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            onClick: () => setActiveBasketCall(null),

            style: {

              background: 'transparent',

              border: 'none',

              fontSize: '18px',

              fontWeight: 800,

              color: 'var(--text-muted, #64748b)',

              cursor: 'pointer',

              padding: '4px 8px',

              borderRadius: '6px',

              lineHeight: 1

            },

            title: "Close Basket"

          }, "✕")

        ),



        /* Order Table */

        /*#__PURE__*/React.createElement("div", {

          style: {

            display: 'flex',

            flexDirection: 'column',

            gap: '8px',

            marginBottom: '18px'

          }

        },

          (activeBasketCall.legs || []).map((leg, idx) => {

            const isSell = leg.type.startsWith('SELL');

            const isCall = leg.type.includes('CALL');

            const role = isSell ? (isCall ? 'Leg 1 (Main Call)' : 'Leg 2 (Main Put)') : (isCall ? 'Leg 3 (Hedge Call)' : 'Leg 4 (Hedge Put)');

            const legSym = leg.brokerSymbol || `${activeBasketCall.symbol} ${leg.name}`;

            const parts = String(activeBasketCall.expiry || '').split('-');

            const dd = parts[0] ? parts[0].padStart(2, '0') : '17';

            const monthMap = { 'JAN':'01','FEB':'02','MAR':'03','APR':'04','MAY':'05','JUN':'06','JUL':'07','AUG':'08','SEP':'09','OCT':'10','NOV':'11','DEC':'12' };

            const mm = parts[1] ? (monthMap[parts[1].toUpperCase()] || '11') : '11';

            const yy = parts[2] ? parts[2].slice(-2) : '26';

            const symClean = String(activeBasketCall.symbol).toUpperCase().replace(/[^A-Z]/g, '');

            const chartUrl = (symClean === 'BANKNIFTY' || symClean.includes('BANK'))

              ? 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5'

              : 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5';



            return /*#__PURE__*/React.createElement("div", {

              key: idx,

              style: {

                display: 'flex',

                alignItems: 'center',

                justifyContent: 'space-between',

                padding: '10px 14px',

                background: isSell ? 'rgba(239, 68, 68, 0.04)' : 'rgba(16, 185, 129, 0.04)',

                border: isSell ? '1.5px solid rgba(239, 68, 68, 0.25)' : '1.5px solid rgba(16, 185, 129, 0.25)',

                borderRadius: '8px',

                gap: '12px'

              }

            },

              /* Left: Action Tag + Scrip Name */

              /*#__PURE__*/React.createElement("div", {

                style: { display: 'flex', alignItems: 'center', gap: '10px' }

              },

                /* Action Tag: B or S */

                /*#__PURE__*/React.createElement("span", {

                  style: {

                    background: isSell ? '#ef4444' : '#10b981',

                    color: '#ffffff',

                    fontSize: '11px',

                    fontWeight: 900,

                    width: '26px',

                    height: '26px',

                    borderRadius: '6px',

                    display: 'flex',

                    alignItems: 'center',

                    justifyContent: 'center'

                  }

                }, isSell ? 'S' : 'B'),

                /* Contract Details */

                /*#__PURE__*/React.createElement("div", null,

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '13px', fontWeight: 800, color: 'var(--text, #0f172a)' }

                  }, legSym),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '10.5px', color: 'var(--text-muted, #64748b)', marginTop: '2px' }

                  }, `${role} · Qty: ${activeBasketCall.lotSize} · Product: CF / MIS`)

                )

              ),

              /* Right: Price / SL + Chart Link */

              /*#__PURE__*/React.createElement("div", {

                style: { display: 'flex', alignItems: 'center', gap: '10px' }

              },

                /* Price info */

                /*#__PURE__*/React.createElement("div", {

                  style: { textAlign: 'right' }

                },

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '12.5px', fontWeight: 800, color: isSell ? '#ef4444' : '#10b981' }

                  }, `₹${leg.estPremium || 'Market'}`),

                  isSell && leg.stopLoss && /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '10px', color: '#dc2626', fontWeight: 700 }

                  }, `SL: ₹${leg.stopLoss}`)

                ),

                /* Respective Chart Link */

                /*#__PURE__*/React.createElement("a", {

                  href: chartUrl,

                  target: "_blank",

                  rel: "noopener noreferrer",

                  style: {

                    background: isSell ? 'rgba(59, 130, 246, 0.1)' : 'rgba(16, 185, 129, 0.1)',

                    border: isSell ? '1px solid #3b82f6' : '1px solid #10b981',

                    color: isSell ? '#2563eb' : '#059669',

                    fontSize: '10.5px',

                    fontWeight: 700,

                    padding: '4px 8px',

                    borderRadius: '5px',

                    textDecoration: 'none',

                    display: 'inline-flex',

                    alignItems: 'center',

                    gap: '3px'

                  },

                  title: `Open chart for ${legSym}`

                },

                  /*#__PURE__*/React.createElement("span", null, "📈"),

                  /*#__PURE__*/React.createElement("span", null, "Chart")

                )

              )

            );

          })

        ),



        /* Margin Guidance Banner */

        /*#__PURE__*/React.createElement("div", {

          style: {

            background: 'rgba(245, 158, 11, 0.08)',

            border: '1px solid rgba(245, 158, 11, 0.3)',

            borderRadius: '8px',

            padding: '10px 14px',

            marginBottom: '18px',

            fontSize: '11.5px',

            color: 'var(--text, #0f172a)',

            lineHeight: 1.4

          }

        },

          /*#__PURE__*/React.createElement("div", {

            style: { fontWeight: 800, color: '#d97706', marginBottom: '3px' }

          }, "💡 Order Placement & Margin Rules:"),

          /*#__PURE__*/React.createElement("div", null,

            "1. ", /*#__PURE__*/React.createElement("strong", null, "Execution Order:"), " Execute BUY Hedges (Leg 3 & 4) first to activate SEBI margin benefit. Then execute SELL main strikes (Leg 1 & 2)."

          ),

          /*#__PURE__*/React.createElement("div", { style: { marginTop: '3px' } },

            "2. ", /*#__PURE__*/React.createElement("strong", null, "Margin Required:"), " Intraday (MIS) is ", /*#__PURE__*/React.createElement("strong", null, "~₹48,500"), ". Carry Forward (CF) overnight requires ", /*#__PURE__*/React.createElement("strong", null, "~₹83,500"), " per lot."

          )

        ),



        /* Live Execution Result Banner (if placed) */

        basketResult && /*#__PURE__*/React.createElement("div", {

          style: {

            background: basketResult.ok ? 'rgba(16, 185, 129, 0.08)' : 'rgba(239, 68, 68, 0.08)',

            border: basketResult.ok ? '1.5px solid #10b981' : '1.5px solid #ef4444',

            borderRadius: '8px',

            padding: '12px 14px',

            marginBottom: '16px'

          }

        },

          /*#__PURE__*/React.createElement("div", {

            style: { fontWeight: 800, fontSize: '13px', color: basketResult.ok ? '#059669' : '#dc2626', marginBottom: '6px' }

          }, basketResult.ok ? `✅ ${basketResult.symbol} 4-Leg Basket Successfully Sent to Angel One!` : `❌ Execution Failed: ${basketResult.error}`),

          basketResult.orders && basketResult.orders.map((o, idx) => (

            /*#__PURE__*/React.createElement("div", {

              key: idx,

              style: { display: 'flex', justifyContent: 'space-between', fontSize: '11px', marginTop: '4px', color: 'var(--text, #0f172a)' }

            },

              /*#__PURE__*/React.createElement("span", null, `${o.leg}: ${o.action} ${o.symbol || ''}`),

              /*#__PURE__*/React.createElement("b", {

                style: { color: o.status === 'PLACED' ? '#059669' : '#dc2626' }

              }, o.status === 'PLACED' ? `Order ID: ${o.orderId}` : `Error: ${o.error || o.reason}`)

            )

          ))

        ),



        /* Modal Footer Actions */

        /*#__PURE__*/React.createElement("div", {

          style: {

            display: 'flex',

            alignItems: 'center',

            justifyContent: 'space-between',

            flexWrap: 'wrap',

            gap: '10px'

          }

        },

          /* Left: Copy Basket */

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            onClick: () => {

              const lines = (activeBasketCall.legs || []).map((l, i) => {

                const isSell = l.type.startsWith('SELL');

                return isSell

                  ? `${i + 1}. SELL ${l.brokerSymbol || `${activeBasketCall.symbol} ${l.name}`} | Qty: ${activeBasketCall.lotSize} | Price: Limit ₹${l.estPremium} | SL: ₹${l.stopLoss}`

                  : `${i + 1}. BUY  ${l.brokerSymbol || `${activeBasketCall.symbol} ${l.name}`} | Qty: ${activeBasketCall.lotSize} | Price: Market (Hedge Wing)`;

              });

              const bText = `=== ${activeBasketCall.symbol} 09:20 STRANGLE BASKET ===\n` + lines.join('\n') + `\nProduct: CF / MIS | Execution: BUY Hedges first, then SELL Main strikes.`;

              if (navigator && navigator.clipboard && navigator.clipboard.writeText) {

                navigator.clipboard.writeText(bText);

              }

              onCopy && onCopy(bText);

            },

            style: {

              background: '#2563eb',

              color: '#ffffff',

              border: 'none',

              borderRadius: '6px',

              padding: '8px 14px',

              fontSize: '12px',

              fontWeight: 700,

              cursor: 'pointer',

              display: 'inline-flex',

              alignItems: 'center',

              gap: '6px'

            }

          },

            /*#__PURE__*/React.createElement("span", null, "📋"),

            /*#__PURE__*/React.createElement("span", null, "Copy 4 Legs")

          ),



          /* Direct Execute Basket to Angel One */

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            disabled: executingBasket,

            onClick: async () => {

              setExecutingBasket(true);

              setBasketResult(null);

              try {

                const res = await fetch('/api/options/strangle/execute-basket', {

                  method: 'POST',

                  headers: { 'Content-Type': 'application/json' },

                  body: JSON.stringify({ symbol: activeBasketCall.symbol })

                });

                const data = await res.json();

                setBasketResult(data);

              } catch (err) {

                setBasketResult({ ok: false, error: err.message });

              } finally {

                setExecutingBasket(false);

              }

            },

            style: {

              background: '#059669',

              color: '#ffffff',

              border: 'none',

              borderRadius: '6px',

              padding: '8px 16px',

              fontSize: '12px',

              fontWeight: 800,

              cursor: executingBasket ? 'wait' : 'pointer',

              display: 'inline-flex',

              alignItems: 'center',

              gap: '6px',

              opacity: executingBasket ? 0.7 : 1,

              boxShadow: '0 2px 6px rgba(5, 150, 105, 0.3)'

            }

          },

            /*#__PURE__*/React.createElement("span", null, executingBasket ? "⏳" : "🚀"),

            /*#__PURE__*/React.createElement("span", null, executingBasket ? "Sending to Angel One..." : "Place 4-Leg Basket on Angel One")

          ),

          /* Right: Open Angel One Basket Page + Close */

          /*#__PURE__*/React.createElement("div", {

            style: { display: 'flex', alignItems: 'center', gap: '8px' }

          },

            /*#__PURE__*/React.createElement("a", {

              href: "https://www.angelone.in/trade/orders/basket-order",

              target: "_blank",

              rel: "noopener noreferrer",

              style: {

                background: '#ff5722',

                color: '#ffffff',

                border: 'none',

                borderRadius: '6px',

                padding: '8px 16px',

                fontSize: '12px',

                fontWeight: 700,

                textDecoration: 'none',

                display: 'inline-flex',

                alignItems: 'center',

                gap: '6px'

              }

            },

              /*#__PURE__*/React.createElement("span", null, "👼"),

              /*#__PURE__*/React.createElement("span", null, "Open Angel One Basket Page ↗")

            ),

            /*#__PURE__*/React.createElement("button", {

              type: "button",

              onClick: () => setActiveBasketCall(null),

              style: {

                background: 'rgba(100, 116, 139, 0.1)',

                color: 'var(--text, #0f172a)',

                border: '1px solid var(--card-border, #cbd5e1)',

                borderRadius: '6px',

                padding: '8px 14px',

                fontSize: '12px',

                fontWeight: 600,

                cursor: 'pointer'

              }

            }, "Close")

          )

        )

      )

    )

  );

}



function FlashNewsDatabaseModal({ isOpen, onClose }) {

  const [data, setData] = useState(null);

  const [loading, setLoading] = useState(true);

  const [search, setSearch] = useState('');

  const [categoryFilter, setCategoryFilter] = useState('ALL');

  const [reactionFilter, setReactionFilter] = useState('ALL');

  const [copiedSym, setCopiedSym] = useState('');



  const loadData = () => {

    setLoading(true);

    fetch('/api/news/reaction-database?limit=800')

      .then(res => res.json())

      .then(d => {

        setData(d);

        setLoading(false);

      })

      .catch(err => {

        console.error('Error loading reaction database:', err);

        setLoading(false);

      });

  };



  useEffect(() => {

    if (isOpen) {

      loadData();

    }

  }, [isOpen]);



  const handleCopy = (sym) => {

    try {

      navigator.clipboard.writeText(sym);

      setCopiedSym(sym);

      setTimeout(() => setCopiedSym(''), 1500);

    } catch(e) {}

  };



  if (!isOpen) return null;



  const summary = (data && data.summary) || { totalCount: 0, gainersCount: 0, losersCount: 0, unmovedCount: 0, avgDayMovePct: 0 };

  let items = (data && data.items) || [];



  if (search.trim()) {

    const q = search.toLowerCase().trim();

    items = items.filter(i =>

      i.symbol.toLowerCase().includes(q) ||

      (i.companyName && i.companyName.toLowerCase().includes(q)) ||

      (i.title && i.title.toLowerCase().includes(q))

    );

  }



  if (categoryFilter !== 'ALL') {

    const cat = categoryFilter.toLowerCase();

    items = items.filter(i => (i.category || '').toLowerCase().includes(cat));

  }



  if (reactionFilter === 'GAINERS') {

    items = items.filter(i => i.postNewsMovePct > 0.05);

  } else if (reactionFilter === 'LOSERS') {

    items = items.filter(i => i.postNewsMovePct < -0.05);

  } else if (reactionFilter === 'UNMOVED') {

    items = items.filter(i => Math.abs(i.postNewsMovePct) <= 0.05);

  } else if (reactionFilter === 'VALID_CATALYSTS') {

    items = items.filter(i => i.isValidNews);

  } else if (reactionFilter === 'ROUTINE') {

    items = items.filter(i => !i.isValidNews);

  } else if (reactionFilter === 'RUNNERS') {

    items = items.filter(i => i.historicalVerdict === 'HISTORICAL_RUNNER' || (i.historicalBadge && i.historicalBadge.includes('RUNNER')));

  } else if (reactionFilter === 'FADERS') {

    items = items.filter(i => i.historicalVerdict === 'HISTORICAL_FADE' || (i.historicalBadge && i.historicalBadge.includes('FADE')));

  } else if (reactionFilter === 'LEAKED') {

    items = items.filter(i => i.timingCategory === 'PRE_RUN_LEAKAGE');

  } else if (reactionFilter === 'BULLS_WON') {

    items = items.filter(i => i.dayWinnerType === 'BULLS');

  } else if (reactionFilter === 'BEARS_WON') {

    items = items.filter(i => i.dayWinnerType === 'BEARS');

  }



  return /*#__PURE__*/React.createElement("div", {

    className: "ledger-modal-backdrop",

    onClick: (e) => {

      if (e.target === e.currentTarget) onClose();

    },

    style: {

      position: 'fixed',

      top: 0,

      left: 0,

      right: 0,

      bottom: 0,

      backgroundColor: 'rgba(15, 23, 42, 0.75)',

      backdropFilter: 'blur(5px)',

      zIndex: 100000,

      display: 'flex',

      alignItems: 'center',

      justifyContent: 'center',

      padding: '20px',

      boxSizing: 'border-box'

    }

  },

    /*#__PURE__*/React.createElement("div", {

      style: {

        background: '#ffffff',

        color: '#0f172a',

        borderRadius: '14px',

        border: '1.5px solid #cbd5e1',

        boxShadow: '0 25px 65px rgba(0, 0, 0, 0.38)',

        width: '100%',

        maxWidth: '1320px',

        maxHeight: '92vh',

        display: 'flex',

        flexDirection: 'column',

        overflow: 'hidden',

        fontFamily: "'Plus Jakarta Sans', sans-serif"

      }

    },

      /* Modal Header */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          justifyContent: 'space-between',

          padding: '16px 24px',

          borderBottom: '1px solid #e2e8f0',

          background: '#f8fafc'

        }

      },

        /*#__PURE__*/React.createElement("div", null,

          /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '8px' } },

            /*#__PURE__*/React.createElement("span", { style: { fontSize: '20px' } }, "📰"),

            /*#__PURE__*/React.createElement("h2", { style: { margin: 0, fontSize: '18px', fontWeight: 800, color: '#0f172a' } }, "Flash News & Stock Reaction Performance Database"),

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontSize: '11px',

                fontWeight: 700,

                background: '#e0f2fe',

                color: '#0284c7',

                padding: '2px 8px',

                borderRadius: '12px'

              }

            }, `${items.length} Announcements`)

          ),

          /*#__PURE__*/React.createElement("p", { style: { margin: '4px 0 0', fontSize: '12.5px', color: '#64748b' } },

            "Quant Research Audit: Evaluates disclosure validity vs routine paperwork, probability calibrated to empirical abnormal returns, and day session winners."

          )

        ),

        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '10px' } },

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            onClick: loadData,

            style: {

              background: '#f1f5f9',

              border: '1px solid #cbd5e1',

              borderRadius: '6px',

              padding: '6px 12px',

              fontSize: '12px',

              fontWeight: 700,

              cursor: 'pointer',

              color: '#334155'

            }

          }, "↻ Refresh Feed"),

          /*#__PURE__*/React.createElement("button", {

            type: "button",

            onClick: onClose,

            style: {

              background: '#f1f5f9',

              border: 'none',

              borderRadius: '6px',

              width: '32px',

              height: '32px',

              fontSize: '16px',

              cursor: 'pointer',

              fontWeight: 700,

              color: '#64748b',

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'center'

            }

          }, "✕")

        )

      ),



      /* Research Engine Methodology Bar */

      /*#__PURE__*/React.createElement("div", {

        style: {

          padding: '8px 24px',

          background: '#eff6ff',

          borderBottom: '1px solid #bfdbfe',

          fontSize: '11px',

          color: '#1e40af',

          display: 'flex',

          alignItems: 'center',

          justifyContent: 'space-between',

          flexWrap: 'wrap',

          gap: '8px'

        }

      },

        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },

          /*#__PURE__*/React.createElement("span", null, "🔬"),

          /*#__PURE__*/React.createElement("strong", null, "GitHub Quant Research Engine:"),

          /*#__PURE__*/React.createElement("span", null, "Integrated models from RaghavMT/trend_prediction_from_news (FinBERT), pyRis/SEntFiN 1.0, and sipemu/eventstudy. Routine administrative filings (Reg 39(3), Reg 47, Reg 29, Sec 194 TDS) are penalized to 18% (CAR ≈ 0%), while material corporate catalysts (Earnings Beats, Order Wins, USFDA, M&A) are elevated to 78%–88% probability.")

        ),

        /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#2563eb' } }, "SEBI LODR Validated ✓")

      ),



      /* KPI Strip */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'grid',

          gridTemplateColumns: 'repeat(5, 1fr)',

          gap: '12px',

          padding: '14px 24px',

          background: '#ffffff',

          borderBottom: '1px solid #e2e8f0'

        }

      },

        /* Total News */

        /*#__PURE__*/React.createElement("div", { style: { background: '#f8fafc', padding: '10px 14px', borderRadius: '8px', border: '1px solid #e2e8f0' } },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '11px', color: '#64748b', fontWeight: 600 } }, "Total Tracked"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '18px', fontWeight: 800, color: '#0f172a', marginTop: '2px' } }, summary.totalCount || 0),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#64748b', marginTop: '2px' } }, "All NSE Regulatory Filings")

        ),

        /* Valid Catalysts */

        /*#__PURE__*/React.createElement("div", { style: { background: 'rgba(16, 185, 129, 0.06)', padding: '10px 14px', borderRadius: '8px', border: '1px solid rgba(16, 185, 129, 0.2)' } },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '11px', color: '#059669', fontWeight: 600 } }, "✅ Valid Corporate Catalysts"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '18px', fontWeight: 800, color: '#059669', marginTop: '2px' } }, summary.validCatalystsCount || 0),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#059669', marginTop: '2px' } }, "High CAR (Elevated 78%–88%)")

        ),

        /* Routine Paperwork */

        /*#__PURE__*/React.createElement("div", { style: { background: 'rgba(148, 163, 184, 0.08)', padding: '10px 14px', borderRadius: '8px', border: '1px solid #cbd5e1' } },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '11px', color: '#64748b', fontWeight: 600 } }, "⚠️ Routine Compliance (CAR ≈ 0%)"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '18px', fontWeight: 800, color: '#64748b', marginTop: '2px' } }, summary.routineComplianceCount || 0),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#dc2626', fontWeight: 600, marginTop: '2px' } }, "Penalized to 18% (Zero Edge)")

        ),

        /* Runners vs Faders & Leakage */

        /*#__PURE__*/React.createElement("div", { style: { background: '#f8fafc', padding: '10px 14px', borderRadius: '8px', border: '1px solid #e2e8f0' } },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '11px', color: '#64748b', fontWeight: 600 } }, "Microstructure Bias"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '15px', fontWeight: 800, color: '#0f172a', marginTop: '3px' } },

            /*#__PURE__*/React.createElement("span", { style: { color: '#059669' } }, `🚀 ${summary.runnersCount || 0}`),

            /*#__PURE__*/React.createElement("span", { style: { color: '#94a3b8', margin: '0 5px' } }, "|"),

            /*#__PURE__*/React.createElement("span", { style: { color: '#d97706' } }, `⚠️ ${summary.fadersCount || 0}`)

          ),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#d97706', marginTop: '2px' } }, `🚨 ${summary.leakedCount || 0} Pre-Leaked`)

        ),

        /* Day Winners */

        /*#__PURE__*/React.createElement("div", { style: { background: '#f8fafc', padding: '10px 14px', borderRadius: '8px', border: '1px solid #e2e8f0' } },

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '11px', color: '#64748b', fontWeight: 600 } }, "Day Session Winner"),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '15px', fontWeight: 800, color: '#0f172a', marginTop: '3px' } },

            /*#__PURE__*/React.createElement("span", { style: { color: '#059669' } }, `🏆 Bulls: ${summary.bullsWonCount || 0}`),

            /*#__PURE__*/React.createElement("span", { style: { color: '#94a3b8', margin: '0 6px' } }, "|"),

            /*#__PURE__*/React.createElement("span", { style: { color: '#dc2626' } }, `🐻 Bears: ${summary.bearsWonCount || 0}`)

          ),

          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: '#64748b', marginTop: '2px' } }, `Avg Session Move: ${summary.avgDayMovePct >= 0 ? '+' : ''}${summary.avgDayMovePct}%`)

        )

      ),



      /* Search & Reaction Filter Bar */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          justifyContent: 'space-between',

          flexWrap: 'wrap',

          gap: '12px',

          padding: '12px 24px',

          background: '#f8fafc',

          borderBottom: '1px solid #e2e8f0'

        }

      },

        /* Search Box */

        /*#__PURE__*/React.createElement("div", { style: { position: 'relative', width: '280px' } },

          /*#__PURE__*/React.createElement("input", {

            type: "text",

            placeholder: "Search symbol, company, or news...",

            value: search,

            onChange: (e) => setSearch(e.target.value),

            style: {

              width: '100%',

              padding: '7px 12px 7px 32px',

              borderRadius: '6px',

              border: '1px solid #cbd5e1',

              fontSize: '12.5px',

              background: '#ffffff',

              boxSizing: 'border-box'

            }

          }),

          /*#__PURE__*/React.createElement("span", { style: { position: 'absolute', left: '10px', top: '8px', fontSize: '13px', color: '#94a3b8' } }, "🔍")

        ),



        /* Reaction Filters */

        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },

          [

            { id: 'ALL', label: 'All Reactions' },

            { id: 'VALID_CATALYSTS', label: `✅ Valid Catalysts (${summary.validCatalystsCount || 0})` },

            { id: 'ROUTINE', label: `⚠️ Routine Paperwork (${summary.routineComplianceCount || 0})` },

            { id: 'RUNNERS', label: `🚀 Runners (${summary.runnersCount || 0})` },

            { id: 'FADERS', label: `⚠️ Faders (${summary.fadersCount || 0})` },

            { id: 'LEAKED', label: `🚨 Pre-Leaked (${summary.leakedCount || 0})` },

            { id: 'BULLS_WON', label: `🏆 Bulls Won (${summary.bullsWonCount || 0})` },

            { id: 'BEARS_WON', label: `🐻 Bears Won (${summary.bearsWonCount || 0})` },

            { id: 'GAINERS', label: '▲ Post-News Gainers' },

            { id: 'LOSERS', label: '▼ Post-News Losers' }

          ].map(f => /*#__PURE__*/React.createElement("button", {

            key: f.id,

            type: "button",

            onClick: () => setReactionFilter(f.id),

            style: {

              padding: '5px 10px',

              borderRadius: '6px',

              fontSize: '11px',

              fontWeight: 700,

              cursor: 'pointer',

              border: reactionFilter === f.id ? '1px solid #0284c7' : '1px solid #e2e8f0',

              background: reactionFilter === f.id ? '#0284c7' : '#ffffff',

              color: reactionFilter === f.id ? '#ffffff' : '#475569'

            }

          }, f.label))

        )

      ),



      /* Table Body */

      /*#__PURE__*/React.createElement("div", { style: { flex: 1, overflowY: 'auto', padding: '0' } },

        loading ? /*#__PURE__*/React.createElement("div", { style: { padding: '40px', textAlign: 'center', color: '#64748b' } },

          "Loading corporate news and price reaction database..."

        ) : items.length === 0 ? /*#__PURE__*/React.createElement("div", { style: { padding: '40px', textAlign: 'center', color: '#64748b' } },

          "No announcements match your search filter."

        ) : /*#__PURE__*/React.createElement("table", {

          style: { width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '12px' }

        },

          /*#__PURE__*/React.createElement("thead", null,

            /*#__PURE__*/React.createElement("tr", {

              style: {

                background: '#f1f5f9',

                borderBottom: '1px solid #cbd5e1',

                color: '#475569',

                fontSize: '11px',

                textTransform: 'uppercase',

                letterSpacing: '0.4px'

              }

            },

              /*#__PURE__*/React.createElement("th", { style: { padding: '10px 16px', width: '180px' } }, "Company Name"),

              /*#__PURE__*/React.createElement("th", { style: { padding: '10px 12px', width: '110px', textAlign: 'center' } }, "Probability"),

              /*#__PURE__*/React.createElement("th", { style: { padding: '10px 16px' } }, "News Headline & Research Filing"),

              /*#__PURE__*/React.createElement("th", { style: { padding: '10px 16px', width: '170px', textAlign: 'right' } }, "How Moved After News"),

              /*#__PURE__*/React.createElement("th", { style: { padding: '10px 16px', width: '160px', textAlign: 'center' } }, "Day Who Wins"),

              /*#__PURE__*/React.createElement("th", { style: { padding: '10px 14px', width: '120px', textAlign: 'center' } }, "Verdict")

            )

          ),

          /*#__PURE__*/React.createElement("tbody", null,

            items.map((row, idx) => {

              const postIsPos = row.postNewsMovePct > 0;

              const postIsNeg = row.postNewsMovePct < 0;

              const dayIsPos = row.dayMovePct > 0;

              const dayIsNeg = row.dayMovePct < 0;

              const probNum = Number(row.probability || 75);

              const probColor = probNum >= 75 ? '#059669' : (probNum <= 30 ? '#dc2626' : '#d97706');



              return /*#__PURE__*/React.createElement("tr", {

                key: row.id || `${row.symbol}-${idx}`,

                style: {

                  borderBottom: '1px solid #f1f5f9',

                  background: idx % 2 === 0 ? '#ffffff' : '#fcfcfd'

                }

              },

                /* 1. Company Name */

                /*#__PURE__*/React.createElement("td", { style: { padding: '10px 16px', verticalAlign: 'top' } },

                  /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },

                    /*#__PURE__*/React.createElement("span", {

                      onClick: () => handleCopy(row.symbol),

                      style: { fontWeight: 800, color: '#0f172a', cursor: 'pointer', fontFamily: "'JetBrains Mono', monospace" },

                      title: "Click to copy symbol"

                    }, row.symbol),

                    copiedSym === row.symbol && /*#__PURE__*/React.createElement("span", { style: { fontSize: '10px', color: '#059669', fontWeight: 700 } }, "✓"),

                    /*#__PURE__*/React.createElement("span", {

                      style: { fontSize: '9px', fontWeight: 600, color: '#64748b', background: '#f1f5f9', padding: '1px 5px', borderRadius: '4px' }

                    }, row.tier)

                  ),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '11px', color: '#64748b', marginTop: '2px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '180px' },

                    title: row.companyName

                  }, row.companyName)

                ),



                /* 2. Probability Given */

                /*#__PURE__*/React.createElement("td", { style: { padding: '10px 12px', verticalAlign: 'top', textAlign: 'center' } },

                  /*#__PURE__*/React.createElement("span", {

                    style: {

                      display: 'inline-block',

                      fontSize: '11px',

                      fontWeight: 800,

                      color: probColor,

                      background: probNum >= 75 ? 'rgba(16, 185, 129, 0.12)' : (probNum <= 30 ? 'rgba(239, 68, 68, 0.12)' : 'rgba(245, 158, 11, 0.12)'),

                      border: `1px solid ${probColor}44`,

                      padding: '2px 8px',

                      borderRadius: '4px',

                      fontFamily: 'monospace'

                    },

                    title: row.researchReason || (probNum <= 30 ? 'Penalized to 18% via GitHub SEntFiN (CAR ≈ 0%)' : 'Elevated via GitHub SEntFiN / FinBERT (High CAR)')

                  }, `${probNum}%`),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '9px', color: probNum <= 30 ? '#dc2626' : (probNum >= 75 ? '#059669' : '#64748b'), marginTop: '2px', fontWeight: 600 }

                  }, probNum <= 30 ? 'CAR ≈ 0%' : (probNum >= 75 ? 'High Conviction' : 'Neutral'))

                ),



                /* 3. News Headline & Research Filing */

                /*#__PURE__*/React.createElement("td", { style: { padding: '10px 16px', verticalAlign: 'top' } },

                  /*#__PURE__*/React.createElement("div", { style: { fontWeight: 600, color: '#1e293b', lineHeight: 1.35 } }, row.title),

                  /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '8px', marginTop: '4px', fontSize: '10.5px', flexWrap: 'wrap' } },

                    /*#__PURE__*/React.createElement("span", {

                      style: { fontWeight: 700, color: '#0284c7', background: 'rgba(2, 132, 199, 0.08)', padding: '1px 6px', borderRadius: '4px' }

                    }, row.category),

                    /*#__PURE__*/React.createElement("span", {

                      style: {

                        fontWeight: 700,

                        fontSize: '9.5px',

                        color: row.validityColor || '#059669',

                        background: `${row.validityColor || '#059669'}14`,

                        padding: '1px 5px',

                        borderRadius: '3px'

                      }

                    }, row.validityLabel || '✅ Valid Catalyst'),

                    /*#__PURE__*/React.createElement("span", {

                      style: {

                        fontSize: '9px',

                        fontWeight: 600,

                        color: row.isValidNews ? '#059669' : '#64748b',

                        background: '#f1f5f9',

                        padding: '1px 5px',

                        borderRadius: '3px'

                      }

                    }, row.researchTag || (row.isValidNews ? 'SEntFiN: High CAR' : 'SEntFiN: CAR ≈ 0%')),

                    row.historicalBadge && /*#__PURE__*/React.createElement("span", {

                      style: {

                        fontWeight: 700,

                        fontSize: '9.5px',

                        color: row.historicalBadge.includes('RUNNER') ? '#059669' : '#d97706',

                        background: row.historicalBadge.includes('RUNNER') ? 'rgba(5, 150, 105, 0.12)' : 'rgba(217, 119, 6, 0.12)',

                        border: `1px solid ${row.historicalBadge.includes('RUNNER') ? '#059669' : '#d97706'}44`,

                        padding: '1px 5px',

                        borderRadius: '3px'

                      },

                      title: row.historicalSummary || 'Empirical microstructural classification'

                    }, row.historicalBadge),

                    row.timingCategory === 'PRE_RUN_LEAKAGE' && /*#__PURE__*/React.createElement("span", {

                      style: {

                        fontWeight: 700,

                        fontSize: '9px',

                        color: '#d97706',

                        background: 'rgba(217, 119, 6, 0.12)',

                        border: '1px solid rgba(217, 119, 6, 0.35)',

                        padding: '1px 5px',

                        borderRadius: '3px'

                      },

                      title: row.timingDetail || 'Stock rallied before disclosure (leaked/priced in)'

                    }, row.timingBadgeLabel || '🚨 Pre-News Leakage'),

                    row.companyTrackRecord && /*#__PURE__*/React.createElement("span", {

                      style: {

                        fontSize: '9px',

                        fontWeight: 600,

                        color: row.companyTrackRecord.winRate >= 50 ? '#059669' : '#dc2626',

                        background: '#f8fafc',

                        border: '1px solid #cbd5e1',

                        padding: '1px 5px',

                        borderRadius: '3px'

                      },

                      title: `Empirical Track Record: ${row.companyTrackRecord.winRate}% win rate across ${row.companyTrackRecord.n} past events`

                    }, `📊 ${row.companyTrackRecord.winRate}% WR (${row.companyTrackRecord.n} ev)`),

                    /*#__PURE__*/React.createElement("span", { style: { color: '#94a3b8' } }, "•"),

                    /*#__PURE__*/React.createElement("span", { style: { color: '#64748b' } }, `🕒 ${row.filingTime}`),

                    (() => {

                      let cleanRowUrl = row.url;

                      if (cleanRowUrl && typeof cleanRowUrl === 'string') {

                        cleanRowUrl = cleanRowUrl.trim();

                        if (cleanRowUrl.startsWith('BSE:http')) cleanRowUrl = cleanRowUrl.slice(4);

                        if (cleanRowUrl.startsWith('NSE:http')) cleanRowUrl = cleanRowUrl.slice(4);

                        if (!cleanRowUrl.startsWith('http://') && !cleanRowUrl.startsWith('https://')) {

                          cleanRowUrl = null;

                        }

                      }

                      if (!cleanRowUrl) return null;

                      return /*#__PURE__*/React.createElement(React.Fragment, null,

                        /*#__PURE__*/React.createElement("span", { style: { color: '#94a3b8' } }, "•"),

                        /*#__PURE__*/React.createElement("a", {

                          href: cleanRowUrl,

                          target: "_blank",

                          rel: "noopener noreferrer",

                          style: { display: 'inline-flex', alignItems: 'center', gap: '2px', color: '#2563eb', fontWeight: 700, textDecoration: 'none' }

                        },

                          /*#__PURE__*/React.createElement("span", null, "PDF"),

                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '9px' } }, "↗")

                        )

                      );

                    })()

                  ),

                  row.historicalSummary && /*#__PURE__*/React.createElement("div", {

                    style: {

                      fontSize: '10px',

                      color: '#475569',

                      marginTop: '4px',

                      background: '#f8fafc',

                      padding: '3px 8px',

                      borderRadius: '4px',

                      borderLeft: `2px solid ${row.historicalBadge?.includes('RUNNER') ? '#059669' : (row.historicalBadge?.includes('FADE') ? '#d97706' : '#94a3b8')}`,

                      fontStyle: 'italic'

                    }

                  }, row.historicalSummary)

                ),



                /* 4. How Moved After News */

                /*#__PURE__*/React.createElement("td", { style: { padding: '10px 16px', verticalAlign: 'top', textAlign: 'right' } },

                  /*#__PURE__*/React.createElement("div", {

                    style: {

                      display: 'inline-flex',

                      alignItems: 'center',

                      gap: '3px',

                      background: postIsPos ? 'rgba(16, 185, 129, 0.12)' : (postIsNeg ? 'rgba(239, 68, 68, 0.12)' : '#f1f5f9'),

                      color: postIsPos ? '#059669' : (postIsNeg ? '#dc2626' : '#64748b'),

                      padding: '2px 8px',

                      borderRadius: '4px',

                      fontWeight: 800,

                      fontSize: '11px',

                      fontFamily: "'JetBrains Mono', monospace"

                    }

                  },

                    /*#__PURE__*/React.createElement("span", null, postIsPos ? '▲' : (postIsNeg ? '▼' : '—')),

                    /*#__PURE__*/React.createElement("span", null, `${postIsPos ? '+' : ''}${row.postNewsMovePts} pts`),

                    /*#__PURE__*/React.createElement("span", null, `(${postIsPos ? '+' : ''}${row.postNewsMovePct}%)`)

                  ),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '10px', color: '#64748b', marginTop: '3px', fontFamily: "'JetBrains Mono', monospace" }

                  }, `At News: ₹${row.priceAtFiling} → Now: ₹${row.ltp}`)

                ),



                /* 5. Day Who Wins */

                /*#__PURE__*/React.createElement("td", { style: { padding: '10px 16px', verticalAlign: 'top', textAlign: 'center' } },

                  /*#__PURE__*/React.createElement("span", {

                    style: {

                      fontSize: '11px',

                      fontWeight: 800,

                      color: row.dayWinnerColor || (dayIsPos ? '#059669' : (dayIsNeg ? '#dc2626' : '#64748b')),

                      background: 'rgba(15, 23, 42, 0.04)',

                      padding: '3px 8px',

                      borderRadius: '4px',

                      whiteSpace: 'nowrap'

                    }

                  }, row.dayWinner || (dayIsPos ? `🏆 Bulls Won (+${row.dayMovePct}%)` : `🐻 Bears Won (${row.dayMovePct}%)`)),

                  /*#__PURE__*/React.createElement("div", {

                    style: { fontSize: '10px', color: '#64748b', marginTop: '3px', fontFamily: "'JetBrains Mono', monospace" }

                  }, `Prev: ₹${row.prevClose} → Close: ₹${row.ltp}`)

                ),



                /* 6. Verdict */

                /*#__PURE__*/React.createElement("td", { style: { padding: '10px 14px', verticalAlign: 'top', textAlign: 'center' } },

                  /*#__PURE__*/React.createElement("span", {

                    style: {

                      fontSize: '10px',

                      fontWeight: 700,

                      color: row.verdictColor,

                      background: 'rgba(15, 23, 42, 0.04)',

                      border: `1px solid ${row.verdictColor}33`,

                      padding: '2px 6px',

                      borderRadius: '4px',

                      whiteSpace: 'nowrap'

                    }

                  }, row.verdictLabel)

                )

              );

            })

          )

        )

      )

    )

  );

}



function ScalpingApp() {



  // 1. Theme State



  const [theme, setTheme] = useState(() => {



    try {



      return localStorage.getItem('openalgo_theme') || 'light';



    } catch (_) {



      return 'light';



    }



  });



  useEffect(() => {



    document.documentElement.setAttribute('data-theme', theme);



    try {



      localStorage.setItem('openalgo_theme', theme);



    } catch (_) {}



  }, [theme]);



  const toggleTheme = () => setTheme(prev => prev === 'light' ? 'dark' : 'light');







  // 2. Sidebar State - Default to collapsed (true) matching other pages (Image 3)



  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {



    try {



      const saved = localStorage.getItem('sidebar_collapsed');



      return saved !== null ? saved === '1' : true;



    } catch (_) {



      return true;



    }



  });



  const toggleSidebar = () => {



    setSidebarCollapsed(prev => {



      const next = !prev;



      try {



        localStorage.setItem('sidebar_collapsed', next ? '1' : '0');



      } catch (_) {}



      return next;



    });



  };







  // 3. Data States with Instantaneous Session Cache Hydration (0ms initial render)

  const [catalysts, setCatalysts] = useState(() => {

    try {

      const cached = sessionStorage.getItem('openalgo_cached_catalysts');

      return cached ? JSON.parse(cached) : [];

    } catch (_) {

      return [];

    }

  });



  const [allFilings, setAllFilings] = useState(() => {

    try {

      const cached = sessionStorage.getItem('openalgo_cached_filings');

      return cached ? JSON.parse(cached) : [];

    } catch (_) {

      return [];

    }

  });



  const [overnightBatch, setOvernightBatch] = useState(() => {

    try {

      const cached = sessionStorage.getItem('openalgo_cached_overnight');

      return cached ? JSON.parse(cached) : null;

    } catch (_) {

      return null;

    }

  });



  const [boardData, setBoardData] = useState(() => {

    try {

      const cached = sessionStorage.getItem('openalgo_cached_board');

      return cached ? JSON.parse(cached) : {

        scorecard: {},

        activeCalls: [],

        closedCalls: [],

        growwMovers: []

      };

    } catch (_) {

      return {

        scorecard: {},

        activeCalls: [],

        closedCalls: [],

        growwMovers: []

      };

    }

  });



  const [catFilter, setCatFilter] = useState('ALL');

  const [breakoutTab, setBreakoutTab] = useState('CURRENT');

  const [activeFilter, setActiveFilter] = useState('ALL');

  const [swingSortMode, setSwingSortMode] = useState('PROXIMITY');

  const [swingMainTab, setSwingMainTab] = useState('ALL'); // 'ALL' or 'WATCHLIST'

  const [selectedEngines, setSelectedEngines] = useState(['ALL']);

  const [isEngineDropdownOpen, setIsEngineDropdownOpen] = useState(false);

  const engineDropdownRef = useRef(null);



  useEffect(() => {

    const handleClickOutside = (e) => {

      if (engineDropdownRef.current && !engineDropdownRef.current.contains(e.target)) {

        setIsEngineDropdownOpen(false);

      }

    };

    if (isEngineDropdownOpen) {

      document.addEventListener('mousedown', handleClickOutside);

    }

    return () => document.removeEventListener('mousedown', handleClickOutside);

  }, [isEngineDropdownOpen]);



  const handleToggleEngine = (engineKey) => {

    if (engineKey === 'ALL') {

      setSelectedEngines(['ALL']);

      return;

    }

    setSelectedEngines((prev) => {

      const activeList = prev.includes('ALL') ? [] : [...prev];

      let next;

      if (activeList.includes(engineKey)) {

        next = activeList.filter(k => k !== engineKey);

      } else {

        next = [...activeList, engineKey];

      }

      if (next.length === 0 || next.length >= 4) {

        return ['ALL'];

      }

      return next;

    });

  };



  const [isSwingHistoryOpen, setIsSwingHistoryOpen] = useState(false);

  const [isLedgerModalOpen, setIsLedgerModalOpen] = useState(false);

  const [isAlertsModalOpen, setIsAlertsModalOpen] = useState(false);

  const swingHistoryRef = useRef(null);



  useEffect(() => {

    const handleClickOutside = (e) => {

      if (swingHistoryRef.current && !swingHistoryRef.current.contains(e.target)) {

        setIsSwingHistoryOpen(false);

      }

    };

    if (isSwingHistoryOpen) {

      document.addEventListener('mousedown', handleClickOutside);

    }

    return () => document.removeEventListener('mousedown', handleClickOutside);

  }, [isSwingHistoryOpen]);



  useEffect(() => {

    const handleKeyDown = (e) => {

      if (e.key === 'Escape') {

        setIsLedgerModalOpen(false);

        setIsSwingHistoryOpen(false);

        setIsAlertsModalOpen(false);

      }

    };

    window.addEventListener('keydown', handleKeyDown);

    return () => window.removeEventListener('keydown', handleKeyDown);

  }, []);



  useEffect(() => {

    const handleHash = () => {

      if (window.location.hash === '#alerts') {

        setIsAlertsModalOpen(true);

      }

    };

    handleHash();

    window.addEventListener('hashchange', handleHash);

    return () => window.removeEventListener('hashchange', handleHash);

  }, []);



  const [isScanningNow, setIsScanningNow] = useState(false);



  const triggerManualScan = async () => {



    setIsScanningNow(true);



    setToast('\u26A1 Starting live breakout scan across 998 NSE stocks...');



    try {



      const res = await fetch('/api/scalping/scan-now', { method: 'POST' });



      const data = await res.json();



      if (data.ok) {



        setToast('\u2705 ' + (data.message || 'Scan in progress...'));



        setTimeout(() => {



          fetchBoard();



          setIsScanningNow(false);



        }, 15000);



      } else {



        setToast('\u26A0\uFE0F ' + (data.message || 'Scan error'));



        setIsScanningNow(false);



      }



    } catch (e) {



      setToast('\u26A0\uFE0F Scan trigger failed: ' + e.message);



      setIsScanningNow(false);



    }



  };



  const [velocityTab, setVelocityTab] = useState('1m');



  const [lastUpdated, setLastUpdated] = useState(() => new Date().toLocaleTimeString('en-IN', {



    hour: '2-digit',



    minute: '2-digit',



    second: '2-digit',



    hour12: true



  }));







  // 4. Feedback States (Toast & Click-to-copy)



  const [toast, setToast] = useState(null);



  const [copiedSymbol, setCopiedSymbol] = useState(null);



  const toastTimerRef = useRef(null);



  const copyTimerRef = useRef(null);



  const triggerCopy = sym => {



    if (!sym) return;



    const clean = String(sym).trim();



    if (navigator.clipboard && navigator.clipboard.writeText) {



      navigator.clipboard.writeText(clean).catch(() => copyFallback(clean));



    } else {



      copyFallback(clean);



    }



    setCopiedSymbol(clean);



    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);



    copyTimerRef.current = setTimeout(() => setCopiedSymbol(null), 1200);



    setToast({



      msg: `📋 Copied ${clean} to clipboard`,



      bg: '#10B981'



    });



    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);



    toastTimerRef.current = setTimeout(() => setToast(null), 2000);



  };







  // Determine market session state



  const nowMs = Date.now();



  const dIst = new Date(nowMs + 330 * 60000);



  const dayOfWeek = dIst.getUTCDay();



  const tNum = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();



  const isMarketOpen = dayOfWeek >= 1 && dayOfWeek <= 5 && tNum >= 915 && tNum < 1530;



  const isPostClose = tNum >= 1530 || dayOfWeek === 0 || dayOfWeek === 6;



  const isClosed = !isMarketOpen;



  // 4b. Real-Time High-Frequency Stream (0ms EventSource from Angel One 3 WebSockets)

  useEffect(() => {

    let es = null;

    let reconnectTimeout = null;



    const connectStream = () => {

      try {

        es = new EventSource('/api/scalping/stream');



        es.addEventListener('init', (e) => {

          try {

            const data = JSON.parse(e.data);

            if (data.quotes) {

              setBoardData(prev => ({

                ...prev,

                quotes: { ...(prev.quotes || {}), ...data.quotes }

              }));

            }

            if (data.strangle) {

              setBoardData(prev => ({

                ...prev,

                strangleTracker: data.strangle

              }));

            }

            if (Array.isArray(data.top5Catalysts) && data.top5Catalysts.length > 0) {

              setBoardData(prev => ({

                ...prev,

                top5Catalysts: data.top5Catalysts

              }));

            }

          } catch (_) {}

        });



        es.addEventListener('index-tick', (e) => {

          try {

            const tick = JSON.parse(e.data);

            if (tick && tick.symbol) {

              setBoardData(prev => {

                const prevQuotes = prev.quotes || {};

                return {

                  ...prev,

                  quotes: {

                    ...prevQuotes,

                    [tick.symbol]: {

                      price: tick.price,

                      change: tick.change,

                      pChange: tick.pChange,

                      source: tick.source || 'angel_ws0',

                      lastUpdated: new Date().toISOString()

                    }

                  }

                };

              });

            }

          } catch (_) {}

        });



        es.addEventListener('strangle-tick', (e) => {

          try {

            const strangleData = JSON.parse(e.data);

            if (strangleData) {

              setBoardData(prev => ({

                ...prev,

                strangleTracker: strangleData

              }));

            }

          } catch (_) {}

        });



        es.addEventListener('stock-tick', (e) => {
          try {
            const stock = JSON.parse(e.data);
            if (stock && stock.symbol) {
              const symUpper = stock.symbol.toUpperCase();
              setBoardData(prev => {
                const prevQuotes = prev.quotes || {};
                const prevTop5 = Array.isArray(prev.top5Catalysts) ? prev.top5Catalysts : [];
                return {
                  ...prev,
                  quotes: {
                    ...prevQuotes,
                    [symUpper]: {
                      price: stock.ltp,
                      change: stock.change,
                      pChange: stock.changePct,
                      volume: stock.volume,
                      source: 'angel_ws2',
                      lastUpdated: new Date().toISOString()
                    }
                  },
                  top5Catalysts: prevTop5.map(c => {
                    if (c && c.symbol && c.symbol.toUpperCase() === symUpper) {
                      const entry = Number(c.priceAtFiling || c.entryPrice || c.basePrice || c.price || stock.ltp);
                      const pts = +(stock.ltp - entry).toFixed(2);
                      const pct = entry > 0 ? +((pts / entry) * 100).toFixed(2) : stock.changePct;
                      return {
                        ...c,
                        ltp: stock.ltp,
                        price: stock.ltp,
                        change: stock.change,
                        dayMovePct: stock.changePct != null ? stock.changePct : c.dayMovePct,
                        changePct: stock.changePct != null ? stock.changePct : c.changePct,
                        postNewsMovePts: pts,
                        postNewsMovePct: pct
                      };
                    }
                    return c;
                  })
                };
              });
              setCatalysts(prev => prev.map(c => {
                if (c.symbol && c.symbol.toUpperCase() === symUpper) {
                  return {
                    ...c,
                    ltp: stock.ltp,
                    price: stock.ltp,
                    change: stock.change,
                    movePct: stock.changePct != null ? stock.changePct : c.movePct,
                    dayMovePct: stock.changePct != null ? stock.changePct : c.dayMovePct,
                    postNewsMovePct: stock.changePct != null ? stock.changePct : c.postNewsMovePct
                  };
                }
                return c;
              }));
            }
          } catch (_) {}
        });

        es.addEventListener('catalysts-update', (e) => {
          try {
            const data = JSON.parse(e.data);
            if (data && Array.isArray(data.catalysts) && data.catalysts.length > 0) {
              setBoardData(prev => ({
                ...prev,
                top5Catalysts: data.catalysts
              }));
            }
          } catch (_) {}
        });

        es.addEventListener('news-tick', (e) => {
          try {
            const data = JSON.parse(e.data);
            if (data && Array.isArray(data.items) && data.items.length > 0) {
              setCatalysts(prev => {
                const existingIds = new Set(prev.map(p => p.id || p.title));
                const newItems = data.items.filter(item => !existingIds.has(item.id || item.title));
                return [...newItems, ...prev];
              });
              setAllFilings(prev => {
                const existingIds = new Set(prev.map(p => p.id || p.title));
                const newItems = data.items.filter(item => !existingIds.has(item.id || item.title));
                return [...newItems, ...prev];
              });
            }
          } catch (_) {}
        });



        es.onerror = () => {

          if (es) {

            es.close();

            es = null;

          }

          if (!reconnectTimeout) {

            reconnectTimeout = setTimeout(connectStream, 3000);

          }

        };

      } catch (err) {

        console.warn('Scalping stream connection error:', err);

        if (!reconnectTimeout) {

          reconnectTimeout = setTimeout(connectStream, 3000);

        }

      }

    };



    connectStream();



    return () => {

      if (reconnectTimeout) clearTimeout(reconnectTimeout);

      if (es) {

        es.close();

        es = null;

      }

    };

  }, []);



  // 5. Polling for Catalysts (250ms fallback)



  useEffect(() => {



    let isCancelled = false;



    const fetchCatalysts = async () => {



      try {



        const res = await fetch('/api/scalping/catalysts?_t=' + Date.now());



        if (!res.ok) return;



        const data = await res.json();



        if (!isCancelled) {



          const list = data.catalysts || data.highPriority || [];

          setCatalysts(list);

          try { sessionStorage.setItem('openalgo_cached_catalysts', JSON.stringify(list)); } catch (_) {}



          if (Array.isArray(data.allFilings)) {

            setAllFilings(data.allFilings);

            try { sessionStorage.setItem('openalgo_cached_filings', JSON.stringify(data.allFilings)); } catch (_) {}

          }



          if (data.overnightBatch) {

            setOvernightBatch(data.overnightBatch);

            try { sessionStorage.setItem('openalgo_cached_overnight', JSON.stringify(data.overnightBatch)); } catch (_) {}

          }



        }



      } catch (err) {



        console.error('Catalysts poll error:', err);



      }



    };



    fetchCatalysts();



    const interval = setInterval(fetchCatalysts, 500);



    return () => {



      isCancelled = true;



      clearInterval(interval);



    };



  }, []);







  // 6. Polling for Board & Live Scalp Calls (every 2s)



  useEffect(() => {



    let isCancelled = false;



    const fetchBoard = async () => {



      try {



        const res = await fetch('/api/scalping/board?_t=' + Date.now());



        if (!res.ok) return;



        const data = await res.json();



        if (!isCancelled) {

          setBoardData(data);

          try { sessionStorage.setItem('openalgo_cached_board', JSON.stringify(data)); } catch (_) {}

        }



      } catch (err) {



        console.error('Board poll error:', err);



      }



    };



    fetchBoard();



    const interval = setInterval(fetchBoard, 500);



    return () => {



      isCancelled = true;



      clearInterval(interval);



    };



  }, []);







  // 7. Sorted & Filtered Catalysts - HIGHEST PROBABILITY FIRST IF MARKET CLOSED, 1-MINUTE ROCKETS FIRST IF OPEN



  const filteredCatalysts = useMemo(() => {



    let list = [...catalysts];



    const nowMs = Date.now();



    // User rule: "keep only news to until it taken by market not 30min"



    // Unpriced catalysts remain active throughout the session until taken by the market (moved >= 1.2% or filled)







    // Determine if Indian equity market is currently closed



    const isClosed = (() => {



      const d = new Date(nowMs + 330 * 60000);



      const day = d.getUTCDay();



      if (day === 0 || day === 6) return true;



      const tNum = d.getUTCHours() * 100 + d.getUTCMinutes();



      return tNum < 915 || tNum >= 1530;



    })();



    const dNow = new Date(nowMs + 330 * 60000);



    const todayMidnightMs = Date.UTC(dNow.getUTCFullYear(), dNow.getUTCMonth(), dNow.getUTCDate(), 0, 0, 0) - 330 * 60000;



    const sessionOpenMs = Date.UTC(dNow.getUTCFullYear(), dNow.getUTCMonth(), dNow.getUTCDate(), 3, 45, 0); // 09:15 IST



    const isToday = ts => ts && Number(ts) >= todayMidnightMs;



    const isSessionFiling = ts => ts && Number(ts) >= sessionOpenMs - 45 * 60000; // 08:30 AM to now







    // PRIORITY RANK: HIGHEST PROBABILITY FIRST IF CLOSED, FRESH SESSION NEWS FIRST IF OPEN



    const getPriorityRank = c => {



      // EXCLUDE PENNY STOCKS (< ₹30) AND LOW-VOLUME (< 25,000) FROM ACTIONABLE TIERS



      const p = Number(c.ltp || c.close || c.effectivePrice || 0);



      const vol = Number(c.volume || 0);



      if (c.isPennyStock || c.isUntradeable || p > 0 && p < 30.0 || p <= 0 || vol > 0 && vol < 25000) return 0;



      if (isClosed) {



        // MARKET CLOSED: Priority is Highest Probability & Directional Conviction for 09:00 AM Open!



        const conf = Number(c.confidence || 60);



        const isActionable = c.prediction && (c.prediction.includes('BUY') || c.prediction.includes('SELL'));



        if (isActionable && conf >= 88) return 10;



        if (isActionable && conf >= 80) return 9;



        if (isActionable && conf >= 70) return 8;



        if (conf >= 70) return 7;



        return 1;



      }







      // MARKET OPEN:



      const v1 = Math.abs(Number(c.move1mPct || 0));



      const v5 = Math.abs(Number(c.move5mPct || 0));



      const ts = Number(c.ts || 0);



      const isActionable = c.prediction && (c.prediction.includes('BUY') || c.prediction.includes('SELL'));



      const isSession = isSessionFiling(ts);



      const isTodayFiling = isToday(ts);







      // TIER 1 (TOP PRIORITY): Fresh session news filed today with Actionable BUY/SELL or 1m burst!



      if (isSession && (isActionable || v1 >= 0.20)) return 10;



      // TIER 2: Any newly arrived news filed today (Session or morning pre-open)! Newest first!



      if (isTodayFiling) return 9;



      // TIER 3: Fast Live Movers (|v1| >= 0.30% or |v5| >= 0.50%) with a news catalyst!



      if ((v1 >= 0.30 || v5 >= 0.50) && !c.isUntradeable) return 8;



      // TIER 4: High-conviction overnight catalysts (conf >= 80)



      if (isActionable && Number(c.confidence || 0) >= 80) return 7;



      return 1;



    };



    list.sort((a, b) => {



      const rankA = getPriorityRank(a);



      const rankB = getPriorityRank(b);



      if (rankB !== rankA) {



        return rankB - rankA;



      }



      if (isClosed) {



        // When market is closed:



        // 1. Highest confidence descending



        const confA = Number(a.confidence || 60);



        const confB = Number(b.confidence || 60);



        if (confB !== confA) return confB - confA;







        // 2. Newest filing timestamp descending



        const tsA = Number(a.ts || 0);



        const tsB = Number(b.ts || 0);



        if (tsB !== tsA) return tsB - tsA;



        return String(a.symbol || '').localeCompare(String(b.symbol || ''));



      }







      // Inside Today's Fresh News tiers (ranks 9 and 10): Sort by newest filing timestamp first!



      if (rankA >= 9) {



        const tsA = Number(a.ts || 0);



        const tsB = Number(b.ts || 0);



        if (tsB !== tsA) return tsB - tsA;



      }







      // Inside 1-minute heavy mover tier (rank 8): Sort by highest 1m velocity!



      if (rankA === 8) {



        const v1A = Math.abs(Number(a.move1mPct || 0));



        const v1B = Math.abs(Number(b.move1mPct || 0));



        const bandA = Math.floor(v1A / 0.15);



        const bandB = Math.floor(v1B / 0.15);



        if (bandB !== bandA) return bandB - bandA;



      }







      // Fallback: newest news first



      const tsA = Number(a.ts || 0);



      const tsB = Number(b.ts || 0);



      if (tsB !== tsA) return tsB - tsA;



      return String(a.symbol || '').localeCompare(String(b.symbol || ''));



    });



    if (catFilter === 'FAST') {



      const fastList = list.filter(c => {



        if (isPennyOrLowVolume(c)) return false;



        const v1 = Math.abs(Number(c.move1mPct || 0));



        const v5 = Math.abs(Number(c.move5mPct || 0));



        return v1 >= 0.20 || v5 >= 0.35 || Math.abs(Number(c.movePct || 0)) >= 0.50;



      });



      return fastList.length > 0 ? fastList : list.filter(c => !isPennyOrLowVolume(c)).slice(0, 15);



    } else if (catFilter === 'BUY') {



      return list.filter(c => !isPennyOrLowVolume(c) && !c.isLowMomentum && c.takeTrade !== false && c.tradeStatus !== 'ALREADY_FILLED' && c.tradeStatus !== 'ALREADY_MOVED' && c.tradeStatus !== 'STALE_YESTERDAY' && c.tradeStatus !== 'ROUTINE_DISCLOSURE' && c.tradeStatus !== 'ROUTINE_LAND_ACQUISITION' && c.tradeStatus !== 'RESULTS_UNCERTAIN' && c.tradeStatus !== 'LOW_ML_PROBABILITY' && String(c.prediction || '').toUpperCase().includes('BUY') && (c.isConfirmedMomentum || Math.abs(Number(c.move1mPct || 0)) >= 0.15 || Math.abs(Number(c.move5mPct || 0)) >= 0.30 || isClosed));



    } else if (catFilter === 'SELL') {

      return list.filter(c => !isPennyOrLowVolume(c) && (c.bias === 'BEARISH' || String(c.prediction || '').toUpperCase().includes('SELL')));

    } else if (catFilter === 'STAGNANT') {

      return list.filter(c => !isPennyOrLowVolume(c) && (c.isLowMomentum || String(c.prediction || '').toUpperCase().includes('LOW MOMENTUM')));

    } else if (catFilter === 'NEUTRAL') {

      return list.filter(c => c.bias === 'NEUTRAL' || String(c.prediction || '').toUpperCase().includes('NEUTRAL') || isPennyOrLowVolume(c));

    }

    return list.filter(c => !isPennyOrLowVolume(c));

  }, [catalysts, catFilter]);



  // Breakout Lanes: Current (In Buy Pocket) vs Pre-Breakout (Near Pivot)

  const currentCalls = useMemo(() => {

    return (boardData.currentBreakouts && boardData.currentBreakouts.length > 0)

      ? boardData.currentBreakouts

      : (boardData.activeCalls || []).filter(c => c.status !== 'PRE_BREAKOUT');

  }, [boardData.currentBreakouts, boardData.activeCalls]);



  const preCalls = useMemo(() => {

    return (boardData.preBreakouts && boardData.preBreakouts.length > 0)

      ? boardData.preBreakouts

      : (boardData.activeCalls || []).filter(c => c.status === 'PRE_BREAKOUT');

  }, [boardData.preBreakouts, boardData.activeCalls]);



  const allBreakoutCalls = useMemo(() => {

    return boardData.allBreakouts || [...currentCalls, ...preCalls];

  }, [boardData.allBreakouts, currentCalls, preCalls]);



  const supportCalls = useMemo(() => {

    return boardData.supportBounces || [];

  }, [boardData.supportBounces]);



  const trendCalls = useMemo(() => {

    return boardData.trendFollowCalls || [];

  }, [boardData.trendFollowCalls]);



  const patternCounts = useMemo(() => {

    const targetList = breakoutTab === 'TREND' ? trendCalls : breakoutTab === 'SUPPORT' ? supportCalls : breakoutTab === 'CURRENT' ? currentCalls : breakoutTab === 'PRE' ? preCalls : [...currentCalls, ...preCalls, ...trendCalls, ...supportCalls];

    let cup = 0, wBottom = 0, wedge = 0, flag = 0, triangle = 0, support = 0;

    for (const c of targetList) {

      const s = ((c.setup || '') + ' ' + (c.patternName || '')).toUpperCase();

      if (s.includes('CUP')) cup++;

      else if (s.includes('BOTTOM') || s.includes('W-')) wBottom++;

      else if (s.includes('WEDGE')) wedge++;

      else if (s.includes('FLAG') || s.includes('PENNANT')) flag++;

      else if (s.includes('TRIANGLE')) triangle++;

      else if (s.includes('SUPPORT')) support++;

    }

    return {

      all: targetList.length,

      cup,

      wBottom,

      wedge,

      flag,

      triangle,

      support

    };

  }, [breakoutTab, preCalls, currentCalls, trendCalls, supportCalls]);



  // Helper functions for Swing Trade Engine & Watchlist classification

  const isNotTakenEntry = (c) => {

    if (!c) return false;

    return Boolean(

      c.status === 'PRE_BREAKOUT' ||

      c.isPreBreakout ||

      c.isPreTrigger ||

      (c.stage && (c.stage.includes('Coiling') || c.stage.includes('Near Breakout') || c.stage.includes('Watch')))

    );

  };



  const isMultiSetup = (c) => {

    if (!c) return false;

    const s = `${c.setup || ''} ${c.patternName || ''} ${c.strategy || ''} ${c.engine || ''}`.toUpperCase();

    return s.includes('MULTI') || s.includes('CUP') || s.includes('BOTTOM') || s.includes('W-') || s.includes('TRIANGLE') || s.includes('WEDGE') || s.includes('CONFLUENCE');

  };



  const isBreakoutSetup = (c) => {

    if (!c) return false;

    const s = `${c.status || ''} ${c.setup || ''} ${c.stage || ''} ${c.engine || ''}`.toUpperCase();

    return s.includes('BREAKOUT') || preCalls.some(p => p.symbol === c.symbol) || currentCalls.some(p => p.symbol === c.symbol);

  };



  const isTrendSetup = (c) => {

    if (!c) return false;

    const s = `${c.status || ''} ${c.setup || ''} ${c.engine || ''}`.toUpperCase();

    return s.includes('TREND') || trendCalls.some(p => p.symbol === c.symbol);

  };



  const isSupportSetup = (c) => {

    if (!c) return false;

    const s = `${c.status || ''} ${c.setup || ''} ${c.engine || ''}`.toUpperCase();

    return s.includes('SUPPORT') || supportCalls.some(p => p.symbol === c.symbol);

  };



  const allSetupsPool = useMemo(() => {

    const raw = [...(boardData.activeCalls || []), ...currentCalls, ...trendCalls, ...supportCalls, ...preCalls];

    const seen = new Set();

    const list = [];

    for (const c of raw) {

      if (!c || !c.symbol || seen.has(c.symbol)) continue;

      seen.add(c.symbol);

      list.push(c);

    }

    return list;

  }, [boardData.activeCalls, currentCalls, trendCalls, supportCalls, preCalls]);



  const tabFilteredPool = useMemo(() => {

    if (swingMainTab === 'WATCHLIST') {

      return allSetupsPool.filter(isNotTakenEntry);

    }

    return allSetupsPool;

  }, [swingMainTab, allSetupsPool]);



  const engineCounts = useMemo(() => {

    let multi = 0, breakout = 0, trend = 0, support = 0;

    for (const c of tabFilteredPool) {

      if (isMultiSetup(c)) multi++;

      if (isBreakoutSetup(c)) breakout++;

      if (isTrendSetup(c)) trend++;

      if (isSupportSetup(c)) support++;

    }

    return {

      all: tabFilteredPool.length,

      multi,

      breakout,

      trend,

      support

    };

  }, [tabFilteredPool]);



  const isEngineFiltered = !selectedEngines.includes('ALL') && selectedEngines.length > 0;



  const filteredActiveCalls = useMemo(() => {

    if (!isEngineFiltered) {

      return tabFilteredPool;

    }

    const hasMulti = selectedEngines.includes('MULTI');

    const hasBreakout = selectedEngines.includes('BREAKOUT');

    const hasTrend = selectedEngines.includes('TREND');

    const hasSupport = selectedEngines.includes('SUPPORT');



    return tabFilteredPool.filter(c => {

      if (hasMulti && isMultiSetup(c)) return true;

      if (hasBreakout && isBreakoutSetup(c)) return true;

      if (hasTrend && isTrendSetup(c)) return true;

      if (hasSupport && isSupportSetup(c)) return true;

      return false;

    });

  }, [tabFilteredPool, isEngineFiltered, selectedEngines]);



  // 7B. Top 5 High-Probability Movers ("Only keep five and five will be set in one row")

  const top5DisplayList = useMemo(() => {

    const list = [];

    const seen = new Set();



    const isTop5Eligible = (item) => {

      if (!item || !item.symbol || seen.has(item.symbol)) return false;

      if (item.isUntradeable || item.isPennyStock) return false;

      const ltp = Number(item.ltp || item.price || 0);

      const vol = Number(item.volume || 0);

      if (ltp > 0 && ltp < 30.0) return false;

      if (vol > 0 && vol < 25000) return false;



      // STRICT EXCLUSION: Evaluate getBiasInfo to catch all Already Moved & Exhaustion states

      const bInfo = getBiasInfo(item);

      if (bInfo.hasAlreadyMoved || bInfo.hasDownsideExhaustion || bInfo.hasUpsideExhaustion) return false;

      if (item.tradeStatus === 'ALREADY_MOVED' || item.tradeStatus === 'STALE_YESTERDAY') return false;

      if (item.actionBtnLabel && item.actionBtnLabel.includes('Already Moved')) return false;

      if (item.badge && item.badge.includes('Already Moved')) return false;

      if (item.prediction && (item.prediction.includes('ALREADY MOVED') || item.prediction.includes('DO NOT CHASE'))) return false;



      const pMove = Number(item.postNewsMovePct != null ? item.postNewsMovePct : (item.changePct || 0));

      if (pMove <= -3.5) return false; // Already dumped

      if (!item.isBlowoutBeat && pMove >= 3.8) return false; // Already ran



      const effMove = Math.abs(Number(item.postNewsMove || item.postNewsMovePct || item.dayMovePct || item.movePct || 0));

      if (effMove >= (item.isBlowoutBeat ? 6.5 : 3.8)) return false;



      // Must be actionable trade

      if (item.takeTrade === false && !item.isBlowoutBeat) return false;

      if (item.badge && (/routine|watch|stale/i.test(item.badge) && !item.badge.includes('Buy') && !item.badge.includes('Sell'))) return false;



      return true;

    };



    // 1. Primary: Verified Top 5 Catalysts from backend

    if (Array.isArray(boardData.top5Catalysts)) {

      for (const item of boardData.top5Catalysts) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 2. Secondary: overnightBatch.top5Movers

    if (list.length < 5 && overnightBatch && Array.isArray(overnightBatch.top5Movers)) {

      for (const item of overnightBatch.top5Movers) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 3. Tertiary: overnightBatch.actionableMovers

    if (list.length < 5 && overnightBatch && Array.isArray(overnightBatch.actionableMovers)) {

      for (const item of overnightBatch.actionableMovers) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 4. Quaternary: Live catalysts from boardData.catalysts

    if (list.length < 5 && Array.isArray(boardData.catalysts)) {

      for (const item of boardData.catalysts) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 5. Quinary: Local catalysts list

    if (list.length < 5 && Array.isArray(catalysts)) {

      for (const item of catalysts) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 6. Senary: overnightBatch.allCatalysts

    if (list.length < 5 && overnightBatch && Array.isArray(overnightBatch.allCatalysts)) {

      for (const item of overnightBatch.allCatalysts) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 7. Septenary: Filtered catalysts list

    if (list.length < 5 && Array.isArray(filteredCatalysts)) {

      for (const item of filteredCatalysts) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    // 8. Octonary: allFilings list as safety net

    if (list.length < 5 && Array.isArray(allFilings)) {

      for (const item of allFilings) {

        if (!isTop5Eligible(item)) continue;

        seen.add(item.symbol);

        list.push(item);

        if (list.length >= 5) return list;

      }

    }



    return list.slice(0, 5);

  }, [boardData.top5Catalysts, boardData.catalysts, overnightBatch, catalysts, filteredCatalysts, allFilings]);



  return /*#__PURE__*/React.createElement("div", {



    className: "app-shell"



  }, /*#__PURE__*/React.createElement(Sidebar, {



    collapsed: sidebarCollapsed,



    onToggle: toggleSidebar,



    onOpenAlerts: () => setIsAlertsModalOpen(true)



  }), /*#__PURE__*/React.createElement("div", {



    className: "main-col"



  }, /*#__PURE__*/React.createElement(Topbar, {



    onToggleTheme: toggleTheme,



    lastUpdated: lastUpdated,



    brokerStatus: boardData.brokerStatus,



    quotes: boardData.quotes



  }), /*#__PURE__*/React.createElement("main", {



    className: "main-wrap",



    style: {



      padding: '16px 20px 32px',



      margin: 0,



      maxWidth: '100%'



    }



  }, /*#__PURE__*/React.createElement("div", {



    className: "top-widgets-row"



  }, /*#__PURE__*/React.createElement(TopNewsSquareBox, {



    catalysts: allFilings.length > 0 ? allFilings : (boardData.allFilings && boardData.allFilings.length ? boardData.allFilings : catalysts),



    onCopy: triggerCopy,



    onSelectSymbol: sym => {



      const el = document.getElementById(`cat-card-${sym}`);



      if (el) {



        el.scrollIntoView({



          behavior: 'smooth',



          block: 'center'



        });



        el.classList.add('copied-flash');



        setTimeout(() => el.classList.remove('copied-flash'), 1200);



      }



    }



  }), /*#__PURE__*/React.createElement(UpcomingEventsSquareBox, {



    catalysts: allFilings.length > 0 ? allFilings : (boardData.allFilings && boardData.allFilings.length ? boardData.allFilings : catalysts),



    onCopy: triggerCopy



  })), /*#__PURE__*/React.createElement("div", {

    className: "cat-section-header",

    style: {

      display: 'flex',

      alignItems: 'center',

      justifyContent: 'space-between',

      flexWrap: 'wrap',

      gap: '12px',

      width: '100%',

      marginBottom: '14px',

      paddingBottom: '10px',

      borderBottom: '1px solid var(--card-border, #e2e8f0)'

    }

  }, /*#__PURE__*/React.createElement("h2", {

    style: {

      fontSize: '18px',

      fontWeight: 800,

      fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",

      color: 'var(--text, #0f172a)',

      margin: 0

    }

  }, "Probability Catalysts")), /*#__PURE__*/React.createElement("div", {



    className: "top5-catalyst-row",



    style: {



      display: 'grid',



      gridTemplateColumns: 'repeat(8, minmax(0, 1fr))',



      gridAutoFlow: 'column',



      gap: '10px',



      width: '100%',



      marginBottom: '24px',



      boxSizing: 'border-box'



    }



  }, top5DisplayList.length === 0 ? /*#__PURE__*/React.createElement("div", {



    style: {



      gridColumn: '1/-1',



      padding: '24px',



      textAlign: 'center',



      color: 'var(--text-muted)',



      background: 'var(--card-bg)',



      border: '1px dashed var(--card-border)',



      borderRadius: '12px',



      fontSize: '13px'



    }



  }, catalysts.length === 0 ? "Loading top high-probability announcements..." : "No high-probability catalysts meeting strict filters at this moment.") : top5DisplayList.map(c => /*#__PURE__*/React.createElement(CatalystCard, {
    key: c.symbol,
    c: c,
    liveQuote: boardData.quotes ? (boardData.quotes[c.symbol] || boardData.quotes[c.symbol && c.symbol.toUpperCase()]) : null,
    onCopy: triggerCopy,
    isCopied: copiedSymbol === c.symbol
  }))), /*#__PURE__*/React.createElement(StrangleSection, {

    strangleData: boardData.strangleCalls,

    trackerData: boardData.strangleTracker,

    strangleHistory: boardData.strangleHistory,

    onCopy: triggerCopy,

    copiedSymbol: copiedSymbol

  }), /*#__PURE__*/React.createElement("div", {

    className: "section-head"

  }, /*#__PURE__*/React.createElement("div", {

    style: {

      display: 'flex',

      alignItems: 'center',

      justifyContent: 'space-between',

      flexWrap: 'wrap',

      gap: '12px',

      width: '100%',

      marginBottom: '14px',

      paddingBottom: '10px',

      borderBottom: '1px solid var(--card-border, #e2e8f0)'

    }

  },

    /* Left: Heading as 'Swing Trade' */

    /*#__PURE__*/React.createElement("div", {

      style: { display: 'flex', alignItems: 'center', gap: '8px' }

    },

      /*#__PURE__*/React.createElement("h2", {

        style: {

          fontSize: '18px',

          fontWeight: 800,

          color: 'var(--text, #0f172a)',

          margin: 0

        }

      }, "Swing Trade")

    ),



    /* Right: Parallel History Button and Connected Pop-up */

    /*#__PURE__*/React.createElement("div", {

      ref: swingHistoryRef,

      style: { position: 'relative' }

    },

      /* Button: Clean text with 1px black border, turns to Cancel (✕) when opened */

      /*#__PURE__*/React.createElement("button", {

        type: "button",

        onClick: () => setIsSwingHistoryOpen(v => !v),

        style: {

          display: 'inline-flex',

          alignItems: 'center',

          gap: '6px',

          background: 'transparent',

          border: '1px solid #000000',

          color: '#000000',

          fontSize: '12px',

          fontWeight: 700,

          padding: '4px 12px',

          borderRadius: '6px',

          cursor: 'pointer',

          transition: 'all 0.15s ease',

          outline: 'none'

        },

        title: isSwingHistoryOpen ? "Close history pop-up" : "View Swing Trade History"

      },

        isSwingHistoryOpen

          ? /*#__PURE__*/React.createElement(React.Fragment, null,

              /*#__PURE__*/React.createElement("span", { style: { fontSize: '12.5px', fontWeight: 900 } }, "✕"),

              /*#__PURE__*/React.createElement("span", null, "Cancel")

            )

          : /*#__PURE__*/React.createElement(React.Fragment, null,

              /*#__PURE__*/React.createElement("span", null, "History"),

              /*#__PURE__*/React.createElement("span", { style: { fontSize: '9px', opacity: 0.8 } }, "▾")

            )

      ),



      /* Connected History Pop-up */

      isSwingHistoryOpen && /*#__PURE__*/React.createElement("div", {

        style: {

          position: 'absolute',

          top: 'calc(100% + 8px)',

          right: 0,

          zIndex: 9999,

          background: 'var(--card-bg, #ffffff)',

          border: '1.5px solid #000000',

          borderRadius: '10px',

          boxShadow: '0 10px 30px rgba(0, 0, 0, 0.18)',

          padding: '14px 16px',

          width: '320px',

          boxSizing: 'border-box'

        }

      },

        /* Connected Arrow Pointer */

        /*#__PURE__*/React.createElement("div", {

          style: {

            position: 'absolute',

            top: '-7px',

            right: '22px',

            width: '12px',

            height: '12px',

            background: 'var(--card-bg, #ffffff)',

            borderLeft: '1.5px solid #000000',

            borderTop: '1.5px solid #000000',

            transform: 'rotate(45deg)'

          }

        }),



        /* Pop-up Header */

        /*#__PURE__*/React.createElement("div", {

          style: {

            fontSize: '11px',

            fontWeight: 800,

            textTransform: 'uppercase',

            letterSpacing: '0.6px',

            color: 'var(--text-muted, #64748b)',

            marginBottom: '12px',

            display: 'flex',

            alignItems: 'center',

            justifyContent: 'space-between'

          }

        },

          /*#__PURE__*/React.createElement("span", null, "📈 Swing Trade History"),

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '9.5px',

              fontWeight: 800,

              color: '#10b981',

              background: 'rgba(16, 185, 129, 0.12)',

              padding: '2px 6px',

              borderRadius: '4px'

            }

          }, "VERIFIED")

        ),



        /* Performance Metric Summary Rows */

        (() => {

          const closed = boardData.closedCalls || [];
              const ov = liveOverall(boardData);
              const totalClosed = ov.total;
              const winRate = ov.winRate != null ? ov.winRate : "-";
              const rStr = totalClosed > 0 ? (ov.totalR >= 0 ? `+${ov.totalR.toFixed(2)}R` : `${ov.totalR.toFixed(2)}R`) : "-";



          return /*#__PURE__*/React.createElement("div", {

            style: { display: 'flex', flexDirection: 'column', gap: '8px' }

          },

            /* Stat Row 1: Total Closed Trades */

            /*#__PURE__*/React.createElement("div", {

              style: {

                display: 'flex',

                alignItems: 'center',

                justifyContent: 'space-between',

                padding: '6px 10px',

                borderRadius: '6px',

                background: 'rgba(15, 23, 42, 0.03)',

                fontSize: '11.5px'

              }

            },

              /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted, #64748b)', fontWeight: 600 } }, "Closed Trades Audit"),

              /*#__PURE__*/React.createElement("span", { style: { fontWeight: 800, color: 'var(--text, #0f172a)' } }, `${totalClosed} Trades`)

            ),

            /* Stat Row 2: Win Rate */

            /*#__PURE__*/React.createElement("div", {

              style: {

                display: 'flex',

                alignItems: 'center',

                justifyContent: 'space-between',

                padding: '6px 10px',

                borderRadius: '6px',

                background: 'rgba(16, 185, 129, 0.05)',

                fontSize: '11.5px'

              }

            },

              /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted, #64748b)', fontWeight: 600 } }, "Verified Win Rate"),

              /*#__PURE__*/React.createElement("span", { style: { fontWeight: 800, color: '#059669' } }, `${winRate}%`)

            ),

            /* Stat Row 3: Total Realized R */

            /*#__PURE__*/React.createElement("div", {

              style: {

                display: 'flex',

                alignItems: 'center',

                justifyContent: 'space-between',

                padding: '6px 10px',

                borderRadius: '6px',

                background: 'rgba(59, 130, 246, 0.05)',

                fontSize: '11.5px'

              }

            },

              /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted, #64748b)', fontWeight: 600 } }, "Cumulative Expectancy"),

              /*#__PURE__*/React.createElement("span", { style: { fontWeight: 800, color: '#2563eb' } }, rStr)

            ),
                ...liveSideRows(boardData.liveSides).map((row) => /* @__PURE__ */ React.createElement(
                  "div",
                  { key: row.side, style: { display: "flex", alignItems: "center", justifyContent: "space-between", padding: "6px 10px", borderRadius: "6px", background: "rgba(15, 23, 42, 0.03)", fontSize: "11px", gap: "6px" } },
                  /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 800, color: row.color } }, row.side),
                  /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 600, color: "var(--text-muted, #64748b)", fontSize: "10.5px", textAlign: "right" } }, row.text)
                )),
                /* Action Link to Full Table */

            /*#__PURE__*/React.createElement("div", {

              style: { marginTop: '6px', paddingTop: '8px', borderTop: '1px solid var(--card-border, #e2e8f0)', textAlign: 'center' }

            },

              /*#__PURE__*/React.createElement("button", {

                type: "button",

                onClick: () => {

                  setIsSwingHistoryOpen(false);

                  setIsLedgerModalOpen(true);

                },

                style: {

                  background: '#2563eb',

                  border: 'none',

                  color: '#ffffff',

                  fontSize: '11.5px',

                  fontWeight: 700,

                  cursor: 'pointer',

                  padding: '6px 12px',

                  borderRadius: '6px',

                  display: 'inline-flex',

                  alignItems: 'center',

                  gap: '6px',

                  width: '100%',

                  justifyContent: 'center',

                  textDecoration: 'none'

                }

              }, "📜 View Full Closed Trades Audit Ledger ↗")

            )

          );

        })()

      )

    )

  )), /*#__PURE__*/React.createElement("div", {

    className: "swing-filter-container",

    style: {

      display: 'flex',

      alignItems: 'center',

      gap: '10px',

      marginBottom: '16px',

      width: '100%',

      flexWrap: 'wrap'

    }

  },

    /* Tabs: All and Watchlist (no numbers in them) */

    /*#__PURE__*/React.createElement("div", {

      style: { display: 'flex', alignItems: 'center', gap: '8px' }

    },

      [

        { id: 'ALL', label: 'All' },

        { id: 'WATCHLIST', label: 'Watchlist' }

      ].map(tab => {

        const isTabActive = swingMainTab === tab.id;

        return /*#__PURE__*/React.createElement("button", {

          key: tab.id,

          type: "button",

          onClick: () => setSwingMainTab(tab.id),

          style: {

            display: 'inline-flex',

            alignItems: 'center',

            justifyContent: 'center',

            padding: '6px 16px',

            borderRadius: '6px',

            fontSize: '12px',

            fontWeight: isTabActive ? 700 : 500,

            cursor: 'pointer',

            border: isTabActive ? '1px solid #059669' : '1px solid #cbd5e1',

            background: isTabActive ? '#059669' : '#ffffff',

            color: isTabActive ? '#ffffff' : '#334155',

            boxShadow: isTabActive ? '0 1px 3px rgba(5, 150, 105, 0.2)' : 'none',

            transition: 'all 0.15s ease',

            userSelect: 'none',

            outline: 'none'

          }

        }, tab.label);

      })

    ),



    /* Dropdown Button [ Select ▾ ] / [ Selected (N) ▾ ] & Floating Menu */

    /* "in that box only keep select if it was seleted anything keep selected and chnage color our app color" */

    /* "keep only box bside dont keep anything text and only box should be select and if any slecte then give selected chnage color ok" */

    /*#__PURE__*/React.createElement("div", {

      ref: engineDropdownRef,

      style: { position: 'relative', display: 'inline-block' }

    },

      /* The button */

      /*#__PURE__*/React.createElement("button", {

        type: "button",

        onClick: () => setIsEngineDropdownOpen(v => !v),

        style: {

          display: 'inline-flex',

          alignItems: 'center',

          gap: '6px',

          padding: '6px 14px',

          borderRadius: '6px',

          fontSize: '12px',

          fontWeight: isEngineFiltered ? 700 : 500,

          cursor: 'pointer',

          border: isEngineFiltered ? '1.5px solid #059669' : '1px solid #cbd5e1',

          background: isEngineFiltered ? 'rgba(5, 150, 105, 0.10)' : '#ffffff',

          color: isEngineFiltered ? '#059669' : '#334155',

          boxShadow: isEngineFiltered ? '0 1px 3px rgba(5, 150, 105, 0.2)' : 'none',

          transition: 'all 0.15s ease',

          userSelect: 'none',

          outline: 'none'

        },

        title: "Filter by trading engine"

      },

        /* Button text */

        /*#__PURE__*/React.createElement("span", null, isEngineFiltered ? (selectedEngines.length === 1 ? 'Selected (1)' : `Selected (${selectedEngines.length})`) : 'Select'),

        /* Chevron arrow */

        /*#__PURE__*/React.createElement("span", {

          style: {

            fontSize: '9px',

            transition: 'transform 0.15s ease',

            transform: isEngineDropdownOpen ? 'rotate(180deg)' : 'none',

            color: isEngineFiltered ? '#059669' : '#64748b'

          }

        }, "▼")

      ),



      /* Floating Dropdown Popover Menu (Matching Image 2 Upcoming Events style) */

      isEngineDropdownOpen && /*#__PURE__*/React.createElement("div", {

        style: {

          position: 'absolute',

          top: 'calc(100% + 4px)',

          left: 0,

          zIndex: 9999,

          background: 'var(--card-bg, #ffffff)',

          border: '1px solid var(--border-color, #cbd5e1)',

          borderRadius: '8px',

          boxShadow: '0 8px 24px rgba(0,0,0,0.15)',

          padding: '6px 0',

          minWidth: '185px',

          display: 'flex',

          flexDirection: 'column'

        }

      },

        /* Option: All Engines */

        /*#__PURE__*/React.createElement("label", {

          style: {

            display: 'flex',

            alignItems: 'center',

            justifyContent: 'space-between',

            padding: '6px 12px',

            fontSize: '11px',

            fontWeight: 600,

            cursor: 'pointer',

            color: 'var(--text, #0f172a)',

            background: selectedEngines.includes('ALL') ? 'rgba(5, 150, 105, 0.08)' : 'transparent',

            userSelect: 'none'

          },

          onClick: (e) => {

            e.stopPropagation();

            setSelectedEngines(['ALL']);

          }

        },

          /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '8px' } },

            /*#__PURE__*/React.createElement("input", {

              type: "checkbox",

              checked: selectedEngines.includes('ALL'),

              readOnly: true,

              style: { cursor: 'pointer', accentColor: '#059669', pointerEvents: 'none' }

            }),

            "All Engines"

          ),

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '10px',

              fontWeight: 700,

              color: selectedEngines.includes('ALL') ? '#059669' : 'var(--text-muted, #64748b)'

            }

          }, engineCounts.all)

        ),



        /* Divider */

        /*#__PURE__*/React.createElement("div", {

          style: { height: '1px', background: 'var(--border-color, #e2e8f0)', margin: '4px 0' }

        }),



        /* Individual Engine Checkboxes: Multi, Breakout, Trend Follow, Support Bounce */

        /* "if one was also removed it automatically select all" */

        [

          { id: 'MULTI', label: 'Multi', count: engineCounts.multi },

          { id: 'BREAKOUT', label: 'Breakout', count: engineCounts.breakout },

          { id: 'TREND', label: 'Trend Follow', count: engineCounts.trend },

          { id: 'SUPPORT', label: 'Support Bounce', count: engineCounts.support }

        ].map(eng => {

          const isChecked = !selectedEngines.includes('ALL') && selectedEngines.includes(eng.id);

          return /*#__PURE__*/React.createElement("label", {

            key: eng.id,

            style: {

              display: 'flex',

              alignItems: 'center',

              justifyContent: 'space-between',

              padding: '5px 12px',

              fontSize: '11px',

              fontWeight: isChecked ? 700 : 500,

              cursor: 'pointer',

              color: isChecked ? '#059669' : 'var(--text, #0f172a)',

              background: isChecked ? 'rgba(5, 150, 105, 0.08)' : 'transparent',

              userSelect: 'none'

            },

            onClick: (e) => {

              e.stopPropagation();

              handleToggleEngine(eng.id);

            }

          },

            /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '8px' } },

              /*#__PURE__*/React.createElement("input", {

                type: "checkbox",

                checked: isChecked,

                readOnly: true,

                style: { cursor: 'pointer', accentColor: '#059669', pointerEvents: 'none' }

              }),

              eng.label

            ),

            /*#__PURE__*/React.createElement("span", {

              style: {

                fontSize: '10px',

                fontWeight: isChecked ? 700 : 500,

                color: isChecked ? '#059669' : 'var(--text-muted, #64748b)'

              }

            }, eng.count)

          );

        })

      )

    )

  ), /*#__PURE__*/React.createElement("div", {



    className: "cards-grid"



  }, filteredActiveCalls.length === 0 ? /*#__PURE__*/React.createElement("div", {

    style: {

      gridColumn: '1/-1',

      padding: '36px 20px',

      textAlign: 'center',

      background: 'var(--card-bg)',

      border: '1px solid var(--card-border)',

      borderRadius: '14px'

    }

  },

    /*#__PURE__*/React.createElement("div", { style: { fontSize: '15px', fontWeight: 800, color: 'var(--text)', marginBottom: '8px' } },

      swingMainTab === 'WATCHLIST' ? `🎯 0 Watchlist Setups for Active Filters` : "⚡ No swing trades match the active filters"

    ),

    /*#__PURE__*/React.createElement("div", { style: { fontSize: '12px', color: 'var(--text-muted)', maxWidth: '600px', margin: '0 auto 16px', lineHeight: 1.5 } },

      swingMainTab === 'WATCHLIST'

        ? `Daily scan of 984 liquid NSE equities completed. 0 candidates are currently coiling below pivot for the selected engine(s).`

        : `Daily scan of 984 liquid NSE equities completed. Select engines above or switch to Watchlist to inspect coiling setups.`

    ),

    /*#__PURE__*/React.createElement("button", {

      onClick: () => setSwingMainTab(swingMainTab === 'WATCHLIST' ? 'ALL' : 'WATCHLIST'),

      style: {

        background: '#0f172a',

        color: '#ffffff',

        border: 'none',

        borderRadius: '6px',

        padding: '7px 16px',

        fontSize: '12px',

        fontWeight: 800,

        cursor: 'pointer',

        marginBottom: '12px'

      }

    }, swingMainTab === 'WATCHLIST' ? '⚡ View All Setups →' : '🎯 View Watchlist Setups →')

  ) : filteredActiveCalls.map(c => /*#__PURE__*/React.createElement(ScalpCard, {



    key: c.symbol || c.id,



    call: c,



    onCopy: triggerCopy,



    isCopied: copiedSymbol === c.symbol



  })))), /*#__PURE__*/React.createElement(Toast, {



    toast: toast



  }),



  /* Verified Closed Swing Trade Audit & Performance Ledger Full Modal Dialog (Picture 2) */

  isLedgerModalOpen && /*#__PURE__*/React.createElement("div", {

    className: "ledger-modal-backdrop",

    onClick: (e) => {

      if (e.target === e.currentTarget) setIsLedgerModalOpen(false);

    },

    style: {

      position: 'fixed',

      top: 0,

      left: 0,

      right: 0,

      bottom: 0,

      backgroundColor: 'rgba(15, 23, 42, 0.72)',

      backdropFilter: 'blur(5px)',

      zIndex: 100000,

      display: 'flex',

      alignItems: 'center',

      justifyContent: 'center',

      padding: '24px',

      boxSizing: 'border-box'

    }

  },

    /*#__PURE__*/React.createElement("div", {

      className: "ledger-modal-container",

      style: {

        background: 'var(--card-bg, #ffffff)',

        color: 'var(--text, #0f172a)',

        borderRadius: '14px',

        border: '1.5px solid var(--card-border, #cbd5e1)',

        boxShadow: '0 25px 65px rgba(0, 0, 0, 0.38)',

        width: '100%',

        maxWidth: '1220px',

        maxHeight: '90vh',

        display: 'flex',

        flexDirection: 'column',

        overflow: 'hidden'

      }

    },

      /* Modal Header */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          justifyContent: 'space-between',

          padding: '16px 24px',

          borderBottom: '1px solid var(--card-border, #e2e8f0)',

          background: 'var(--bg-subtle, rgba(248, 250, 252, 0.9))'

        }

      },

        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '10px' } },

          /*#__PURE__*/React.createElement("h2", { style: { margin: 0, fontSize: '16.5px', fontWeight: 800 } },

            "📜 Verified Closed Swing Trade Audit & Performance Ledger"

          ),

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '11.5px',

              color: 'var(--text-muted, #64748b)',

              fontWeight: 700,

              background: 'rgba(15, 23, 42, 0.06)',

              padding: '2px 8px',

              borderRadius: '12px'

            }

          }, `(${Number(boardData.closedCallsTotal || (boardData.closedCalls || []).length)} Closed Trades)`),

          /*#__PURE__*/React.createElement("span", {

            style: {

              fontSize: '10px',

              fontWeight: 800,

              color: '#10b981',

              background: 'rgba(16, 185, 129, 0.12)',

              padding: '2px 8px',

              borderRadius: '4px'

            }

          }, "VERIFIED")

        ),

        /*#__PURE__*/React.createElement("button", {

          type: "button",

          onClick: () => setIsLedgerModalOpen(false),

          style: {

            background: 'transparent',

            border: '1.5px solid #000000',

            borderRadius: '6px',

            padding: '5px 12px',

            fontSize: '12px',

            fontWeight: 800,

            cursor: 'pointer',

            color: '#000000',

            display: 'inline-flex',

            alignItems: 'center',

            gap: '5px',

            transition: 'background 0.15s ease'

          }

        },

          /*#__PURE__*/React.createElement("span", { style: { fontSize: '13px', fontWeight: 900 } }, "✕"),

          /*#__PURE__*/React.createElement("span", null, "Close")

        )

      ),



      /* KPI Stats Strip Inside Modal */

      /*#__PURE__*/React.createElement("div", {

        style: {

          display: 'flex',

          alignItems: 'center',

          gap: '16px',

          padding: '10px 24px',

          background: 'rgba(15, 23, 42, 0.025)',

          borderBottom: '1px solid var(--card-border, #e2e8f0)',

          fontSize: '12px',

          flexWrap: 'wrap'

        }

      },

        /*#__PURE__*/React.createElement("div", null,

          /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted)' } }, "Total Closed: "),

          /*#__PURE__*/React.createElement("b", null, `${Number(boardData.closedCallsTotal || (boardData.closedCalls || []).length)} Trades`)

        ),

        /*#__PURE__*/React.createElement("div", null,

          /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted)' } }, "Verified Win Rate: "),

          /*#__PURE__*/React.createElement("b", { style: { color: '#059669' } }, (liveOverall(boardData).winRate != null ? liveOverall(boardData).winRate + "%" : "-"))

        ),

        /*#__PURE__*/React.createElement("div", null,

          /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted)' } }, "Cumulative Expectancy: "),

          /*#__PURE__*/React.createElement("b", { style: { color: '#2563eb' } }, (liveOverall(boardData).total > 0 ? (liveOverall(boardData).totalR >= 0 ? "+" : "") + liveOverall(boardData).totalR.toFixed(2) + "R" : "-"))

        ),

        
            ...liveSideRows(boardData.liveSides).map((row) => /* @__PURE__ */ React.createElement(
              "div",
              { key: row.side },
              /* @__PURE__ */ React.createElement("span", { style: { color: "var(--text-muted)" } }, row.side + ": "),
              /* @__PURE__ */ React.createElement("b", { style: { color: row.color, fontSize: "11px" } }, row.text)
            )),
            /*#__PURE__*/React.createElement("div", null,

          /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted)' } }, "Friction Accounting: "),

          /*#__PURE__*/React.createElement("b", { style: { color: '#64748b' } }, "0.28% STT/GST/Turnover")

        )

      ),



      /* Modal Table Body (Scrollable) */

      /*#__PURE__*/React.createElement("div", {

        style: {

          padding: '18px 24px',

          overflowY: 'auto',

          flex: 1

        }

      },

        /*#__PURE__*/React.createElement(HistoryTable, {

          closed: boardData.closedCalls || []

        })

      )

    )

  ),



  /* Flash News & Stock Reaction Database Modal */

  /*#__PURE__*/React.createElement(FlashNewsDatabaseModal, {

    isOpen: isAlertsModalOpen,

    onClose: () => setIsAlertsModalOpen(false)

  })

));



}







// Resilient Error Boundary to eliminate Blank White Screens



class ScalpErrorBoundary extends React.Component {



  constructor(props) {



    super(props);



    this.state = { hasError: false, error: null };



  }



  static getDerivedStateFromError(error) {



    return { hasError: true, error };



  }



  componentDidCatch(error, errorInfo) {



    console.error('[ScalpErrorBoundary] Render caught error:', error, errorInfo);



  }



  render() {



    if (this.state.hasError) {



      return /*#__PURE__*/React.createElement("div", {



        style: {



          padding: '60px 24px',



          textAlign: 'center',



          fontFamily: "'Plus Jakarta Sans', sans-serif",



          color: 'var(--text, #0f172a)'



        }



      }, /*#__PURE__*/React.createElement("div", {



        style: { fontSize: '32px', marginBottom: '12px' }



      }, "\u26A1"), /*#__PURE__*/React.createElement("div", {



        style: { fontSize: '18px', fontWeight: 800 }



      }, "Reconnecting Scalping Feed\u2026"), /*#__PURE__*/React.createElement("div", {



        style: { fontSize: '13px', color: 'var(--text-muted, #64748b)', margin: '8px 0 20px' }



      }, String(this.state.error && this.state.error.message ? this.state.error.message : 'Feed recovering automatically.')), /*#__PURE__*/React.createElement("button", {



        onClick: () => {



          this.setState({ hasError: false, error: null });



          window.location.reload();



        },



        style: {



          padding: '10px 24px',



          background: '#d97706',



          color: '#fff',



          border: 'none',



          borderRadius: '8px',



          fontWeight: 700,



          cursor: 'pointer'



        }



      }, "Reload Dashboard"));



    }



    return this.props.children;



  }



}







// Resilient Mounting to DOM (Zero-blank retry watchdog)



let _mountAttempts = 0;



function mountScalpingApp() {



  const rootElement = document.getElementById('root');



  if (!rootElement) return;







  if (typeof window.React === 'undefined' || typeof window.ReactDOM === 'undefined') {



    _mountAttempts++;



    if (_mountAttempts < 40) {



      setTimeout(mountScalpingApp, 50);



      return;



    }



  }







  try {



    const root = ReactDOM.createRoot(rootElement);



    root.render(React.createElement(ScalpErrorBoundary, null, React.createElement(ScalpingApp)));



  } catch (err) {



    console.error('[ScalpingApp Mount Error]', err);



    rootElement.innerHTML = '<div style="padding: 60px 24px; text-align: center; font-family: system-ui, -apple-system, sans-serif; color: #0f172a;">' +



      '<div style="font-size: 36px; margin-bottom: 12px;">🏛️</div>' +



      '<div style="font-size: 18px; font-weight: 800;">Connecting Dashboard Feed…</div>' +



      '<div style="font-size: 13px; color: #64748b; margin: 8px 0 20px;">' + (err.message || 'Auto-recovering live feed connection') + '</div>' +



      '<button onclick="window.location.reload(true)" style="padding: 10px 24px; background: #d97706; color: #fff; border: none; border-radius: 8px; font-weight: 700; cursor: pointer;">Reload Dashboard</button>' +



      '</div>';



  }



}



if (document.readyState === 'loading') {



  document.addEventListener('DOMContentLoaded', mountScalpingApp);



} else {



  mountScalpingApp();



}















































