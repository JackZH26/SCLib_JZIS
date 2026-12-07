/** Fail the standalone-image build if Sharp renders axis text as tofu. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
const sharp = createRequire(import.meta.url)("sharp");

assert.equal(process.env.FONTCONFIG_FILE, "/app/fontconfig/fonts.conf");
await readFile(process.env.FONTCONFIG_FILE);
await readFile("/app/public/fonts/manrope-400.ttf");
const glyphs = ["0", "8", "I", "W", "T", "c"];
const rasters = [];
for (const glyph of glyphs) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="64" height="40"><text x="4" y="28" style="font:24px sans-serif" fill="#1c3027">${glyph}</text></svg>`;
  const pixels = await sharp(Buffer.from(svg)).ensureAlpha().raw().toBuffer();
  assert(pixels.some((value, index) => index % 4 === 3 && value > 0), `Blank axis glyph: ${glyph}`);
  for (const previous of rasters) assert(!pixels.equals(previous), `Missing or indistinguishable axis glyph: ${glyph}`);
  rasters.push(pixels);
}
console.log(JSON.stringify({ status: "passed", renderer: "sharp", glyphs, font: "bundled Manrope" }));
