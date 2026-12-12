/** T+hh:mm:ss from seconds since the scenario epoch. */
export function formatSimTime(s: number): string {
  const sign = s < 0 ? "-" : "+";
  const t = Math.abs(Math.floor(s));
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
  return `T${sign}${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

/** Simulated UTC = scenario epoch + sim time (synthetic clock, not real time). */
export function simUtc(epochIso: string, s: number): string {
  const d = new Date(Date.parse(epochIso) + s * 1000);
  return isNaN(d.getTime()) ? "N/A" : d.toISOString().replace("T", " ").slice(0, 19) + "Z";
}
