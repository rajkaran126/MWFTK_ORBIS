// Homepage media registry — the supplied reference footage. Decorative only: these videos are
// never orbital simulation output. Override the base (e.g. a local mirror for offline LAN demos)
// with VITE_ORBIS_MEDIA_BASE; if media cannot load, the homepage falls back to canvas previews.

const BASE =
  (import.meta.env.VITE_ORBIS_MEDIA_BASE as string | undefined) ??
  "https://d2ol7oe51mr4n9.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P";

export const ASSETS = {
  MARS_BG: `${BASE}/3c83091e-4046-4fd6-adbb-2edb728be79a.mp4`,
  TO_EARTH: `${BASE}/fc3ded42-e845-41f3-a830-5cab512d79cd.mp4`,
  TO_MARS: `${BASE}/5fc5651c-3b5d-4171-b507-87f7e635d1b4.mp4`,
};
