# ORBIS — Two-laptop LAN deployment (Windows)

## Arrangement

| Laptop 1 (host, RTX 4050-class) | Laptop 2 (ground station) |
|---|---|
| FastAPI server (mission session, physics, digital twin, model inference) | Browser only |
| Serves the built frontend on port 3000 | Opens `http://<laptop1-ip>:3000/ground-station` |
| Runs the Space Simulator full screen | Submits operator commands; judge presses Authorise here |

Both laptops join the same Wi-Fi router, Ethernet switch or phone hotspot. Everything is same-origin (page, API and WebSocket all on `:3000`). No address is hard-coded: the browser uses whatever host it loaded the page from.

## One-time setup on Laptop 1

```powershell
git clone https://github.com/rajkaran126/MWFTK_ORBIS.git; cd MWFTK_ORBIS
copy .env.example .env            # then set ORBIS_OPERATOR_TOKEN to your own secret
python -m venv .venv; .\.venv\Scripts\python -m pip install -r backend\requirements.txt
cd frontend; npm install; cd ..
node --use-system-ca scripts\fetch-assets.mjs     # Earth, Moon, star-map textures (optional: fallbacks exist)
python scripts\convert-starmap.py                  # star-map EXR -> JPG
python scripts\train-models.py                     # needs data/raw/kelvins (see data/metadata) — or copy intelligence/trained_models/
```

Allow Laptop 2 through the firewall (admin PowerShell, once):

```powershell
New-NetFirewallRule -DisplayName "ORBIS 3000" -Direction Inbound -Protocol TCP -LocalPort 3000 -Profile Private -Action Allow
```

The Wi-Fi network must use the **Private** profile (Settings → Network → your network → Private). The start script warns if it doesn't.

## Every demo

```powershell
.\scripts\start-orbis.ps1 -Prod
```

The script:
- builds the UI;
- finds the LAN address of the adapter that has the default gateway;
- warns about the default token, the network profile and the firewall;
- prints the URLs:

```
ORBIS  http://192.168.1.100:3000/   simulator: /simulator   ground station: /ground-station
```

1. Laptop 1: open `/simulator`, press **Fullscreen**.
2. Laptop 2: open `/ground-station`, go to **Presentation Mode**, enter the operator token and press **Start presentation**.
3. Check `http://<ip>:3000/api/ready`. Every component should be `ok`; the database may be `not_configured`.

## Offline LAN

Once the textures, models and dataset are on Laptop 1, no internet is needed. The one exception is the homepage's decorative videos, which stream from a CDN; offline they fall back to canvas animations. For offline videos, put the three files in a local folder served on the LAN and set `VITE_ORBIS_MEDIA_BASE` before `npm run build`.

## Security defaults

- Only private-network clients are accepted (HTTP and WebSocket). Leave `ORBIS_ALLOW_PUBLIC_CLIENTS=false`.
- Never expose port 3000 or 8000 to the internet. Dev mode (`start-orbis.ps1` without `-Prod`) binds the API to 127.0.0.1 behind Vite and is for development only.
- Keep `.env` (token and any database keys) on Laptop 1 only.

## Benchmarks on the real hardware

```powershell
.\.venv\Scripts\python scripts\benchmark.py --host 127.0.0.1:3000        # on Laptop 1
```

Then, in the simulator on Laptop 1 (full screen, tab visible), open
`http://<ip>:3000/simulator?bench=30&label=rtx4050-high`. Repeat at Ultra. Results are saved in `data/benchmarks/`.
Run `scripts\benchmark.py --host <laptop1-ip>:3000` **on Laptop 2** for the true cross-machine command round trip.
