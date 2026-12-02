import re

with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    txt = f.read()

# 1. Update tab array:
# ["screener","momentum","topMovers","heatmap","rotation","fii-dii","global"]
old_tabs = 'const s=["screener","momentum","topMovers","heatmap","rotation","fii-dii","global"]'
new_tabs = 'const s=["screener","momentum","topMovers","heatmap","rotation","fii-dii","global","backtest"]'
assert old_tabs in txt, "old_tabs not found"
txt = txt.replace(old_tabs, new_tabs, 1)

# 2. Add tab button
# r&&e.jsxs("button",{onClick:()=>J("global"),className:`px-3 sm:px-5 py-2.5 font-medium text-sm transition-colors relative whitespace-nowrap ${b==="global"?"text-accent":"text-slate-400 hover:text-white"}`,children:["Global",b==="global"&&e.jsx("div",{className:"absolute bottom-0 left-0 w-full h-0.5 bg-accent"})]})
old_btn = 'children:["Global",b==="global"&&e.jsx("div",{className:"absolute bottom-0 left-0 w-full h-0.5 bg-accent"})]})'
new_btn = 'children:["Global",b==="global"&&e.jsx("div",{className:"absolute bottom-0 left-0 w-full h-0.5 bg-accent"})]})' + \
    ',e.jsxs("button",{onClick:()=>J("backtest"),className:`px-3 sm:px-5 py-2.5 font-medium text-sm transition-colors relative whitespace-nowrap ${b==="backtest"?"text-emerald-400 font-bold border-b-2 border-emerald-400":"text-slate-400 hover:text-white"}`,children:["⚡ Institutional Backtests",b==="backtest"&&e.jsx("div",{className:"absolute bottom-0 left-0 w-full h-0.5 bg-emerald-400"})]})'

assert old_btn in txt, "old_btn not found"
txt = txt.replace(old_btn, new_btn, 1)

# 3. Add conditional render
# b==="fii-dii"?e.jsx(Ws,{}):b==="global"?e.jsx(Ys,{}):b==="rotation"?e.jsx(Rs,{onDataDate:oe,isGuest:n}):e.jsxs(e.Fragment,{children:
old_render = 'b==="fii-dii"?e.jsx(Ws,{}):'
new_render = 'b==="backtest"?e.jsx(BacktestPanel,{}):b==="fii-dii"?e.jsx(Ws,{}):'
assert old_render in txt, "old_render not found"
txt = txt.replace(old_render, new_render, 1)

