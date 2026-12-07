/* Adapted from Jian Zhou, crystal_renderer_v11.js, MIT; paper repo 069d5e7.
   Geometry is supplied separately for each actual relaxed CIF. */
export function createCrystalScene(D) {
  const E = {C:{color:'#505967',r:.21},B:{color:'#0072B2',r:.215},Li:{color:'#CC79A7',r:.29},Na:{color:'#7A5195',r:.34},Mg:{color:'#009E73',r:.32},Al:{color:'#E69F00',r:.30},O:{color:'#D55E00',r:.235}};
  const dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0), sub=(a,b)=>a.map((x,i)=>x-b[i]), add=(a,b)=>a.map((x,i)=>x+b[i]), mul=(a,t)=>a.map(x=>x*t);
  const cart=f=>[0,1,2].map(j=>f.reduce((s,x,i)=>s+x*D.cell_ang[i][j],0));
  const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
  const num=x=>Number(x).toFixed(3);
  function rgb(c) {return [1,3,5].map(i=>parseInt(c.slice(i,i+2),16));}
  function tint(c,k) {return 'rgb('+rgb(c).map(x=>Math.round(k>=0?x+(255-x)*k:x*(1+k))).join(',')+')';}
  function defs(prefix) {
    return Object.entries(E).map(([el,e])=>`<radialGradient id="${prefix}${el}" cx="34%" cy="28%" r="72%" fx="28%" fy="23%"><stop offset="0" stop-color="${tint(e.color,.88)}"/><stop offset=".18" stop-color="${tint(e.color,.42)}"/><stop offset=".46" stop-color="${e.color}"/><stop offset="1" stop-color="${tint(e.color,-.58)}"/></radialGradient>`).join('');
  }
  function text(x,y,t,size=16,extra='') {return `<text x="${num(x)}" y="${num(y)}" font-family="Arial,Helvetica,sans-serif" font-size="${size}" fill="#27323c" ${extra}>${esc(t)}</text>`;}
  function line(p,q,color,width=1,extra='') {return `<path d="M${num(p[0])},${num(p[1])}L${num(q[0])},${num(q[1])}" fill="none" stroke="${color}" stroke-width="${width}" ${extra}/>`;}
  function arrow(p,q,color,width=1.8) {
    let v=sub(q,p),l=Math.hypot(...v),u=mul(v,1/l),n=[-u[1],u[0]],b=sub(q,mul(u,8));
    return line(p,q,color,width)+`<path d="M${q}L${add(b,mul(n,3.5))}L${sub(b,mul(n,3.5))}Z" fill="${color}"/>`;
  }
  function camera(az,el) {
    let a=az*Math.PI/180,e=el*Math.PI/180;
    return [[-Math.sin(a),Math.cos(a),0],[-Math.sin(e)*Math.cos(a),-Math.sin(e)*Math.sin(a),Math.cos(e)],[Math.cos(e)*Math.cos(a),Math.cos(e)*Math.sin(a),Math.sin(e)]];
  }
  function view(rect,opt={}) {
    const n=opt.n||2, scene=D.scenes[n], prefix=opt.id||'model',matrix=camera(opt.az??-56,opt.el??13);
    const filteredBases=D.network_bases??D.boron_layer_bases;
    const atoms=scene.atoms.filter(a=>!opt.boronOnly||(filteredBases?filteredBases.includes(a.base):a.element==='B'));
    if(!atoms.length)return {svg:'',project:()=>[0,0,0],scale:1,atoms:[],points:new Map()};
    const center=cart([n/2,n/2,opt.boronOnly ? (D.boron_layer_z??.69865713) : .5]);
    const cr=p=>matrix.map(row=>dot(row,sub(p,center)));
    const raw=atoms.map(a=>cr(a.xyz));
    let xmin=Math.min(...raw.map(p=>p[0]))-.6,xmax=Math.max(...raw.map(p=>p[0]))+.6,ymin=Math.min(...raw.map(p=>p[1]))-.6,ymax=Math.max(...raw.map(p=>p[1]))+.6;
    if(!opt.boronOnly){for(let i=0;i<8;i++){let p=cr(cart([i&1?n:0,i&2?n:0,i&4?1:0]));xmin=Math.min(xmin,p[0]-.2);xmax=Math.max(xmax,p[0]+.2);ymin=Math.min(ymin,p[1]-.2);ymax=Math.max(ymax,p[1]+.2);}}
    let scale=Math.min(rect.w/(xmax-xmin),rect.h/(ymax-ymin))*(opt.zoom||1);
    const cx=rect.x+rect.w/2-scale*(xmin+xmax)/2,cy=rect.y+rect.h/2+scale*(ymin+ymax)/2;
    const project=p=>{let v=cr(p);return [cx+v[0]*scale,cy-v[1]*scale,v[2]];};
    const pp=new Map(atoms.map(a=>[a.id,project(a.xyz)]));
    let items=[],extraDefs='';
    function stroke3(p,q,c,w,extra='',bias=0) {
      let a=project(p),b=project(q);
      for(let j=0;j<12;j++){let u=add(a,mul(sub(b,a),j/12)),v=add(a,mul(sub(b,a),(j+1)/12));items.push({z:(u[2]+v[2])/2+bias,svg:line(u.slice(0,2),v.slice(0,2),c,w,extra)});}
    }
    if(opt.cell!==false&&!opt.boronOnly) {
      for(let size of n===1?[1]:[n,1]){
        const primary=size===1;
        for(let i=0;i<8;i++)for(let axis=0;axis<3;axis++)if(!(i&(1<<axis))){
          let f=[i&1?size:0,i&2?size:0,i&4?1:0],g=f.slice();g[axis]=axis===2?1:size;
          stroke3(cart(f),cart(g),primary?'#586575':'#c4cdd6',primary?1.45:.95,primary?'':'stroke-dasharray="4 3"',-.02);
        }
      }
    }
    if(opt.poly!==false&&!opt.boronOnly)for(let poly of scene.polyhedra??[])for(let f of poly.faces){
      const p=f.map(id=>pp.get(id));if(p.some(x=>!x))continue;
      items.push({z:p.reduce((s,x)=>s+x[2],0)/3-.01,svg:`<path d="M${p.map(x=>x.slice(0,2).map(num).join(',')).join('L')}Z" fill="#E69F00" fill-opacity=".13" stroke="#b77b16" stroke-opacity=".43" stroke-width=".65"/>`});
    }
    for(let [index,b] of scene.bonds.entries()) {
      let a=pp.get(b.i),c=pp.get(b.j);if(!a||!c)continue;
      let v=sub(c,a),len=Math.hypot(v[0],v[1]),normal=[-v[1]/(len||1),v[0]/(len||1)];
      let width=scale*(scene.atoms[b.i].element==='B'?.105:.083);
      for(let half=0;half<2;half++){
        const color=E[scene.atoms[half?b.j:b.i].element].color,id=`${prefix}bond${index}_${half}`;
        let mid=add(a,mul(v,.5)),p1=add(mid,mul(normal,width/2)),p2=sub(mid,mul(normal,width/2));
        extraDefs+=`<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="${p1[0]}" y1="${p1[1]}" x2="${p2[0]}" y2="${p2[1]}"><stop stop-color="${tint(color,-.4)}"/><stop offset=".32" stop-color="${tint(color,.25)}"/><stop offset="1" stop-color="${tint(color,-.35)}"/></linearGradient>`;
        for(let j=0;j<8;j++){
          let t=half/2+j/16,u=add(a,mul(v,t)),w=add(a,mul(v,Math.min(1,t+1/16+.004)));
          items.push({z:(u[2]+w[2])/2,svg:line(u.slice(0,2),w.slice(0,2),`url(#${id})`,width,'stroke-linecap="round"')});
        }
      }
    }
    for(let a of atoms){let p=pp.get(a.id),r=E[a.element].r*scale;
      items.push({z:p[2],svg:`<g data-atom="${a.id}" data-base="${a.base}" tabindex="0" role="button" aria-label="${a.element} site ${a.base+1}"><circle cx="${num(p[0])}" cy="${num(p[1])}" r="${num(r)}" fill="url(#${prefix}${a.element})" stroke="${tint(E[a.element].color,-.45)}" stroke-width=".35"/>${opt.labels?text(p[0],p[1]+r*.28,a.element,Math.max(9,r*.85),'text-anchor="middle" style="fill:white;font-weight:600;pointer-events:none"'):''}</g>`});
    }
    items.sort((a,b)=>a.z-b.z);
    let out=`<defs>${defs(prefix)}${extraDefs}</defs>`+items.map(x=>x.svg).join('');
    if(opt.boronOnly&&opt.cell!==false&&!D.network_bases){
      let z=(D.boron_layer_z??.69865713),vs=[[0,0,z],[1,0,z],[1,1,z],[0,1,z]].map(f=>project(cart(f)));
      out+=`<path d="M${vs.map(p=>p.slice(0,2)).join('L')}Z" fill="none" stroke="#495665" stroke-width="1.65" stroke-dasharray="6 4"/>`;
    }
    return {svg:out,project,scale,atoms,points:pp};
  }
  function axes(x,y,m,scale=27) {
    let s='';for(let [i,l] of ['a','b','c'].entries()){
      let v=mul(D.cell_ang[i],1/Math.hypot(...D.cell_ang[i])),d=[dot(m[0],v)*scale,-dot(m[1],v)*scale];
      s+=arrow([x,y],[x+d[0],y+d[1]],'#65717e',1.6)+text(x+d[0]+(d[0]<0?-10:6),y+d[1]+(d[1]<0?-4:12),l,15,'font-style="italic"');
    }return s;
  }
  function root(w,h,body,background='#ffffff',physical=false) {
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${physical?'180mm':w}" height="${physical?(180*h/w)+'mm':h}" viewBox="0 0 ${w} ${h}"><rect width="${w}" height="${h}" fill="${background}"/>${body}</svg>`;
  }
  function interactiveSVG(w,h,opt) {
    let v=view({x:w*.10,y:h*.06,w:w*.72,h:h*.83},{...opt,id:'live'}),s=v.svg;
    if(opt.cell!==false&&!opt.boronOnly){s+=axes(w*.12,h*.84,camera(opt.az,opt.el),Math.min(w,h)*.075);let length=Math.cos(opt.el*Math.PI/180)*h*.40,x=w*.87,y1=h*.68,y2=y1-length;if(D.polar_axis===true&&Math.abs(length)>15)s+=arrow([x,y1],[x,y2],'#3b7eaa',2.3)+text(x+10,y2+5,'polar',13)+text(x+10,y2+23,'axis',13);}
    if(opt.dark)s=s.replaceAll('fill="#27323c"','fill="#dbe6f0"').replaceAll('#65717e','#b9c8d6').replaceAll('#586575','#a9bbc9');
    return root(w,h,s,opt.dark?'#15202d':'#f7f9fc');
  }
  return {data:D,elements:E,interactiveSVG,view,root};
}
