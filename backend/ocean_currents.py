"""Parametrisch 2D Gyre-model voor zeestromingen en SST-anomalieën (Fase 1)."""

from __future__ import annotations

from dataclasses import dataclass, fields
import math

import numpy as np
from scipy.ndimage import gaussian_filter


# Fysieke referentieschaal (km) die de dimensieloze Stommel-stroomfunctie
# omzet naar stroomsnelheden in m/s bij gyre_speed_scale_ms = 1.0.
REFERENCE_GYRE_LENGTH_KM = 600.0
SECONDS_PER_DAY = 86_400.0


@dataclass(frozen=True)
class OceanCurrentsConfig:
    """Configuratie voor 2D parametrische zeestromingen in de klimaatlaag."""

    enabled: bool = False
    western_boundary_width: float = 0.16      # Smalle westrand = sterke Golfstroom
    subtropical_strength: float = 1.0         # Relatieve sterkte subtropische gyres
    subpolar_strength: float = 0.55           # Relatieve sterkte subpolaire gyres
    gyre_speed_scale_ms: float = 1.1          # Expliciete snelheidsschaal voor gyres (m/s)
    circumpolar_speed_ms: float = 0.45        # Enige oostwaartse drift in landvrije banden (m/s)
    max_current_speed_ms: float = 1.8         # Harde bovengrens op gecombineerde snelheid (m/s)
    min_basin_width_km: float = 200.0         # Minimum bekkenbreedte voor een gyre (km)
    min_basin_area_km2: float = 25_000.0      # Minimum bekkenoppervlak (km²)
    psi_smoothing_km: float = 30.0            # Fysieke gladstrijkstraal rond eilanden/kapen (km)
    advection_duration_days: float = 15.0     # Fysieke simulatieduur warmtetransport (dagen)
    sst_relaxation_days: float = 7.0          # Fysieke terugkoppelingstijd naar basis-SST (dagen)
    thermal_diffusivity_m2_s: float = 1.2e4   # Laterale thermische menging (m²/s)
    max_sst_anomaly_c: float = 7.5            # Begrenzing op |SST_anom| in °C
    coastal_land_coupling: float = 0.35       # Fractie van SST_anom die kustlucht beïnvloedt
    coastal_bleed_km: float = 28.0            # Fysieke verspreidingsstraal naar kustcellen (km)

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("ocean_currents.enabled must be a boolean")
        for parameter in fields(self):
            if parameter.name != "enabled" and not math.isfinite(getattr(self, parameter.name)):
                raise ValueError(f"ocean_currents.{parameter.name} must be finite")
        if not 0.03 <= self.western_boundary_width <= 0.45:
            raise ValueError("western_boundary_width must be between 0.03 and 0.45")
        if self.subtropical_strength < 0 or self.subpolar_strength < 0:
            raise ValueError("gyre strengths cannot be negative")
        if self.gyre_speed_scale_ms < 0:
            raise ValueError("gyre_speed_scale_ms cannot be negative")
        if self.circumpolar_speed_ms < 0:
            raise ValueError("circumpolar_speed_ms cannot be negative")
        if self.max_current_speed_ms < 0:
            raise ValueError("max_current_speed_ms cannot be negative")
        if self.min_basin_width_km <= 0:
            raise ValueError("min_basin_width_km must be positive")
        if self.min_basin_area_km2 <= 0:
            raise ValueError("min_basin_area_km2 must be positive")
        if self.psi_smoothing_km < 0:
            raise ValueError("psi_smoothing_km cannot be negative")
        if self.advection_duration_days < 0:
            raise ValueError("advection_duration_days cannot be negative")
        if self.sst_relaxation_days <= 0:
            raise ValueError("sst_relaxation_days must be positive")
        if self.thermal_diffusivity_m2_s < 0:
            raise ValueError("thermal_diffusivity_m2_s cannot be negative")
        if self.max_sst_anomaly_c < 0:
            raise ValueError("max_sst_anomaly_c cannot be negative")
        if not 0 <= self.coastal_land_coupling <= 1:
            raise ValueError("coastal_land_coupling must be in [0, 1]")
        if self.coastal_bleed_km < 0:
            raise ValueError("coastal_bleed_km cannot be negative")