# 4. Insert BacktestPanel definition right before Ga=
backtest_panel_code = """
const BacktestPanel = () => {
    const [summary, setSummary] = i.useState(null);
    const [selectedComp, setSelectedComp] = i.useState("component_near_52w_high");
    const [detail, setDetail] = i.useState(null);
    const [loading, setLoading] = i.useState(!0);

    i.useEffect(() => {
        I.get("/backtests/market-pulse")
            .then(res => {
                if (res.data?.components) {
                    setSummary(res.data.components);
                }
            })
            .catch(err => console.error(err))
            .finally(() => setLoading(!1));
    }, []);

    i.useEffect(() => {
        if (!selectedComp) return;
        I.get(`/backtests/market-pulse/${selectedComp}`)
            .then(res => {
                if (res.data?.data) {
                    setDetail(res.data.data);
                }
            })
            .catch(err => console.error(err));
    }, [selectedComp]);

    if (loading) {
        return e.jsxs("div", {
            className: "text-center py-16",
            children: [
                e.jsx("div", { className: "animate-spin rounded-full h-12 w-12 border-b-2 border-emerald-400 mx-auto" }),
                e.jsx("p", { className: "text-slate-400 mt-4", children: "Connecting to Python Quantitative Engine & Loading Backtests across 1,006 NSE Equities..." })
            ]
        });
    }

    if (!summary) {
        return e.jsx("div", {
            className: "text-center py-16 text-slate-400",
            children: "Unable to load backtest data. Ensure Python backend is running on port 4000."
        });
    }

    const curDetail = detail || (summary[selectedComp] ? { overall: summary[selectedComp], componentName: summary[selectedComp].name } : null);

    return e.jsxs("div", {
        className: "space-y-6",
        children: [
            e.jsxs("div", {
                className: "bg-gradient-to-r from-emerald-950/40 via-slate-900 to-slate-900 p-5 rounded-xl border border-emerald-500/30 flex flex-wrap items-center justify-between gap-4",
                children: [
                    e.jsxs("div", {
                        children: [
                            e.jsxs("div", {
                                className: "flex items-center gap-2 mb-1",
                                children: [
                                    e.jsx("span", { className: "w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse" }),
                                    e.jsx("h2", { className: "text-xl font-bold text-white", children: "Institutional Quantitative Backtest Suite" }),
                                    e.jsx("span", { className: "px-2 py-0.5 rounded text-xs font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40", children: "Live Python Backend" })
                                ]
                            }),
                            e.jsx("p", {
                                className: "text-slate-400 text-sm",
                                children: "Component-by-component statistical backtest on 250 daily sessions across the full 1,006 NSE liquid equity universe. Zerodha 0.28% round-trip friction deducted on all trades."
                            })
                        ]
                    }),
                    e.jsxs("div", {
                        className: "flex items-center gap-3 text-xs text-slate-300",
                        children: [
                            e.jsxs("div", { className: "bg-slate-800/80 px-3 py-1.5 rounded-lg border border-slate-700", children: ["Universe: ", e.jsx("span", { className: "text-emerald-400 font-bold", children: "1,006 Equities" })] }),
                            e.jsxs("div", { className: "bg-slate-800/80 px-3 py-1.5 rounded-lg border border-slate-700", children: ["Split: ", e.jsx("span", { className: "text-emerald-400 font-bold", children: "70% Train / 30% Test" })] }),
                            e.jsxs("div", { className: "bg-slate-800/80 px-3 py-1.5 rounded-lg border border-slate-700", children: ["Friction: ", e.jsx("span", { className: "text-amber-400 font-bold", children: "-0.28%" })] })
                        ]
                    })
                ]
            }),
            e.jsx("div", {
                className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4",
                children: Object.entries(summary).map(([cid, comp]) => {
                    const isSelected = selectedComp === cid;
                    const isHighWin = comp.winRatePct >= 75.0;
                    return e.jsxs("div", {
                        key: cid,
                        onClick: () => setSelectedComp(cid),
                        className: `cursor-pointer p-4 rounded-xl border transition-all ${isSelected ? "bg-emerald-950/20 border-emerald-500 shadow-lg shadow-emerald-950/30 ring-1 ring-emerald-500" : "bg-secondary border-slate-700 hover:border-slate-500"}`,
                        children: [
                            e.jsxs("div", {
                                className: "flex justify-between items-start mb-2",
                                children: [
                                    e.jsx("h3", { className: "text-white font-semibold text-sm line-clamp-1", children: comp.name }),
                                    e.jsxs("span", {
                                        className: `text-xs px-2 py-0.5 rounded font-bold ${isHighWin ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/40" : "bg-blue-500/20 text-blue-400 border border-blue-500/40"}`,
                                        children: [comp.winRatePct.toFixed(1), "% Win"]
                                    })
                                ]
                            }),
                            e.jsxs("div", {
                                className: "space-y-1.5 text-xs text-slate-400 mt-3",
                                children: [
                                    e.jsxs("div", { className: "flex justify-between", children: ["Expectancy E(R):", e.jsxs("span", { className: "text-emerald-400 font-bold", children: [comp.expectancyR > 0 ? "+" : "", comp.expectancyR.toFixed(3), " R"] })] }),
                                    e.jsxs("div", { className: "flex justify-between", children: ["Profit Factor:", e.jsx("span", { className: "text-white font-medium", children: comp.profitFactor > 1000 ? "> 1000" : comp.profitFactor.toFixed(2) })] }),
                                    e.jsxs("div", { className: "flex justify-between", children: ["Sharpe Ratio:", e.jsx("span", { className: "text-white font-medium", children: comp.sharpeRatio.toFixed(2) })] }),
                                    e.jsxs("div", { className: "flex justify-between", children: ["Max Drawdown:", e.jsxs("span", { className: "text-amber-400 font-medium", children: [comp.maxDrawdownR.toFixed(2), " R"] })] })
                                ]
                            })
                        ]
                    });
                })
            }),
            curDetail && e.jsxs("div", {
                className: "bg-secondary rounded-xl border border-slate-700 p-5 space-y-4",
                children: [
                    e.jsxs("div", {
                        className: "flex justify-between items-center border-b border-slate-700/80 pb-3",
                        children: [
                            e.jsxs("div", {
                                children: [
                                    e.jsx("h3", { className: "text-lg font-bold text-white", children: curDetail.componentName }),
                                    e.jsx("p", { className: "text-slate-400 text-xs", children: "Full In-Sample (Train) vs Out-of-Sample (Holdout Test) Comparative Verification" })
                                ]
                            }),
                            curDetail.overall && e.jsxs("div", {
                                className: "text-right text-xs",
                                children: [
                                    e.jsxs("span", { className: "text-slate-400", children: ["95% Wilson CI: ", e.jsxs("span", { className: "text-white font-semibold", children: ["[", curDetail.overall.winRate95WilsonCI[0], "%, ", curDetail.overall.winRate95WilsonCI[1], "%]"] })] }),
                                    e.jsxs("span", { className: "text-slate-400 ml-3", children: ["95% Exp CI: ", e.jsxs("span", { className: "text-emerald-400 font-semibold", children: ["[", curDetail.overall.expectancy95CI[0], "R, ", curDetail.overall.expectancy95CI[1], "R]"] })] })
                                ]
                            })
                        ]
                    }),
                    curDetail.inSampleTrain && curDetail.outOfSampleTest && e.jsxs("div", {
                        className: "grid grid-cols-1 md:grid-cols-3 gap-4",
                        children: [
                            e.jsxs("div", {
                                className: "bg-slate-800/60 p-4 rounded-lg border border-slate-700/60",
                                children: [
                                    e.jsx("div", { className: "text-xs font-semibold text-slate-400 mb-2 uppercase tracking-wide", children: "In-Sample (Train: 70%)" }),
                                    e.jsxs("div", { className: "text-xl font-bold text-white", children: [curDetail.inSampleTrain.winRatePct, "% Win Rate"] }),
                                    e.jsxs("div", { className: "text-xs text-slate-400 mt-2 space-y-1", children: [
                                        e.jsxs("p", { children: ["Trades: ", curDetail.inSampleTrain.totalTrades, " (", curDetail.inSampleTrain.wins, "W / ", curDetail.inSampleTrain.losses, "L)"] }),
                                        e.jsxs("p", { children: ["Expectancy: +", curDetail.inSampleTrain.expectancyR, " R"] }),
                                        e.jsxs("p", { children: ["Profit Factor: ", curDetail.inSampleTrain.profitFactor] })
                                    ]})
                                ]
                            }),
                            e.jsxs("div", {
                                className: "bg-slate-800/60 p-4 rounded-lg border border-slate-700/60",
                                children: [
                                    e.jsx("div", { className: "text-xs font-semibold text-emerald-400 mb-2 uppercase tracking-wide", children: "Out-of-Sample (Holdout Test: 30%)" }),
                                    e.jsxs("div", { className: "text-xl font-bold text-emerald-400", children: [curDetail.outOfSampleTest.winRatePct, "% Win Rate"] }),
                                    e.jsxs("div", { className: "text-xs text-slate-400 mt-2 space-y-1", children: [
                                        e.jsxs("p", { children: ["Trades: ", curDetail.outOfSampleTest.totalTrades, " (", curDetail.outOfSampleTest.wins, "W / ", curDetail.outOfSampleTest.losses, "L)"] }),
                                        e.jsxs("p", { children: ["Expectancy: +", curDetail.outOfSampleTest.expectancyR, " R"] }),
                                        e.jsxs("p", { children: ["Profit Factor: ", curDetail.outOfSampleTest.profitFactor] })
                                    ]})
                                ]
                            }),
                            e.jsxs("div", {
                                className: "bg-slate-800/60 p-4 rounded-lg border border-slate-700/60",
                                children: [
                                    e.jsx("div", { className: "text-xs font-semibold text-accent mb-2 uppercase tracking-wide", children: "Combined Performance" }),
                                    e.jsxs("div", { className: "text-xl font-bold text-white", children: [curDetail.overall.winRatePct, "% Win Rate"] }),
                                    e.jsxs("div", { className: "text-xs text-slate-400 mt-2 space-y-1", children: [
                                        e.jsxs("p", { children: ["Cumulative Return: +", curDetail.overall.totalCumulativeR, " R"] }),
                                        e.jsxs("p", { children: ["Avg Holding: ", curDetail.overall.avgHoldingPeriodBars, " days"] }),
                                        e.jsxs("p", { children: ["Sharpe Ratio: ", curDetail.overall.sharpeRatio] })
                                    ]})
                                ]
                            })
                        ]
                    }),
                    curDetail.sampleTrades && curDetail.sampleTrades.length > 0 && e.jsxs("div", {
                        className: "mt-4",
                        children: [
                            e.jsx("h4", { className: "text-sm font-semibold text-white mb-2", children: "Live Backtest Trade Execution Log (Zerodha 0.28% Friction Deducted)" }),
                            e.jsx("div", {
                                className: "overflow-x-auto",
                                children: e.jsxs("table", {
                                    className: "w-full text-left text-xs text-slate-300",
                                    children: [
                                        e.jsx("thead", {
                                            className: "bg-slate-800 text-slate-400 uppercase",
                                            children: e.jsxs("tr", {
                                                children: [
                                                    e.jsx("th", { className: "px-3 py-2", children: "Symbol" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Sector" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Sample" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Entry" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Stop" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Target" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Exit" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "Net PnL %" }),
                                                    e.jsx("th", { className: "px-3 py-2", children: "R-Multiple" })
                                                ]
                                            })
                                        }),
                                        e.jsx("tbody", {
                                            className: "divide-y divide-slate-700/50",
                                            children: curDetail.sampleTrades.map((tr, idx) => {
                                                const isWin = tr.rMultiple > 0;
                                                return e.jsxs("tr", {
                                                    key: idx,
                                                    className: "hover:bg-slate-800/40",
                                                    children: [
                                                        e.jsx("td", { className: "px-3 py-2 font-bold text-white", children: tr.symbol }),
                                                        e.jsx("td", { className: "px-3 py-2 text-slate-400", children: tr.sector }),
                                                        e.jsx("td", { className: "px-3 py-2", children: e.jsx("span", { className: `px-1.5 py-0.5 rounded text-[10px] ${tr.sample === "TEST" ? "bg-emerald-500/20 text-emerald-400" : "bg-slate-700 text-slate-300"}`, children: tr.sample }) }),
                                                        e.jsxs("td", { className: "px-3 py-2", children: ["₹", tr.entryPrice] }),
                                                        e.jsxs("td", { className: "px-3 py-2 text-red-400", children: ["₹", tr.stopLoss] }),
                                                        e.jsxs("td", { className: "px-3 py-2 text-emerald-400", children: ["₹", tr.targetPrice] }),
                                                        e.jsxs("td", { className: "px-3 py-2", children: ["₹", tr.exitPrice] }),
                                                        e.jsxs("td", { className: `px-3 py-2 font-bold ${isWin ? "text-emerald-400" : "text-red-400"}`, children: [tr.netPnlPct > 0 ? "+" : "", tr.netPnlPct, "%"] }),
                                                        e.jsxs("td", { className: `px-3 py-2 font-bold ${isWin ? "text-emerald-400" : "text-red-400"}`, children: [tr.rMultiple > 0 ? "+" : "", tr.rMultiple, " R"] })
                                                    ]
                                                });
                                            })
                                        })
                                    ]
                                })
                            })
                        ]
                    })
                ]
            })
        ]
    });
};
"""

# Insert BacktestPanel before const Ga=
assert 'const Ga=' in txt or 'Ga=' in txt, "Ga definition not found"
target_ga = 'Ga=()=>{'
txt = txt.replace(target_ga, backtest_panel_code + '\n' + target_ga, 1)

with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'w', encoding='utf-8') as f:
    f.write(txt)

print("MarketPulse-Cul1LJWc.js successfully updated with live interactive BacktestPanel!")
