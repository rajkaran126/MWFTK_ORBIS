// Fetch ORBIS's public NASA visual assets and verify them (exact size + file signature).
// Usage (Windows trusted certificates, verification stays on):  node --use-system-ca scripts/fetch-assets.mjs
// Files already present with the expected size are skipped.
import { mkdir, stat, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PUB = join(ROOT, "frontend", "public", "assets");
const ASSETS = [
  { out: "earth/day.jpg", sig: "jpeg", bytes: 2566770,
    url: "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-topography-bathymetry/december/world.topo.bathy.200412.3x5400x2700.jpg" },
  { out: "earth/night.jpg", sig: "jpeg", bytes: 779638,
    url: "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144898/BlackMarble_2016_01deg.jpg" },
  { out: "sky/starmap_2020_4k.exr", sig: "exr", bytes: 35997085,
    url: "https://svs.gsfc.nasa.gov/vis/a000000/a004800/a004851/starmap_2020_4k.exr" },
  { out: "moon/lroc_color_2k.jpg", sig: "jpeg", bytes: 457942,
    url: "https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/lroc_color_2k.jpg" },
];
const SIG = {
  jpeg: (b) => b[0] === 0xff && b[1] === 0xd8 && b.at(-2) === 0xff && b.at(-1) === 0xd9,
  exr: (b) => b[0] === 0x76 && b[1] === 0x2f && b[2] === 0x31 && b[3] === 0x01,
};

let failed = 0;
for (const a of ASSETS) {
  const path = join(PUB, a.out);
  const have = await stat(path).then((s) => s.size).catch(() => -1);
  if (have === a.bytes) { console.log(`skip   ${a.out} (already ${have} bytes)`); continue; }
  try {
    const r = await fetch(a.url);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const buf = Buffer.from(await r.arrayBuffer());
    if (buf.length !== a.bytes) throw new Error(`size ${buf.length} != expected ${a.bytes}`);
    if (!SIG[a.sig](buf)) throw new Error(`not a valid ${a.sig} file`);
    await mkdir(dirname(path), { recursive: true });
    await writeFile(path, buf);
    console.log(`saved  ${a.out} (${buf.length} bytes, ${a.sig} verified)`);
  } catch (e) {
    failed++;
    console.error(`FAILED ${a.out}: ${e.message} — not saved`);
  }
}
process.exit(failed ? 1 : 0);
