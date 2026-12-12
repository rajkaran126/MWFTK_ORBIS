"""SGP4 propagation for TLE-defined objects, converted into ORBIS's ECI (J2000 axes) frame.

SGP4 outputs TEME (true equator, mean equinox of date). Conversion used here:
    TEME --(nutation: neglected)--> MOD --(IAU-76 precession: applied)--> J2000
Neglecting nutation leaves a rotation error of up to ~20 arcsec (well under 1 km at LEO radius).
Precession is NOT negligible (~0.36 deg by 2026, ~45 km at LEO radius) and is applied.
TLE accuracy itself is typically ~1 km at epoch and degrades by km/day, so this is consistent with the data.
"""
from __future__ import annotations

import math

from sgp4.api import Satrec, jday

from app.orbital_physics.earth import JD_J2000

ARCSEC = math.pi / (180 * 3600)


def precession_mod_to_j2000(jd_tt: float) -> list[list[float]]:
    """IAU-76 precession matrix P such that r_J2000 = P^T-free form below (returns MOD->J2000)."""
    t = (jd_tt - JD_J2000) / 36525.0
    zeta = (2306.2181 * t + 0.30188 * t * t + 0.017998 * t**3) * ARCSEC
    theta = (2004.3109 * t - 0.42665 * t * t - 0.041833 * t**3) * ARCSEC
    z = (2306.2181 * t + 1.09468 * t * t + 0.018203 * t**3) * ARCSEC
    cz, sz, ct, st, cZ, sZ = math.cos(zeta), math.sin(zeta), math.cos(theta), math.sin(theta), math.cos(z), math.sin(z)
    # P (J2000 -> MOD) per Vallado eq. 3-88; we return its transpose (MOD -> J2000).
    p = [
        [cZ * ct * cz - sZ * sz, -cZ * ct * sz - sZ * cz, -cZ * st],
        [sZ * ct * cz + cZ * sz, -sZ * ct * sz + cZ * cz, -sZ * st],
        [st * cz, -st * sz, ct],
    ]
    return [[p[j][i] for j in range(3)] for i in range(3)]


def _mul(m, v):
    return tuple(m[i][0] * v[0] + m[i][1] * v[1] + m[i][2] * v[2] for i in range(3))


class TleObject:
    def __init__(self, line1: str, line2: str) -> None:
        self.sat = Satrec.twoline2rv(line1, line2)

    def state_teme(self, jd: float, fr: float = 0.0):
        err, r, v = self.sat.sgp4(jd, fr)
        if err != 0:
            raise ArithmeticError(f"SGP4 error code {err}")
        return tuple(r), tuple(v)

    def state_eci(self, jd_utc: float):
        """Position (km) and velocity (km/s) in ECI J2000 axes. TT approximated as UTC + 69.184 s."""
        r, v = self.state_teme(math.floor(jd_utc - 0.5) + 0.5, jd_utc - (math.floor(jd_utc - 0.5) + 0.5))
        m = precession_mod_to_j2000(jd_utc + 69.184 / 86400.0)
        return _mul(m, r), _mul(m, v)


__all__ = ["TleObject", "precession_mod_to_j2000", "jday"]