@dataclass(frozen=True)
class OceanCurrentsResult:
    """Uitvoervelden van de 2D-zeestromingenlaag (alle 2D-arrays met shape (H, W))."""

    current_u_ms: np.ndarray
    current_v_ms: np.ndarray
    current_speed_ms: np.ndarray
    sst_anomaly_c: np.ndarray
    gyre_streamfunction: np.ndarray
    basin_id: np.ndarray


def empty_ocean_currents(shape: tuple[int, int]) -> OceanCurrentsResult:
    """Retourneert exacte nulvelden wanneer ocean_currents.enabled == False."""
    zeros_f = np.zeros(shape, dtype=np.float32)
    zeros_i = np.zeros(shape, dtype=np.int32)
    return OceanCurrentsResult(
        current_u_ms=zeros_f.copy(),
        current_v_ms=zeros_f.copy(),
        current_speed_ms=zeros_f.copy(),
        sst_anomaly_c=zeros_f.copy(),
        gyre_streamfunction=zeros_f.copy(),
        basin_id=zeros_i,
    )


def _passes_for_radius_km(radius_km: float, cell_km: float, max_passes: int = 48) -> int:
    """Zet een fysieke gladstrijkstraal (km) om in een resolutie-onafhankelijk aantal passes."""
    if radius_km <= 0.0 or cell_km <= 0.0:
        return 0
    passes = int(round(4.0 * (radius_km / cell_km) ** 2))
    return max(1, min(max_passes, passes))


def _label_periodic_basins(ocean_mask: np.ndarray, min_cells: int) -> np.ndarray:
    """Labelt aaneengesloten oceaanbekkens (inclusief oost-west wrap) in pure NumPy."""
    h, w = ocean_mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    next_id = 1

    for r in range(h):
        row = ocean_mask[r]
        if not np.any(row):
            continue
        padded = np.concatenate(([False], row, [False]))
        edges = np.diff(padded.astype(np.int8))
        starts = np.where(edges == 1)[0]
        ends = np.where(edges == -1)[0]
        for s, e in zip(starts, ends):
            labels[r, s:e] = next_id
            next_id += 1

    if next_id == 1:
        return labels

    parent = np.arange(next_id, dtype=np.int32)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    top = labels[:-1, :]
    bot = labels[1:, :]
    v_touch = (top > 0) & (bot > 0) & (top != bot)
    if np.any(v_touch):
        pairs = np.unique(np.column_stack((top[v_touch], bot[v_touch])), axis=0)
        for a, b in pairs:
            union(int(a), int(b))

    left = labels[:, 0]
    right = labels[:, -1]
    h_wrap = (left > 0) & (right > 0) & (left != right)
    if np.any(h_wrap):
        pairs = np.unique(np.column_stack((left[h_wrap], right[h_wrap])), axis=0)
        for a, b in pairs:
            union(int(a), int(b))

    lut = np.array([find(i) for i in range(next_id)], dtype=np.int32)
    labels = lut[labels]

    counts = np.bincount(labels.ravel())
    keep = counts >= min_cells
    keep[0] = False
    remap = np.zeros_like(counts, dtype=np.int32)
    remap[keep] = np.arange(1, int(np.count_nonzero(keep)) + 1, dtype=np.int32)
    return remap[labels]


def _stommel_profile(x: np.ndarray, delta_w: float) -> np.ndarray:
    """Genormaliseerd westelijk geïntensiveerd profiel g(x) op x in [0, 1]."""
    d = max(0.03, min(0.45, delta_w))
    c = 1.0 - np.exp(-1.0 / d)
    raw = 1.0 - np.exp(-x / d) - x * c
    x_peak = -d * np.log(d * c)
    peak = max(1e-6, float(1.0 - np.exp(-x_peak / d) - x_peak * c))
    return np.clip(raw / peak, 0.0, 1.0)


def _meridional_gyre_weight(lat_deg: np.ndarray, cfg: OceanCurrentsConfig) -> np.ndarray:
    """Breedtegraadprofiel en draairichting per zone (subtropisch & subpolair)."""
    abs_lat = np.abs(lat_deg)
    hemi = np.sign(lat_deg)
    weight = np.zeros_like(lat_deg, dtype=np.float64)

    subtrop = (abs_lat >= 5.0) & (abs_lat < 45.0)
    eta_st = (abs_lat[subtrop] - 5.0) / 40.0
    weight[subtrop] = hemi[subtrop] * cfg.subtropical_strength * np.sin(np.pi * eta_st)

    subpol = (abs_lat >= 45.0) & (abs_lat <= 72.0)
    eta_sp = (abs_lat[subpol] - 45.0) / 27.0
    weight[subpol] = -hemi[subpol] * cfg.subpolar_strength * np.sin(np.pi * eta_sp)

    return weight


