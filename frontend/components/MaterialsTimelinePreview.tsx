import sharp from "sharp";
import { createHash } from "node:crypto";
import { timelineDate, timelineFamilies, timelineValue, type NerTimelineData } from "@/lib/materials-timeline";
import { tcDisplayExclusion } from "@/lib/tc-display-policy";

const previews = new Map<string,string[]>();
const n = (x: number) => Number(x.toFixed(1));

/** Server-rendered overview of the same complete point set, before hydration.
 * Only screen coordinates are rounded; reported quantities remain unchanged.
 * All marks are rasterized from SVG, avoiding thousands of DOM elements and
 * transferring plot pixels instead of the 6 MB interactive provenance payload.
 */
export async function MaterialsTimelinePreview({ data }: { data: NerTimelineData }) {
  const points = data.points.filter(p => !tcDisplayExclusion(p) && Number.isFinite(timelineDate(p)) && timelineValue(p) >= 0 && timelineValue(p) <= 300);
  const years = Array.from(new Set(points.map(p => new Date(timelineDate(p)).getUTCFullYear()))).sort((a,b) => a-b);
  const start = Date.UTC(years[0] ?? 1994, 0, 1), end = Date.UTC((years.at(-1) ?? 2026) + 1, 0, 1);
  const y = (v: number) => n(410 - v / 300 * 381);
  function plot(width: number, mobile: boolean) {
    const x = (d: number) => n(65 + (d-start) / (end-start) * (width-86));
    const draws: string[] = [];
    for (const p of points) {
      const family = timelineFamilies[p.family] ?? timelineFamilies.unclassified;
      const group = { fill: [] as string[], stroke: [] as string[], color: family.color };
      const px=x(timelineDate(p)), py=y(timelineValue(p)), r=3.2;
      const move=(dx:number,dy:number)=>`${n(px+dx)} ${n(py+dy)}`;
      let mark: string;
      if (family.shape === "square") mark=`M${move(-r*.85,-r*.85)}h${n(r*1.7)}v${n(r*1.7)}h${n(-r*1.7)}Z`;
      else if (family.shape === "diamond") mark=`M${move(0,-r*1.35)}L${move(r*.9,0)} ${move(0,r*1.35)} ${move(-r*.9,0)}Z`;
      else if (family.shape === "triangle") mark=`M${move(0,-r*1.3)}L${move(r*1.12,r*.7)} ${move(-r*1.12,r*.7)}Z`;
      else if (family.shape === "star") mark=Array.from({length:10},(_,i)=>{const a=-Math.PI/2+i*Math.PI/5,rr=i%2?r*.55:r*1.3;return `${i?"L":"M"}${move(Math.cos(a)*rr,Math.sin(a)*rr)}`;}).join("")+"Z";
      else if (family.shape === "cross" || family.shape === "wye") mark=(family.shape === "cross"?[0,Math.PI/2,Math.PI,Math.PI*1.5]:[-Math.PI/2,Math.PI/6,Math.PI*5/6]).map(a=>`M${px} ${py}L${move(Math.cos(a)*r*1.2,Math.sin(a)*r*1.2)}`).join("");
      else mark=`M${move(-r,0)}a${r} ${r} 0 1 0 ${r*2} 0a${r} ${r} 0 1 0 ${-r*2} 0`;
      if (p.value_relation !== "interval") (['open','cross','wye'].includes(family.shape)?group.stroke:group.fill).push(mark);
      if(p.value_relation === "interval" && p.value_lower_kelvin !== null && p.value_upper_kelvin !== null) {
        const lo=y(p.value_lower_kelvin),hi=y(p.value_upper_kelvin);
        group.stroke.push(`M${px} ${lo}V${hi}M${px-3} ${lo}h6M${px-3} ${hi}h6`);
      } else if (p.value_relation !== "exact") {
        const d=['gt','ge'].includes(p.value_relation)?-1:1;
        group.stroke.push(`M${px} ${py}v${d*11}M${px-3} ${py+d*8}l3 ${d*3}l3 ${-d*3}`);
      }
      // Retain occurrence order and overlap density, even for coincident marks.
      const strokeWidth=p.value_relation==='interval'?1.2:['cross','wye'].includes(family.shape)?1.8:1;
      draws.push(`<path d="${group.fill.join('')}" fill="${group.color}" opacity=".77"/><path d="${group.stroke.join('')}" fill="none" stroke="${group.color}" stroke-width="${strokeWidth}" opacity=".77"/>`);
    }
    const ticks = Array.from({length:7},(_,i)=>i*50).map(v=>`<g><line x1="60" x2="${width-16}" y1="${y(v)}" y2="${y(v)}" stroke="#dce3d7" stroke-width=".65"/><text x="50" y="${y(v)+4}" text-anchor="end">${v}</text></g>`).join('');
    const marks=draws.join('');
    const xticks=years.filter(v=>v%(mobile?10:5)===0).map(v=>`<text x="${x(Date.UTC(v,0,1))}" y="437" text-anchor="middle">${v}</text>`).join('');
    // SVG inputs below are finite screen coordinates and fixed palette values;
    // source formulas/HTML are deliberately never interpolated into the image.
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="470" viewBox="0 0 ${width} 470"><style>text{fill:#667166;font:11px sans-serif}</style><defs><clipPath id="plot"><rect x="60" y="24" width="${width-76}" height="391"/></clipPath></defs>${ticks}<text x="60" y="13">Tc (K)</text><g clip-path="url(#plot)">${marks}</g><line x1="60" x2="${width-16}" y1="415" y2="415" stroke="#a2aca0" stroke-width=".7"/>${xticks}<text x="${(60+width-16)/2}" y="463" text-anchor="middle">Paper submission date</text></svg>`;
  }
  const key=createHash('sha256').update(JSON.stringify(data)).digest('hex');
  let images=previews.get(key);
  if (!images) {
    const values=await Promise.all([sharp(Buffer.from(plot(1100,false))).flatten({background:'#fff'}).png({palette:true,colours:64,dither:0}).toBuffer(),sharp(Buffer.from(plot(340,true))).flatten({background:'#fff'}).png({palette:true,colours:64,dither:0}).toBuffer()]);
    images=values.map(value=>'data:image/png;base64,'+value.toString('base64'));
    if (images.reduce((size,value)=>size+value.length,0)<=2*1024*1024) {
      previews.set(key,images);
      while(previews.size>4)previews.delete(previews.keys().next().value!);
    }
  }
  return <div className="ner-timeline-preview">
    <div className="ner-timeline-toolbar"><p><strong>{data.total_results.toLocaleString('en-US')}</strong> reported results · {data.total_papers.toLocaleString('en-US')} papers</p></div>
    {images.map((src,i)=><img key={i} className={i?"ner-timeline-preview-mobile":"ner-timeline-preview-desktop"} src={src} width={i?340:1100} height={470} alt={`Reported Tc overview: ${points.length.toLocaleString('en-US')} results by paper submission date`} data-timeline-preview-points={points.length}/>)}
    <p className="ner-timeline-foot">{points.length.toLocaleString('en-US')} displayed{data.sampled?` · Sampled from ${data.plotted_results.toLocaleString('en-US')} plottable results`:''}</p>
    <p className="ner-timeline-note">Dates refer to paper submission, not measurement or discovery. Intervals and bounds retain their reported form.</p>
  </div>;
}
