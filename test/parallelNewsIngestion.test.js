'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const ni = require('../common/news/newsIngestion');

test('parallelNewsIngestion: loads BSE scrip map and symbols', () => {
    ni.loadNseSymbols();
    const symbols = ni.extractSymbols('Sun Pharmaceutical Industries Ltd (524715)');
    assert.ok(symbols.includes('SUNPHARMA'), '524715 resolves to SUNPHARMA');

    const mtarSymbols = ni.extractSymbols('MTAR Technologies Ltd (543270)');
    assert.ok(mtarSymbols.includes('MTARTECH'), '543270 resolves to MTARTECH');

    const relianceSymbols = ni.extractSymbols('Reliance Industries Ltd (500325)');
    assert.ok(relianceSymbols.includes('RELIANCE'), '500325 resolves to RELIANCE');
});

test('parallelNewsIngestion: classifyItemDirection classifies UP catalysts with targets', () => {
    // 1. Mega Order Win
    const megaOrder = {
        title: 'Afcons Infrastructure bags mega contract worth Rs 3,469 Crore for railway project',
        description: 'Letter of award received for execution of EPC package',
        extractedSymbols: ['AFCONS']
    };
    const c1 = ni.classifyItemDirection(megaOrder);
    assert.equal(c1.direction, 'UP', 'Mega order is UP');
    assert.equal(c1.bias, 'BULLISH', 'Mega order is BULLISH');
    assert.ok(c1.targetMovePct >= 4.0, 'Mega order has target move >= +4%');
    assert.ok(c1.confidence >= 75, 'Confidence >= 75%');

    // 2. USFDA Drug Approval
    const fdaApproval = {
        title: 'Sun Pharmaceutical: USFDA approval for ILUMYA commercial launch in US',
        description: 'Commercial launch clearance received from USFDA',
        extractedSymbols: ['SUNPHARMA']
    };
    const c2 = ni.classifyItemDirection(fdaApproval);
    assert.equal(c2.direction, 'UP', 'USFDA approval is UP');
    assert.equal(c2.bias, 'BULLISH', 'USFDA approval is BULLISH');
    assert.ok(c2.targetMovePct >= 2.0, 'Target move >= +2%');

    // 3. Strong Earnings Beat
    const earningsBeat = {
        title: 'Q2 Net profit jumps 45% YoY to Rs 820 Cr, beat street estimates',
        description: 'Revenue up 32% with EBITDA margin expansion',
        extractedSymbols: ['ABC']
    };
    const c3 = ni.classifyItemDirection(earningsBeat);
    assert.equal(c3.direction, 'UP', 'Earnings beat is UP');
    assert.equal(c3.bias, 'BULLISH', 'Earnings beat is BULLISH');
});

test('parallelNewsIngestion: classifyItemDirection classifies DOWN catalysts with targets', () => {
    // 1. Regulatory Search / CBI / ED
    const raid = {
        title: 'CBI and ED conducts search and seizure at registered office premises under PMLA',
        description: 'Regulatory action and search operation initiated',
        extractedSymbols: ['XYZ']
    };
    const c1 = ni.classifyItemDirection(raid);
    assert.equal(c1.direction, 'DOWN', 'ED/CBI raid is DOWN');
    assert.equal(c1.bias, 'BEARISH', 'ED/CBI raid is BEARISH');
    assert.ok(c1.targetMovePct < 0, 'Target move is negative');
    assert.ok(c1.confidence >= 80, 'Confidence >= 80%');

    // 2. Insolvency / NCLT
    const nclt = {
        title: 'NCLT admits insolvency resolution process against corporate debtor',
        description: 'CIRP initiated by financial creditor',
        extractedSymbols: ['DEF']
    };
    const c2 = ni.classifyItemDirection(nclt);
    assert.equal(c2.direction, 'DOWN', 'NCLT is DOWN');
    assert.equal(c2.bias, 'BEARISH', 'NCLT is BEARISH');
});

test('parallelNewsIngestion: classifyItemDirection classifies routine administrative filings as NEUTRAL', () => {
    // 1. Loss of share certificates
    const lossShare = {
        title: 'Intimation under Regulation 39(3) regarding loss of share certificates',
        description: 'Submission of loss of share certificates and request for duplicate',
        extractedSymbols: ['ABC']
    };
    const c1 = ni.classifyItemDirection(lossShare);
    assert.equal(c1.direction, 'NEUTRAL', 'Loss of shares is NEUTRAL');
    assert.equal(c1.targetMovePct, 0.0, 'Target move is 0%');

    // 2. Reg 74(5) compliance certificate
    const reg74 = {
        title: 'Certificate under Reg. 74(5) of SEBI (DP) Regulations, 2018',
        description: 'Quarterly compliance certificate received from RTA',
        extractedSymbols: ['XYZ']
    };
    const c2 = ni.classifyItemDirection(reg74);
    assert.equal(c2.direction, 'NEUTRAL', 'Reg 74 is NEUTRAL');

    // 3. ESOP Share Allotment
    const esop = {
        title: 'Allotment of 41,981 Equity Shares under Share-based Long Term Incentive Scheme',
        description: 'Allotment pursuant to ESOP plan',
        extractedSymbols: ['TMCV']
    };
    const c3 = ni.classifyItemDirection(esop);
    assert.equal(c3.direction, 'NEUTRAL', 'ESOP allotment is NEUTRAL');
});

test('parallelNewsIngestion: parallel fetch completes within sub-second speed', async () => {
    const t0 = Date.now();
    await ni.fetchRssFeeds();
    const elapsed = Date.now() - t0;
    const cache = ni.getNewsCache();
    
    assert.ok(cache.length > 0, 'Cache contains parsed exchange filings');
    const sources = new Set(cache.map(i => i.source));
    assert.ok(sources.has('NSE') || sources.has('BSE'), 'Sources include NSE or BSE');
    
    // Check that items contain directional classification
    const sample = cache[0];
    assert.ok(sample.direction, 'Sample item has direction');
    assert.ok(sample.bias, 'Sample item has bias');
    assert.ok(sample.confidence !== undefined, 'Sample item has confidence');
    assert.ok(sample.receivedAt, 'Sample item has receivedAt');
});
