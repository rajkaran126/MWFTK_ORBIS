"""Satellite classification into display classes.

Ported to Python from God's Eye View `src/layers/satellites/classify.js` (pinned commit
c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11). Simplified: the UCS purpose join and the amateur "classified" group
are not used by VYOMA. Original work Copyright (c) 2026 Bilawal Sidhu, MIT License:

    Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
    documentation files (the "Software"), to deal in the Software without restriction, including without limitation
    the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
    to permit persons to whom the Software is furnished to do so, subject to the following conditions:
    The above copyright notice and this permission notice shall be included in all copies or substantial portions of
    the Software.
    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
    THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
    CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
    IN THE SOFTWARE.
"""
from __future__ import annotations

import re

CLASSES = ("stations", "imaging", "nav", "telecom", "starlink", "probes", "debris")
CLASS_COLORS = {"stations": "#fff6e5", "imaging": "#4fd8ff", "nav": "#5fe3c0", "telecom": "#c89bff",
                "starlink": "#8fa3c7", "probes": "#ffd166", "debris": "#ff7a70"}
ISS_NORAD = 25544
DEBRIS_TYPES = {"R/B", "DEB"}
DEAD = {"-", "D"}
UNKNOWN = {"", "?"}
PRESUMED_DEAD_AFTER_YEARS = 20
GRACE_YEARS = 2
DEBRIS_NAME = re.compile(r"\bR/B\b|\bDEB\b|\bAKM\b|ROCKET BODY", re.I)
STATION_NAME = re.compile(r"^(ISS\b|TIANGONG|TIANHE|WENTIAN|MENGTIAN|CSS\b|SHENZHOU|TIANZHOU|SOYUZ|PROGRESS|CREW DRAGON|"
                          r"DRAGON|CYGNUS|STARLINER|HTV\b|AXIOM)", re.I)
STARLINK_NAME = re.compile(r"^STARLINK", re.I)
IMAGING_NAME = re.compile(r"^(SENTINEL|LANDSAT|WORLDVIEW|GEOEYE|PLEIADES|SPOT[ -]\d|ICEYE|CAPELLA|UMBRA|FLOCK|SKYSAT|DOVE\b|"
                          r"NOAA[ -]?\d|GOES|METEOSAT|METOP|HIMAWARI|FENGYUN|FY-?\d|GAOFEN|JILIN|KOMPSAT|RADARSAT|TERRA\b|"
                          r"AQUA\b|SUOMI NPP|JPSS|CARTOSAT|RESOURCESAT|RISAT|EOS-\d|ALOS|COSMO-SKYMED|TERRASAR|TANDEM-X|"
                          r"YAOGAN|BLACKSKY|SWOT|ICESAT|GRACE|CRYOSAT|SMAP|NISAR|CBERS|DMSP|METEOR-M|ELEKTRO-L|HAIYANG)", re.I)
NAV_NAME = re.compile(r"^(NAVSTAR|GPS\b|GLONASS|GSAT0|GALILEO|BEIDOU|QZS|IRNSS|NVS-)", re.I)
TELECOM_NAME = re.compile(r"^(ONEWEB|IRIDIUM|GLOBALSTAR|ORBCOMM|INTELSAT|IS-\d|SES[ -]?\d|ASTRA|EUTELSAT|INMARSAT|VIASAT|"
                          r"ECHOSTAR|DIRECTV|SIRIUS|XM-|TDRS|KUIPER|O3B|TELESAT|ANIK|NIMIQ|ARABSAT|TURKSAT|YAMAL|EXPRESS-|"
                          r"CHINASAT|ZHONGXING|APSTAR|ASIASAT|THAICOM|JCSAT|SKYNET|WGS|MUOS|AEHF|QIANFAN|GUOWANG|LUCH|GSAT)", re.I)
GROUP_CLASS = {"starlink": "starlink", "resource": "imaging", "weather": "imaging", "planet": "imaging", "sar": "imaging",
               "noaa": "imaging", "goes": "imaging", "gps-ops": "nav", "glo-ops": "nav", "galileo": "nav", "beidou": "nav",
               "geo": "telecom", "oneweb": "telecom", "science": "probes"}


def _year(date: str | None) -> int | None:
    m = re.match(r"^(\d{4})-", str(date or ""))
    return int(m.group(1)) if m else None


def classify(norad_id: int, name: str = "", group: str | None = None, satcat: dict | None = None,
             launch_year: int | None = None, now_year: int = 2026) -> str:
    if norad_id == ISS_NORAD:
        return "stations"
    label = (name or "").strip()
    otype = (satcat or {}).get("OBJECT_TYPE") or None
    status = (satcat or {}).get("OPS_STATUS_CODE")
    launched = _year((satcat or {}).get("LAUNCH_DATE")) or launch_year
    recent = launched is not None and now_year - launched < GRACE_YEARS
    if otype in DEBRIS_TYPES or (otype == "UNK" and not recent) or (not otype and DEBRIS_NAME.search(label)):
        return "debris"
    if status is not None and status in DEAD:
        return "debris"
    if STATION_NAME.search(label):
        return "stations"
    if STARLINK_NAME.search(label):
        return "starlink"
    if IMAGING_NAME.search(label):
        return "imaging"
    if NAV_NAME.search(label):
        return "nav"
    if TELECOM_NAME.search(label):
        return "telecom"
    if satcat and (status or "") in UNKNOWN and launched is not None and now_year - launched >= PRESUMED_DEAD_AFTER_YEARS:
        return "debris"
    return GROUP_CLASS.get(group or "", "probes")
