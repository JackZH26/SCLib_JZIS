import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
const chart=vi.hoisted(()=>vi.fn(()=> <div role="img" aria-label="NER 2D timeline"/>));
const api=vi.hoisted(()=>({read:vi.fn()}));
vi.mock("@/components/MaterialsTcTimeline",()=>({MaterialsTcTimeline:chart}));
vi.mock("@/lib/api",()=>({getMaterialsTimeline:api.read}));
import TimelinePage from "@/app/timeline/page";
import { HomeTcTimeline } from "@/components/HomeTcTimeline";

describe("independent and homepage Timeline entry points",()=>{
 beforeEach(()=>vi.clearAllMocks());
 it("starts the full canonical read on the server and provides a real overview",async()=>{
  const data={dataset:"materials-production90/1",points:[]};
  api.read.mockResolvedValue(data);
  render(await TimelinePage());
  expect(screen.getByRole("heading",{level:1})).toHaveTextContent("TcTimeline");
  expect(screen.getByRole("img",{name:"NER 2D timeline"})).toBeVisible();
  expect(screen.queryByRole("navigation",{name:"Discovery"})).not.toBeInTheDocument();
  expect(api.read).toHaveBeenCalledOnce();
  expect(chart.mock.calls[0][0].preview.props.data).toEqual(data);
  expect(chart.mock.calls[0][0].initialData).toBeUndefined();
 });
 it("keeps client recovery available when the server data read fails",async()=>{
  api.read.mockRejectedValue(new Error("Unavailable"));
  render(await TimelinePage());
  expect(chart.mock.calls[0][0]).toEqual({preview:undefined});
 });
 it("provides a compact home module and the independent page link",()=>{
  render(<HomeTcTimeline/>);
  expect(screen.getByRole("heading",{level:2,name:"TcTimeline"})).toBeVisible();
  expect(screen.getByRole("link",{name:/Open TcTimeline/})).toHaveAttribute("href","/timeline");
  expect(chart.mock.calls[0][0]).toEqual({compact:true});
 });
});