def _build_streamfunction(
    basin_id: np.ndarray,
    lat_deg: np.ndarray,
    cfg: OceanCurrentsConfig,
    *,
    cell_width_km: float,
    cell_height_km: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Construeert de 2D Stommel-stroomfunctie psi en markeert landvrije breedtebanden."""
    h, w = basin_id.shape
    psi = np.zeros((h, w), dtype=np.float64)
    open_row_mask = np.zeros(h, dtype=bool)
    lat_weight = _meridional_gyre_weight(lat_deg, cfg)
    active_ocean = basin_id > 0

    min_width_cells = max(2, int(round(cfg.min_basin_width_km / max(cell_width_km, 1e-6))))

    for r in range(h):
        row_ocean = active_ocean[r]
        if not np.any(row_ocean):
            continue
        if np.all(row_ocean):
            open_row_mask[r] = True
            continue

        land_idx = int(np.argmax(~row_ocean))
        rolled = np.roll(row_ocean, -land_idx)

        padded = np.concatenate(([False], rolled, [False]))
        edges = np.diff(padded.astype(np.int8))
        starts = np.where(edges == 1)[0]
        ends = np.where(edges == -1)[0]

        row_psi = np.zeros(w, dtype=np.float64)
        for s, e in zip(starts, ends):
            seg_len = int(e - s)
            if seg_len < min_width_cells:
                continue
            seg_width_km = seg_len * cell_width_km
            width_scale = min(1.0, seg_width_km / max(1.0, 2.0 * cfg.min_basin_width_km))
            x = (np.arange(seg_len, dtype=np.float64) + 0.5) / seg_len
            row_psi[s:e] = width_scale * _stommel_profile(x, cfg.western_boundary_width)

        psi[r] = np.roll(row_psi, land_idx) * lat_weight[r]

    mean_cell_km = 0.5 * (cell_width_km + cell_height_km)
    smoothing_passes = _passes_for_radius_km(cfg.psi_smoothing_km, mean_cell_km)
    for _ in range(smoothing_passes):
        psi_n = np.empty_like(psi)
        psi_s = np.empty_like(psi)
        psi_n[1:] = psi[:-1]
        psi_n[0] = psi[0]
        psi_s[:-1] = psi[1:]
        psi_s[-1] = psi[-1]
        psi_e = np.roll(psi, -1, axis=1)
        psi_w = np.roll(psi, 1, axis=1)

        psi = 0.5 * psi + 0.125 * (psi_n + psi_s + psi_e + psi_w)
        psi[~active_ocean] = 0.0

    return psi, open_row_mask


def _velocity_from_streamfunction(
    psi: np.ndarray,
    active_ocean: np.ndarray,
    open_row_mask: np.ndarray,
    lat_deg: np.ndarray,
    cfg: OceanCurrentsConfig,
    *,
    cell_width_km: float,
    cell_height_km: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Leidt snelheidsveld (u oostwaarts, v noordwaarts) af met vaste fysieke schaal en eind-cap."""
    lat_1d = lat_deg[:, 0] if lat_deg.ndim == 2 else lat_deg
    north_is_top = bool(lat_1d[0] > lat_1d[-1])

    # Fysieke gradiënten in km^-1 zodat snelheden onafhankelijk blijven van rasterresolutie
    dx_km = max(cell_width_km, 1e-6)
    dy_km = max(cell_height_km, 1e-6)
    dpsi_dx_km = 0.5 * (np.roll(psi, -1, axis=1) - np.roll(psi, 1, axis=1)) / dx_km
    cos_lat = np.clip(np.cos(np.deg2rad(lat_deg)), 0.25, 1.0)

    dpsi_drow = np.zeros_like(psi)
    dpsi_drow[1:-1] = 0.5 * (psi[2:] - psi[:-2])
    dpsi_drow[0] = psi[1] - psi[0]
    dpsi_drow[-1] = psi[-1] - psi[-2]
    dpsi_dy_north_km = (-dpsi_drow if north_is_top else dpsi_drow) / dy_km

    # 1. Gyre-stroming met expliciete, vaste snelheidsschaal (geen percentiel-oprekking)
    velocity_factor = REFERENCE_GYRE_LENGTH_KM * cfg.gyre_speed_scale_ms
    u = -dpsi_dy_north_km * velocity_factor
    v = (dpsi_dx_km / cos_lat) * velocity_factor

    # 2. Enige geconfigureerde circumpolaire drift op landvrije breedtebanden
    if np.any(open_row_mask) and cfg.circumpolar_speed_ms > 0.0:
        abs_lat = np.abs(lat_deg)
        acc_profile = np.exp(-0.5 * ((abs_lat - 52.0) / 10.0) ** 2) * cfg.circumpolar_speed_ms
        u[open_row_mask] += acc_profile[open_row_mask]

    u[~active_ocean] = 0.0
    v[~active_ocean] = 0.0

    # 3. Harde eind-cap op de gecombineerde stroming
    if cfg.max_current_speed_ms == 0.0:
        u.fill(0.0)
        v.fill(0.0)
    else:
        speed = np.hypot(u, v)
        excess = speed > cfg.max_current_speed_ms
        if np.any(excess):
            cap = cfg.max_current_speed_ms / speed[excess]
            u[excess] *= cap
            v[excess] *= cap

    return u, v


def _advect_sst_anomaly(
    base_sst_c: np.ndarray,
    u_ms: np.ndarray,
    v_ms: np.ndarray,
    ocean_mask: np.ndarray,
    lat_deg: np.ndarray,
    cfg: OceanCurrentsConfig,
    *,
    cell_width_km: float,
    cell_height_km: float,
) -> np.ndarray:
    """Berekent SST-anomalie via resolutie-onafhankelijke upwind-advectie in fysieke tijdstappen."""
    if cfg.advection_duration_days <= 0.0 or not np.any(ocean_mask):
        return np.zeros_like(base_sst_c, dtype=np.float64)

    t = base_sst_c.astype(np.float64, copy=True)
    t_base = base_sst_c.astype(np.float64, copy=False)

    lat_1d = lat_deg[:, 0] if lat_deg.ndim == 2 else lat_deg
    north_is_top = bool(lat_1d[0] > lat_1d[-1])

    dx_m = max(cell_width_km * 1000.0, 1.0)
    dy_m = max(cell_height_km * 1000.0, 1.0)
    v_row_ms = -v_ms if north_is_top else v_ms

    total_time_s = cfg.advection_duration_days * SECONDS_PER_DAY
    tau_s = cfg.sst_relaxation_days * SECONDS_PER_DAY
    kh = cfg.thermal_diffusivity_m2_s

    # All three terms remove weight from the center cell in the same update.
    # Keep the combined weight below one so each step is a convex average.
    max_adv_rate = float(np.max(np.abs(u_ms) / dx_m + np.abs(v_row_ms) / dy_m))
    diffusion_rate = 2.0 * kh * (1.0 / dx_m**2 + 1.0 / dy_m**2)
    dt_max = 0.9 / (max_adv_rate + diffusion_rate + 1.0 / tau_s)
    steps = max(1, int(math.ceil(total_time_s / dt_max)))
    dt = total_time_s / steps

    cfl_x = u_ms * (dt / dx_m)
    cfl_y = v_row_ms * (dt / dy_m)
    diff_x = kh * dt / (dx_m * dx_m)
    diff_y = kh * dt / (dy_m * dy_m)
    relax_step = dt / tau_s

    ocean_e = np.roll(ocean_mask, -1, axis=1)
    ocean_w = np.roll(ocean_mask, 1, axis=1)
    ocean_n = np.zeros_like(ocean_mask)
    ocean_s = np.zeros_like(ocean_mask)
    ocean_n[1:] = ocean_mask[:-1]
    ocean_s[:-1] = ocean_mask[1:]

    u_pos = np.maximum(cfl_x, 0.0)
    u_neg = np.minimum(cfl_x, 0.0)
    v_pos = np.maximum(cfl_y, 0.0)
    v_neg = np.minimum(cfl_y, 0.0)

    for _ in range(steps):
        t_e = np.roll(t, -1, axis=1)
        t_w = np.roll(t, 1, axis=1)
        t_n = np.empty_like(t)
        t_s = np.empty_like(t)
        t_n[1:] = t[:-1]
        t_n[0] = t[0]
        t_s[:-1] = t[1:]
        t_s[-1] = t[-1]

        adv_x = (
            u_pos * np.where(ocean_w, t - t_w, 0.0)
            + u_neg * np.where(ocean_e, t_e - t, 0.0)
        )
        adv_y = (
            v_pos * np.where(ocean_n, t - t_n, 0.0)
            + v_neg * np.where(ocean_s, t_s - t, 0.0)
        )
        diff = (
            diff_x * (np.where(ocean_e, t_e - t, 0.0) + np.where(ocean_w, t_w - t, 0.0))
            + diff_y * (np.where(ocean_n, t_n - t, 0.0) + np.where(ocean_s, t_s - t, 0.0))
        )

        t_next = t - (adv_x + adv_y) + diff + relax_step * (t_base - t)
        t = np.where(ocean_mask, t_next, t_base)

    anomaly = np.where(ocean_mask, t - t_base, 0.0)
    return np.clip(anomaly, -cfg.max_sst_anomaly_c, cfg.max_sst_anomaly_c)


def compute_coastal_sst_bleed(
    sst_anomaly_c: np.ndarray,
    ocean_mask: np.ndarray,
    continentality: np.ndarray,
    coupling: float,
    *,
    bleed_km: float = 28.0,
    cell_width_km: float = 25.0,
    cell_height_km: float = 25.0,
) -> np.ndarray:
    """Verspreidt oceaan-SST-anomalieën resolutie-onafhankelijk naar nabijgelegen kustland."""
    if coupling <= 0.0 or bleed_km <= 0.0 or not np.any(ocean_mask):
        return np.zeros_like(sst_anomaly_c, dtype=np.float64)

    ocean_bool = np.asarray(ocean_mask, dtype=bool)
    bleed = gaussian_filter(
        np.where(ocean_bool, sst_anomaly_c.astype(np.float64), 0.0),
        sigma=(bleed_km / cell_height_km, bleed_km / cell_width_km),
        mode=("nearest", "wrap"),
    )

    coastal_weight = coupling * (1.0 - np.clip(continentality, 0.0, 1.0)) ** 2
    return np.where(ocean_bool, 0.0, bleed * coastal_weight)


def compute_ocean_currents(
    ocean_mask: np.ndarray,
    lat_deg: np.ndarray,
    base_sst_c: np.ndarray,
    config: OceanCurrentsConfig,
    *,
    cell_width_km: float = 25.0,
    cell_height_km: float = 25.0,
) -> OceanCurrentsResult:
    """Hoofdfunctie voor Fase 1: berekent 2D-gyres en SST-anomalieën op het wereldgrid."""
    if not config.enabled:
        return empty_ocean_currents(ocean_mask.shape)

    ocean_bool = np.asarray(ocean_mask, dtype=bool)
    lat_2d = np.broadcast_to(np.asarray(lat_deg, dtype=np.float64), ocean_bool.shape)

    cell_area_km2 = max(cell_width_km * cell_height_km, 1e-6)
    min_basin_cells = max(1, int(round(config.min_basin_area_km2 / cell_area_km2)))
    basin_id = _label_periodic_basins(ocean_bool, min_cells=min_basin_cells)
    active_ocean = basin_id > 0

    psi, open_row_mask = _build_streamfunction(
        basin_id,
        lat_2d,
        config,
        cell_width_km=cell_width_km,
        cell_height_km=cell_height_km,
    )
    u_ms, v_ms = _velocity_from_streamfunction(
        psi,
        active_ocean,
        open_row_mask,
        lat_2d,
        config,
        cell_width_km=cell_width_km,
        cell_height_km=cell_height_km,
    )
    sst_anom = _advect_sst_anomaly(
        base_sst_c,
        u_ms,
        v_ms,
        ocean_bool,
        lat_2d,
        config,
        cell_width_km=cell_width_km,
        cell_height_km=cell_height_km,
    )

    speed_ms = np.hypot(u_ms, v_ms)
    return OceanCurrentsResult(
        current_u_ms=u_ms.astype(np.float32),
        current_v_ms=v_ms.astype(np.float32),
        current_speed_ms=speed_ms.astype(np.float32),
        sst_anomaly_c=sst_anom.astype(np.float32),
        gyre_streamfunction=psi.astype(np.float32),
        basin_id=basin_id.astype(np.int32),
    )
