import{r as c,j as r}from"./vendor-react-N3r3K0OR.js";import{b as i,n}from"./index-BoKXV38K.js";import{aD as p}from"./vendor-icons-CDhNHmlj.js";const d="vl:watchlist-changed",k=({symbol:t,scanner_source:x=null,compact:y=!1,className:h="",label:v="Watch",watchedLabel:m="Watching",btnSize:w=null,onChange:E=null})=>{const[a,o]=c.useState(!1),[s,u]=c.useState(!1);c.useEffect(()=>{const e=l=>{l?.detail?.symbol===t&&o(!!l.detail.watched)};return window.addEventListener(d,e),()=>window.removeEventListener(d,e)},[t]);const f=e=>{try{window.dispatchEvent(new CustomEvent(d,{detail:{symbol:t,watched:e}}))}catch{}try{E?.(e)}catch{}};c.useEffect(()=>{if(!localStorage.getItem("token"))return;(async()=>{try{const{data:l}=await i.get(`/watchlist/check/${t}`);o(l.isWatched)}catch{}})()},[t]);const g=async e=>{e.stopPropagation(),u(!0);try{a?(await i.delete(`/watchlist/${t}`),o(!1),n.success(`${t} removed from watchlist`),f(!1)):(await i.post("/watchlist",{symbol:t,scanner_source:x}),o(!0),n.success(`${t} added to watchlist`),f(!0))}catch(l){console.error("Error toggling watchlist:",l),n.error("Could not update watchlist. Try again.")}finally{u(!1)}};return y?r.jsx("button",{onClick:g,disabled:s,title:a?"Remove from watchlist":"Add to watchlist",className:`
                    ${w?`stock-action-btn ${w}`:"p-1"} rounded-lg transition-all
                    ${a?"bg-yellow-500/20 text-yellow-400 hover:bg-yellow-500/30":"bg-slate-700/30 text-slate-500 hover:text-yellow-400 hover:bg-yellow-500/20"}
                    ${s?"opacity-50 cursor-not-allowed":""}
                    ${h}
                `,children:r.jsx(p,{size:16,className:a?"fill-yellow-400":""})}):r.jsxs("button",{onClick:g,disabled:s,className:`
                flex items-center gap-1 px-3 py-1.5 rounded-lg font-semibold text-sm transition-all
                ${a?"bg-yellow-500/20 text-yellow-400 hover:bg-yellow-500/30":"bg-slate-700/50 text-slate-400 hover:bg-slate-700 hover:text-yellow-400"}
                ${s?"opacity-50 cursor-not-allowed":""}
                ${h}
            `,children:[r.jsx(p,{size:14,className:a?"fill-yellow-400":""}),a?m:v]})};export{k as W};
