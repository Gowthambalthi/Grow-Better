'use strict';

/**
 * common/news/index.js
 *
 * UNIFIED MASTER NEWS PIPELINE FOR OPENALGO
 * Groups every news service, harvester, parser, and alerter in one folder:
 * - flash: Exchange filings (NSE/BSE) at seconds-level cadence
 * - wire: Fast wire poller (CNBC, ET, NDTV, Google RSS) with financial numbers
 * - ingestion: Ultra-fast parallel multi-exchange live news ingestion
 * - financials: Multi-metric financial comparison engine (Old vs New / YoY / QoQ)
 * - catalyst: Pre-market catalyst prediction and 5-candle pre-run verification
 * - alerter: 2-burst Telegram catalyst alerter
 * - store: Core news normalization, deduplication, and symbol tagging
 * - signals: Aggregated trading signals and lean probability models
 * - moves: Post-news actual price reaction tracker
 * - reaction: Event study statistical measurement engine
 * - google: Fast breaking Google News harvester
 * - watchlist: Pre-market tomorrow catalyst watchlist
 * - keyIdea: High-conviction news catalyst caller
 * - exclusion: Filing exclusion filters (prevents routine noise)
 * - capture: Filing capture and tape arming
 * - clean: Clean disclosure subject normalizer
 * - lean: Verified lean filter
 */

module.exports = {
  flash: require('./flashNews'),
  wire: require('./fastWire'),
  ingestion: require('./newsIngestion'),
  financials: require('./financialComparison'),
  catalyst: require('./preMarketCatalysts'),
  alerter: require('./catalystAlerter'),
  store: require('./newsStore'),
  signals: require('./newsSignals'),
  moves: require('./newsMoves'),
  reaction: require('./newsReaction'),
  google: require('./fastGoogleNews'),
  watchlist: require('./tomorrowWatchlist'),
  keyIdea: require('./keyIdeaCalls'),
  exclusion: require('./filingExclusion'),
  capture: require('./filingCapture'),
  clean: require('./cleanSubject'),
  lean: require('./leanVerified'),
  learner: require('./historicalReactionLearner')
};
