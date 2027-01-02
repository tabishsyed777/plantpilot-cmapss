function safeText(v){const el=document.createElement('span');el.textContent=v;return el.innerHTML}

async function copyCode(id,btn){try{await navigator.clipboard.writeText(document.getElementById(id).firstChild.textContent.trim());btn.textContent='Copied'}catch{btn.textContent='Select text to copy'}}

    
        const wos=[{id:'ENG-FD001-17',rul:'12 cycles',fault:'HPC blade fouling (s3/s7/s11)',cite:'SOP-HPC-01',status:'PENDING'},{id:'ENG-FD001-24',rul:'28 cycles',fault:'LPT efficiency drift',cite:'SOP-LPT-03',status:'PENDING'},{id:'ENG-FD001-41',rul:'36 cycles',fault:'Sensor drift + IF anomaly',cite:'SOP-GEN-02',status:'PENDING'}];
        function act(id,st){wos.find(x=>x.id===id).status=st;render();}
        function render(){document.getElementById('wo-badge').textContent=wos.filter(x=>x.status==='PENDING').length+' awaiting approval';document.getElementById('wo-body').innerHTML=wos.map(w=>`<tr><td class="mono">${w.id}</td><td class="mono" style="color:${parseInt(w.rul)<15?'var(--err)':'var(--accent)'}">${w.rul}</td><td>${w.fault}</td><td class="mono" style="color:var(--muted)">${w.cite}</td><td>${w.status==='PENDING'?`<button class="btn btn-sm btn-ok" onclick="act('${w.id}','APPROVED')">Approve</button> <button class="btn btn-sm btn-err" onclick="act('${w.id}','DEFERRED')">Defer</button>`:`<span class="badge ${w.status==='APPROVED'?'badge-ok':'badge-warn'}">${w.status}</span>`}</td></tr>`).join('');}
        render();
        
  