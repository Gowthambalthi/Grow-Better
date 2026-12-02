const t=new Set,c={request(e,r={}){t.forEach(s=>{try{s({trigger:e,...r})}catch{}})},subscribe(e){return t.add(e),()=>t.delete(e)}};export{c as f};
