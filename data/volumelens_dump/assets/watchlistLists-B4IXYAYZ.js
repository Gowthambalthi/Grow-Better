const u=r=>Array.isArray(r?.group_ids)?r.group_ids.map(Number):r?.group_id!=null?[Number(r.group_id)]:[],i=(r,s)=>s!=null&&u(r).includes(Number(s));export{i,u as l};
