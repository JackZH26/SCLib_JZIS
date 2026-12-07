import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MaterialsTimelinePreview } from "@/components/MaterialsTimelinePreview";
import type { NerTimelineData, NerTimelinePoint } from "@/lib/materials-timeline";

const point: NerTimelinePoint = {id:'a',material_id:'m',paper_id:'arxiv:1909.10482',formula:'YH6',family:'hydride',
  date:'2019-09',date_basis:'arxiv_identifier_month',date_precision:'month',value_kelvin:210,
  value_lower_kelvin:null,value_upper_kelvin:null,value_relation:'exact',approximate:false,
  criterion:'onset',pressure_gpa:201,pressure_regime:'nonambient'};
const data=(points:NerTimelinePoint[]):NerTimelineData=>({dataset:'materials-production90/1',points,
  total_results:points.length,total_materials:1,total_papers:1,plotted_results:points.length,
  omitted_without_date:0,omitted_invalid_quantity:0,sampled:false,families:{hydride:points.length},date_min:'2019-09',date_max:'2019-09'});

describe('server timeline overview',()=>{
 it('shows every eligible occurrence and keeps the temperature display policy',async()=>{
  const {container}=render(await MaterialsTimelinePreview({data:data([point,{...point,id:'overlap'},
    {...point,id:'bound',value_kelvin:null,value_relation:'lt',value_upper_kelvin:20},
    {...point,id:'interval',value_kelvin:null,value_relation:'interval',value_lower_kelvin:10,value_upper_kelvin:30},
    {...point,id:'excluded',value_kelvin:301},{...point,id:'undated',date:'unknown'}])}));
  expect(screen.getByText('4 displayed')).toBeVisible();
  expect(screen.getAllByRole('img').every(el=>el.getAttribute('data-timeline-preview-points')==='4')).toBe(true);
  expect(container.textContent).not.toMatch(/NaN|Infinity/);
  expect(screen.getAllByRole('img').every(el=>el.getAttribute('src')?.startsWith('data:image/png;base64,'))).toBe(true);
  expect(screen.getByText(/Dates refer to paper submission/)).toBeVisible();
 });
 it('does not downsample a large default view or create one DOM node per result',async()=>{
  const {container}=render(await MaterialsTimelinePreview({data:data(Array.from({length:13270},(_,i)=>({...point,id:String(i)})))}));
  expect(screen.getByText('13,270 displayed')).toBeVisible();
  expect(container.querySelectorAll('*').length).toBeLessThan(150);
 }, 15_000);
});
