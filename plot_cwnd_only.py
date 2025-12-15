#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import glob
import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ===================== KONFIGURASI USER =====================

LOG_ROOT     = "logs"       # root folder log
OUT_DIR      = "fig-cwnd"   # folder output gambar khusus cwnd
SIM_TMAX     = 30.0         # x-axis maksimum (detik)
RESAMPLE_DT  = 0.1          # resolusi waktu cwnd (detik) → 0.1 s
ZOOM_TMAX    = 5.0          # batas zoom untuk fase startup

os.makedirs(OUT_DIR, exist_ok=True)

# ============================================================
# HELPER: cari file cwnd-bbr.csv di satu folder run
# ============================================================

def find_cwnd_file(run_dir: str):
    """
    Mencari file cwnd di dalam run_dir, prioritas:
      - cwnd-bbr.csv
      - cwnd.csv
    """
    candidates = [
        os.path.join(run_dir, "cwnd-bbr.csv"),
        os.path.join(run_dir, "cwnd.csv"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None

# ============================================================
# HELPER: baca cwnd dan resample per 0.1 s (step function)
# ============================================================

def load_and_resample_cwnd(csv_path: str,
                           sim_tmax: float = SIM_TMAX,
                           dt: float = RESAMPLE_DT):
    """
    Baca cwnd-bbr.csv dan resample ke grid waktu seragam (step):
      - Time diambil dari kolom pertama yang namanya mulai dengan "time"
      - CwndBytes diambil dari kolom yang mengandung kata "cwnd"
      - Resample: untuk tiap t_grid ambil nilai cwnd terakhir yang time <= t_grid
    """
    df = pd.read_csv(csv_path)
    # rapikan nama kolom
    df.columns = [str(c).strip() for c in df.columns]

    # cari kolom Time dan cwnd
    tcol = None
    for c in df.columns:
        if c.lower().startswith("time"):
            tcol = c
            break
    if tcol is None:
        raise RuntimeError(f"Tidak menemukan kolom Time di {csv_path}")

    ccol = None
    for c in df.columns:
        if "cwnd" in c.lower():
            ccol = c
            break
    if ccol is None:
        # fallback: pakai kolom kedua
        non_time = [c for c in df.columns if c != tcol]
        if not non_time:
            raise RuntimeError(f"Tidak menemukan kolom cwnd di {csv_path}")
        ccol = non_time[0]

    # konversi numerik
    df[tcol] = pd.to_numeric(df[tcol], errors="coerce")
    df[ccol] = pd.to_numeric(df[ccol], errors="coerce")
    df = df.dropna(subset=[tcol, ccol]).sort_values(tcol)

    # clamp ke [0, sim_tmax]
    df = df[df[tcol] >= 0.0]
    df = df[df[tcol] <= sim_tmax + 1e-9]
    if df.empty:
        return None

    # grid waktu seragam: dari time_min sampai sim_tmax
    t_min = float(df[tcol].min())
    t_max = min(float(df[tcol].max()), sim_tmax)

    # kalau t_min > 0, kita mulai grid dari 0.0 supaya grafik "lengkap"
    grid_start = 0.0
    t_grid = np.arange(grid_start, t_max + dt * 0.5, dt)

    # values asli
    t_orig = df[tcol].to_numpy()
    c_orig = df[ccol].to_numpy()

    # untuk tiap t_grid, ambil cwnd terakhir dengan time <= t_grid
    # pakai searchsorted biar cepat
    idx = np.searchsorted(t_orig, t_grid, side="right") - 1

    # untuk t_grid sebelum sampel pertama (idx < 0), set cwnd=0
    idx[idx < 0] = -1

    c_resampled = np.zeros_like(t_grid, dtype=float)
    mask_valid = idx >= 0
    c_resampled[mask_valid] = c_orig[idx[mask_valid]]

    out = pd.DataFrame({"Time": t_grid, "CwndBytes": c_resampled})
    return out

# ============================================================
# HELPER: nama file output dan judul grafik
# ============================================================

def make_slug_from_run_dir(run_dir: str) -> str:
    """
    Buat slug sederhana dari nama folder:
      logs/usk-btsA-titikA-bbr-5Mb  -> usk-btsA-titikA-bbr-5Mb
      logs/2025-12-04_15-04-11      -> 2025-12-04_15-04-11
    """
    name = os.path.basename(run_dir.rstrip("/"))
    # ganti karakter aneh jadi '-'
    slug = re.sub(r"[^a-zA-Z0-9_\-]+", "-", name)
    return slug

def make_title_from_run_dir(run_dir: str) -> str:
    """
    Judul human-readable untuk grafik
    """
    name = os.path.basename(run_dir.rstrip("/"))
    return f"cwnd BBR - {name}"

# ============================================================
# PLOTTER: full dan zoom
# ============================================================

def plot_cwnd_for_run(run_dir: str):
    csv_path = find_cwnd_file(run_dir)
    if not csv_path:
        print(f"[SKIP] {run_dir}: tidak ada cwnd-bbr.csv/cwnd.csv")
        return

    try:
        df = load_and_resample_cwnd(csv_path)
    except Exception as e:
        print(f"[WARN] gagal baca/resample cwnd di {csv_path}: {e}")
        return

    if df is None or df.empty:
        print(f"[SKIP] {run_dir}: cwnd kosong")
        return

    slug  = make_slug_from_run_dir(run_dir)
    title = make_title_from_run_dir(run_dir)

    # --------- FULL 0..SIM_TMAX ---------
    plt.figure()
    plt.step(df["Time"], df["CwndBytes"], where="post")
    plt.xlabel("Time (s)")
    plt.ylabel("cwnd (bytes)")
    plt.title(title + " (full)")
    plt.grid(True, linestyle=":")
    plt.xlim(0.0, SIM_TMAX)

    ymax = float(df["CwndBytes"].max())
    plt.ylim(0.0, ymax * 1.1 if ymax > 0 else 1.0)

    out_full = os.path.join(OUT_DIR, f"{slug}_cwnd_full.png")
    plt.savefig(out_full, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"[OK] saved {out_full}")

    # --------- ZOOM 0..ZOOM_TMAX ---------
    df_zoom = df[df["Time"] <= ZOOM_TMAX + 1e-9].copy()
    if not df_zoom.empty:
        plt.figure()
        plt.step(df_zoom["Time"], df_zoom["CwndBytes"], where="post")
        plt.xlabel("Time (s)")
        plt.ylabel("cwnd (bytes)")
        plt.title(title + f" (zoom 0–{ZOOM_TMAX} s)")
        plt.grid(True, linestyle=":")
        plt.xlim(0.0, ZOOM_TMAX)

        ymax_z = float(df_zoom["CwndBytes"].max())
        plt.ylim(0.0, ymax_z * 1.1 if ymax_z > 0 else 1.0)

        out_zoom = os.path.join(OUT_DIR, f"{slug}_cwnd_zoom.png")
        plt.savefig(out_zoom, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[OK] saved {out_zoom}")
    else:
        print(f"[INFO] {run_dir}: tidak ada sampel cwnd di <= {ZOOM_TMAX}s (zoom dilewati)")

# ============================================================
# MAIN
# ============================================================

def main():
    print(f"[INFO] scan folder '{LOG_ROOT}' untuk cwnd-bbr.csv ...")
    run_dirs = [p for p in glob.glob(os.path.join(LOG_ROOT, "*")) if os.path.isdir(p)]
    if not run_dirs:
        print("[INFO] tidak ada subfolder di logs/")
        return

    # Biar urut
    run_dirs = sorted(run_dirs)

    count = 0
    for run_dir in run_dirs:
        print(f"[INFO] proses {run_dir} ...")
        plot_cwnd_for_run(run_dir)
        count += 1

    print(f"[DONE] proses {count} folder. Output di '{OUT_DIR}/'")

if __name__ == "__main__":
    main()
