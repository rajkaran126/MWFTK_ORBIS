# Sky credits

`starmap_2020_4k.exr` — NASA SVS *Deep Star Maps 2020* (https://svs.gsfc.nasa.gov/4851), 35,997,085 bytes, celestial
(ICRF/J2000) plate carrée, 1.7 billion stars from Hipparcos-2, Tycho-2 and Gaia DR2.
Credit: **NASA/Goddard Space Flight Center Scientific Visualization Studio. Gaia DR2: ESA/Gaia/DPAC.**

`starmap_2020_4k.jpg` — derived locally by `scripts/convert-starmap.py` (tone map 1 − e^(−x), sRGB, JPEG q92); same
projection and star positions. Both files are git-ignored; recreate with:

    node --use-system-ca scripts/fetch-assets.mjs
    python scripts/convert-starmap.py
