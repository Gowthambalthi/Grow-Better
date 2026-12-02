/**
 * common/news/cleanSubject.js
 *
 * Professional Subject & Rationale Extractor for NSE Corporate Announcements.
 * Cleans regulatory boilerplate, removes prefixes, extracts quoted event clauses,
 * and produces crystal-clear, specific corporate headlines and microstructure theses.
 */

'use strict';

function cleanSubject(title, description, symbol, materiality) {
  let rawTitle = String(title || '').trim();
  let rawDesc = String(description || '').trim();

  // 1. Extract pipe metadata if present: e.g. "|SUBJECT: ..."
  let subjectTag = '';
  const pipeMatch = (rawDesc + ' ' + rawTitle).match(/\|SUBJECT:\s*([^|]+)/i);
  if (pipeMatch) {
    subjectTag = pipeMatch[1].trim();
  }

  // Strip pipe metadata
  let t = rawTitle.replace(/\|SUBJECT:.*$/i, '').replace(/\|.*$/i, '').trim();
  let d = rawDesc.replace(/\|SUBJECT:.*$/i, '').replace(/\|.*$/i, '').trim();

  // In NSE RSS, title is frequently only the company name (e.g. "Atul Limited")
  // while description contains the actual event details. Prefer description if substantive.
  let s = (d && d.length > 10 && !/^\s*http/i.test(d)) ? d : t;
  if (!s || s.length === 0) s = t || materiality || 'Corporate Announcement';

  // Normalize whitespace & underscores
  s = s.replace(/_/g, ' ').replace(/\s+/g, ' ').trim();

  // 2. Strip standard company announcement boilerplate prefixes
  // (handles any company name format with parens, dots, ampersands, Ltd/Limited, BSE/NSE)
  s = s.replace(/^.*?(?:has\s+informed|Ltdhas\s+informed|hereby\s+informs|submitted\s+to)\s*(?:the\s+Exchange|BSE|NSE)\s*(?:about|regarding|that)?\s*[:\-]?\s*/i, '');
  s = s.replace(/^We (?:hereby )?(?:enclose|submit|inform|intimate) (?:herewith )?.*?(?:regarding|that)\s*[:\-]?\s*/i, '');
  s = s.replace(/^Pursuant to Regulation \d+.*?we (?:hereby )?.*?(?:that|in respect of)\s*[:\-]?\s*/i, '');
  s = s.replace(/^Please refer (?:the )?enclosed (?:intimation|document)\s*[:\-]?\s*/i, '');
  s = s.replace(/^General Updates\s*[:\-]\s*/i, '');

  // Clean Board Meeting intimations for results
  s = s.replace(/^(?:that\s+)?the\s+meeting\s+of\s+(?:the\s+)?Board\s+of\s+Directors.*?is\s+scheduled\s+on\s+([0-9/\-]+).*?(?:inter\s+alia,?\s*)?(?:to\s+consider\s+and\s+approve)?\s*/i, 'Board Meeting on $1: ');
  s = s.replace(/Board Meeting on ([0-9/\-]+):\s*,?\s*(?:inter\s+alia,?\s*)?(?:to\s+consider\s+and\s+approve\s*)?(?:1\)?\s*)?(?:the\s+)?un-?audited\s+financial\s+results.*?(?:quarter|half-?year|ended).*?(?:September|30\.09|30\/09|sept).*?2026/i, 'Board Meeting on $1 to Consider Q2 FY27 Unaudited Results');

  // 3. Extract quoted inner text if meaningful (e.g. titled "Performance update Q2FY27")
  const qm = s.match(/["'“]([^"'”]{8,140})["'”]/);
  if (qm && qm[1]) {
    const inner = qm[1].trim();
    if (!/^(the|a|an|yes|no)$/i.test(inner)) {
      if (/^Intimation regarding/i.test(s) || s.length > inner.length + 20) {
        s = inner;
      }
    }
  }

  // 4. Strip boilerplate dates and regulatory suffixes
  s = s.replace(/\s*\(DIN\s*\d+\)/gi, '');
  s = s.replace(/\s*w\.e\.f\.?\s+[A-Za-z0-9\s,]+$/i, '');
  s = s.replace(/\s*held on [A-Za-z0-9\s,]+$/i, '');
  s = s.replace(/dated\s+[A-Za-z0-9\s,]+?(?=\s+for|\s+on|\s+regarding|$)/gi, '');
  s = s.replace(/\s+/g, ' ').trim();

  // 5. Special high-precision domain normalizations
  if (/Delayed\/Non-submission of Financial Results/i.test(s) || /Delayed\/Non-submission/i.test(subjectTag) || /delayed\/non/i.test(s)) {
    s = 'Delayed / Non-submission of Financial Results';
  } else if (/Newspaper Publication/i.test(s) || /Newspapers Publication/i.test(s) || /copy of newspaper/i.test(s) || /paper cutting/i.test(s) || /newspaper advert/i.test(s) || /advertisement.*newspaper/i.test(s) || /publication of newspaper/i.test(s)) {
    s = 'Newspaper Publication of Financial Results (Reg. 47)';
  } else if (/Press Release.*?Financial Results/i.test(s) || /press release.*?Financial Results/i.test(d)) {
    s = (/Q2|half.?year|September 30|30th September/i.test(s + ' ' + d))
      ? 'Q2 FY27 Financial Results (Press Release)'
      : 'Quarterly Financial Results (Press Release)';
  } else if (/financial results for the period ended/i.test(s) || /Unaudited Financial Results/i.test(s)) {
    s = (/Q2|half.?year|September 30|30th September/i.test(s + ' ' + d))
      ? 'Q2 FY27 Unaudited Financial Results'
      : 'Quarterly Financial Results';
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
  } else if (/Timely payment of interest.*?Non-Convertible Debentures/i.test(s) || /Payment of Interest and Principal/i.test(s) || /Secured Redeemable Non-Convertible Debentures/i.test(s)) {
    s = 'NCD Interest & Principal Repayment (Reg 57)';
  } else if (/Statement of deviation\(s\)/i.test(s) || /under Reg\. 32/i.test(s)) {
    s = 'Statement of Deviation(s) (Reg. 32 Compliance)';
  } else if (/Intimation of cyber security incident/i.test(s)) {
    s = 'Cyber Security Incident Intimation';
  } else if (/Schedule of (?:meet|Analysts)/i.test(s) || /Con\.? Call Updates/i.test(subjectTag)) {
    s = 'Analyst / Institutional Investor Meet';
  } else if (/Transcript.*?(?:conference|earnings|analyst|concall)|audio\s+recording.*?(?:conference|earnings|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(s)) {
    s = 'Earnings Conference Call Transcript';
  } else if (/disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition\s+of\s+shares|sebi\s*\(\s*sast\s*\)/i.test(s)) {
    s = 'SEBI SAST / Shareholding Disclosure (Reg. 29)';
  } else if (/^Outcome of Board Meeting/i.test(s)) {
    s = 'Outcome of Board Meeting';
  }

  // 6. Clean remaining quotes and punctuation
  s = s.replace(/^['":\-\s]+/, '').replace(/['":\-\s]+$/, '').trim();

  // If too short, use subjectTag or materiality fallback
  if (s.length < 5) {
    if (subjectTag && subjectTag.length >= 4) s = subjectTag;
    else s = materiality ? `${materiality} Announcement` : 'Corporate Announcement';
  }

  return s.charAt(0).toUpperCase() + s.slice(1);
}

function cleanRationale(rationale, bias, materiality, headline, movePct = 0, move1mPct = 0) {
  // 1. Preserve rich microstructure playback theses already emitted by preMarketCatalysts:
  // (Priced-in exhaustion, Tape rejecting catalyst, Fresh unpriced breakout, Pre-move window, Gap down)
  if (rationale && (
    rationale.includes('Priced-in exhaustion') ||
    rationale.includes('Tape rejecting catalyst') ||
    rationale.includes('Fresh unpriced breakout') ||
    rationale.includes('Pre-move window') ||
    rationale.includes('gapped down')
  )) {
    return rationale;
  }

  const sub = String(headline || '').toLowerCase();
  const mat = String(materiality || '').toUpperCase();

  // 2. High-priority negative conditions
  if (sub.includes('delayed') || sub.includes('non-submission') || sub.includes('delay')) {
    return 'Delayed / non-submission of financial results indicates regulatory or accounting distress · Fade or avoid';
  }
  if (sub.includes('cyber security')) {
    return 'Cyber security incident reported · High risk of operational disruption and negative sentiment';
  }
  if (sub.includes('resignation') || sub.includes('cessation')) {
    return 'Key management resignation · Creates governance uncertainty and downside drift bias';
  }
  if (sub.includes('insolvency') || sub.includes('nclt') || sub.includes('penalty')) {
    return 'Regulatory / insolvency risk · High risk of severe selling pressure';
  }

  // 2B. Routine regulatory filings & scheduling notices (Checked BEFORE results so they are never hijacked!)
  if (sub.includes('newspaper publication') || sub.includes('reg. 47') || sub.includes('reg 47') || sub.includes('copy of newspaper') || sub.includes('paper cutting')) {
    return 'Regulation 47 newspaper publication of previously declared results · Routine administrative reprint; historical results already priced in; pure compliance';
  }
  if (sub.includes('board meeting on') || sub.includes('board meeting to consider') || sub.includes('board meeting scheduled') || sub.includes('intimation of board meeting') || sub.includes('meeting of the board')) {
    return 'Administrative scheduling notice under Regulation 29 (board meeting to consider results) · No financial results disclosed yet; zero trading edge';
  }
  if (sub.includes('transcript') || sub.includes('audio recording') || sub.includes('concall')) {
    return 'Earnings conference call transcript / recording of previously declared results · Historical commentary; zero fresh directional edge';
  }
  if (sub.includes('regulation 29') || sub.includes('reg 29') || sub.includes('sast') || sub.includes('substantial acquisition of shares') || sub.includes('regulation 7') || sub.includes('regulation 10')) {
    return 'Administrative shareholding / promoter disclosure under SEBI SAST / PIT regulations · Routine statutory compliance; not an acquisition or takeover';
  }

  // 3. High-priority positive corporate actions
  if (sub.includes('buyback') || sub.includes('buy-back')) {
    return 'Board approved share buyback · Strong price support & promoter confidence';
  }
  if (sub.includes('acquisition') || sub.includes('merger') || sub.includes('takeover')) {
    return 'Strategic acquisition / expansion · Growth catalyst; watch 1m continuation';
  }
  if (sub.includes('order') || sub.includes('contract') || sub.includes('awarded') || sub.includes('bagging')) {
    return 'Commercial order win / contract award · Strong revenue visibility and momentum';
  }
  if (sub.includes('dividend') || sub.includes('bonus')) {
    return 'Shareholder return (dividend/bonus) · Moderate bullish cashflow catalyst';
  }
  if (sub.includes('appointment')) {
    return 'Key leadership / C-suite appointment · Positive governance & strategic momentum';
  }
  if (sub.includes('financial result') || sub.includes('q2') || mat === 'RESULTS') {
    if (move1mPct <= -0.25) {
      return `Tape rejecting results: 1m velocity dumping (${move1mPct.toFixed(2)}%). Street consensus missed; fade bounce.`;
    } else if (move1mPct >= 0.25) {
      return `Fresh results breakout: 1m tape surging (+${move1mPct.toFixed(2)}%). High momentum scalp candidate.`;
    }
    return 'Q2 financial results filing · Pre-move window; watch for 1m volume breakout above VWAP';
  }

  // 4. Regulatory compliance / Routine disclosures
  if (sub.includes('newspaper publication') || sub.includes('reg. 47') || sub.includes('reg 47') || sub.includes('copy of newspaper')) {
    return 'Regulation 47 newspaper publication of previously declared results · Routine administrative publication; no fresh earnings surprise';
  }
  if (sub.includes('deviation') || sub.includes('reg. 32') || sub.includes('reg 32')) {
    return 'No deviations reported under Reg 32 · Routine regulatory compliance filing';
  }
  if (sub.includes('debenture') || sub.includes('reg 57') || sub.includes('reg. 57') || sub.includes('interest')) {
    return 'Timely debt / debenture interest service · Credit positive administrative update';
  }
  if (sub.includes('esop') || sub.includes('allotment')) {
    return 'ESOP share allotment · Routine corporate equity issuance';
  }
  if (sub.includes('analyst') || sub.includes('meet') || sub.includes('con. call')) {
    return 'Institutional analyst meet / conference call update';
  }
  if (sub.includes('board meeting')) {
    return 'Outcome of board meeting · Check filing details for key corporate resolutions';
  }

  return 'Corporate filing · Pre-move window; wait for directional 1m volume confirmation';
}

module.exports = {
  cleanSubject,
  cleanRationale
};
