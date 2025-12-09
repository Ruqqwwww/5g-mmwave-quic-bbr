#!/usr/bin/env python3
"""
plot-bbr-matplotlib.py
Reads ns-3 log files from ~/ns3-mmwave/log-bbr/ and creates smoothed plots
Saves PNGs to ~/ns3-mmwave/grafik-penelitian/
"""
import os
import math
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

HOME = os.path.expanduser("~")
LOGDIR = os.path.join(HOME, "ns3-mmwave", "log-bbr")
OUTDIR = os.path.join(HOME, "ns3-mmwave", "grafik-penelitian")
os.makedirs(OUTDIR, exist_ok=True)

# filenames observed in your folder
F_THR_TIME = os.path.join(LOGDIR, "throughput-log.csv")
F_THR_DIST = os.path.join(LOGDIR, "throughput-distance-log.csv")
F_QUEUE    = os.path.join(LOGDIR, "queue-size-log.csv")
F_LATENCY  = os.path.join(LOGDIR, "latency-log.csv")
F_CWND     = os.path.join(LOGDIR, "cwnd-log.csv")
F_UEPOS    = os.path.join(LOGDIR, "ue-position-log.csv")

# smoothing windows (in samples). Adjust if needed.
WINDOW_TIME = 11   # odd nicer; moving-average window for time-series
WINDOW_DIST = 21   # smoothing when plotting vs distance
DIST_BIN_SIZE = 5  # meters for bin aggregation (set 0 to skip binning)

def moving_avg(series, window):
    if window <= 1:
        return series
    return series.rolling(window=window, center=True, min_periods=1).mean()

def try_read_csv(path):
    if not os.path.exists(path):
        return None
    try:
        df = pd.read_csv(path, comment='#', header=0)
        return df
    except Exception as e:
        print(f"Failed to read {path}: {e}")
        return None

def plot_throughput_time():
    df = try_read_csv(F_THR_TIME)
    if df is None:
        print("throughput time file not found, skipping time plot.")
        return
    if df.shape[1] < 2:
        print("throughput time file has <2 columns; skipping.")
        return
    t = pd.to_numeric(df.iloc[:,0], errors='coerce')
    thr = pd.to_numeric(df.iloc[:,1], errors='coerce').fillna(0.0)
    thr_s = moving_avg(thr, WINDOW_TIME)

    plt.figure(figsize=(12,4))
    plt.plot(t, thr, alpha=0.25, label="raw samples")
    plt.plot(t, thr_s, lw=1.8, label=f"moving avg (w={WINDOW_TIME})", color='#2ca02c')
    plt.title("BBR Throughput vs Time (smoothed)")
    plt.xlabel("Time (s)")
    plt.ylabel("Throughput (Mbps)")
    plt.grid(alpha=0.4)
    plt.legend()
    out = os.path.join(OUTDIR, "bbr-throughput-time-smoothed.png")
    plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
    print("Saved:", out)

def plot_throughput_vs_distance():
    df = try_read_csv(F_THR_DIST)
    if df is None:
        print("throughput-distance file not found, skipping distance plot.")
        return
    # try to find columns
    cols = [c.strip() for c in df.columns]
    df.columns = cols
    # best-effort detection
    dist_col = None
    thr_col = None
    for c in cols:
        lower = c.lower()
        if "distance" in lower: dist_col = c
        if "throughput" in lower and ("mbps" in lower or "throughput" in lower): thr_col = c
    if dist_col is None and df.shape[1] >= 4:
        dist_col = df.columns[3]
    if thr_col is None and df.shape[1] >= 5:
        thr_col = df.columns[4]
    if dist_col is None or thr_col is None:
        print("Could not find Distance or Throughput columns in", F_THR_DIST)
        print("Columns:", cols)
        return

    df = df[[dist_col, thr_col]].dropna()
    df[dist_col] = pd.to_numeric(df[dist_col], errors='coerce')
    df[thr_col] = pd.to_numeric(df[thr_col], errors='coerce').fillna(0.0)
    df = df.sort_values(dist_col).reset_index(drop=True)
    thr_s = moving_avg(df[thr_col], WINDOW_DIST)

    # If binning enabled -> median per bin then smooth
    if DIST_BIN_SIZE and DIST_BIN_SIZE > 0:
        maxd = float(math.ceil(df[dist_col].max() / DIST_BIN_SIZE) * DIST_BIN_SIZE)
        bins = np.arange(0, maxd + DIST_BIN_SIZE, DIST_BIN_SIZE)
        df['bin'] = pd.cut(df[dist_col], bins, right=False)
        agg = df.groupby('bin')[thr_col].median().reset_index()
        if agg.shape[0] > 0:
            bin_centers = [ (interval.left + interval.right)/2.0 for interval in agg['bin'] ]
            thr_bin = pd.Series(agg[thr_col].values)
            thr_bin_s = moving_avg(thr_bin, max(3, int(WINDOW_DIST/2)))
            plt.figure(figsize=(10,5))
            plt.scatter(df[dist_col], df[thr_col], s=12, alpha=0.25, label='samples', color='#2ca02c')
            plt.plot(df[dist_col], thr_s, lw=1.2, color='black', label=f'smoothed (samples, w={WINDOW_DIST})')
            plt.plot(bin_centers, thr_bin_s, lw=2.0, color='tab:blue', label=f'bin median (bin={DIST_BIN_SIZE}m) + sma')
            plt.title("Throughput vs Distance (smoothed & binned)")
            plt.xlabel("Distance (m)")
            plt.ylabel("Throughput (Mbps)")
            plt.grid(alpha=0.3)
            plt.legend()
            out = os.path.join(OUTDIR, "bbr-throughput-vs-distance-smoothed-binned.png")
            plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
            print("Saved:", out)
            return
    # fallback plain scatter + smoothed line
    plt.figure(figsize=(10,5))
    plt.scatter(df[dist_col], df[thr_col], s=12, alpha=0.25, label='samples', color='#2ca02c')
    plt.plot(df[dist_col], thr_s, lw=1.6, color='black', label=f'smoothed (w={WINDOW_DIST})')
    plt.title("Throughput vs Distance (smoothed)")
    plt.xlabel("Distance (m)")
    plt.ylabel("Throughput (Mbps)")
    plt.grid(alpha=0.3)
    plt.legend()
    out = os.path.join(OUTDIR, "bbr-throughput-vs-distance-smoothed.png")
    plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
    print("Saved:", out)

def plot_queue_latency_cwnd():
    # Queue size
    dfq = try_read_csv(F_QUEUE)
    if dfq is not None and dfq.shape[1] >= 2:
        t = pd.to_numeric(dfq.iloc[:,0], errors='coerce')
        q = pd.to_numeric(dfq.iloc[:,1], errors='coerce').fillna(0.0)
        q_s = moving_avg(q, WINDOW_TIME)
        plt.figure(figsize=(10,3))
        plt.plot(t, q, alpha=0.25, label='raw')
        plt.plot(t, q_s, lw=1.4, label='smoothed')
        plt.title("Queue size (bytes)")
        plt.xlabel("Time (s)"); plt.ylabel("Bytes")
        plt.grid(alpha=0.3); plt.legend()
        out = os.path.join(OUTDIR, "bbr-queue-size-smoothed.png")
        plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
        print("Saved:", out)
    else:
        print("No queue file or unexpected format:", F_QUEUE)

    # Latency
    dfl = try_read_csv(F_LATENCY)
    if dfl is not None and dfl.shape[1] >= 2:
        t = pd.to_numeric(dfl.iloc[:,0], errors='coerce')
        lat = pd.to_numeric(dfl.iloc[:,1], errors='coerce').fillna(0.0)
        lat_s = moving_avg(lat, WINDOW_TIME)
        plt.figure(figsize=(10,3))
        plt.plot(t, lat, alpha=0.25, label='raw')
        plt.plot(t, lat_s, lw=1.4, label='smoothed')
        plt.title("Latency (ms) per interval")
        plt.xlabel("Time (s)"); plt.ylabel("ms")
        plt.grid(alpha=0.3); plt.legend()
        out = os.path.join(OUTDIR, "bbr-latency-smoothed.png")
        plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
        print("Saved:", out)
    else:
        print("No latency file or unexpected format:", F_LATENCY)

    # CWND
    dfc = try_read_csv(F_CWND)
    if dfc is not None and dfc.shape[1] >= 3:
        t = pd.to_numeric(dfc.iloc[:,0], errors='coerce')
        cw = pd.to_numeric(dfc.iloc[:,2], errors='coerce').fillna(0.0)
        cw_s = moving_avg(cw, WINDOW_TIME)
        plt.figure(figsize=(10,3))
        plt.plot(t, cw, alpha=0.2, label='raw cwnd')
        plt.plot(t, cw_s, lw=1.4, label='smoothed')
        plt.title("TCP CWND (bytes)")
        plt.xlabel("Time (s)"); plt.ylabel("Bytes")
        plt.grid(alpha=0.3); plt.legend()
        out = os.path.join(OUTDIR, "bbr-cwnd-smoothed.png")
        plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
        print("Saved:", out)
    else:
        print("No cwnd file or unexpected format:", F_CWND)

def plot_ue_position():
    df = try_read_csv(F_UEPOS)
    if df is None:
        print("ue-position file not found, skipping.")
        return
    # expect Time,NodeId,PosX,PosY,PosZ,DistanceToEnb
    if df.shape[1] < 6:
        print("ue-position has unexpected columns; first rows:\n", df.head(3))
    df.iloc[:,0] = pd.to_numeric(df.iloc[:,0], errors='coerce')
    # plot distance over time (possible multiple UEs)
    try:
        time = df.iloc[:,0]
        nodecol = df.columns[1]
        distcol = df.columns[5] if df.shape[1] > 5 else df.columns[-1]
        for nodeid, g in df.groupby(nodecol):
            t = pd.to_numeric(g.iloc[:,0], errors='coerce')
            d = pd.to_numeric(g[distcol], errors='coerce')
            ds = moving_avg(d, max(3, WINDOW_TIME))
            plt.plot(t, ds, label=f'UE{nodeid}')
        plt.xlabel("Time (s)"); plt.ylabel("Distance to eNB (m)")
        plt.title("UE distance to eNB over time")
        plt.grid(alpha=0.3); plt.legend()
        out = os.path.join(OUTDIR, "bbr-ue-distance-over-time.png")
        plt.tight_layout(); plt.savefig(out, dpi=150); plt.close()
        print("Saved:", out)
    except Exception as e:
        print("Failed plotting ue positions:", e)

def main():
    plot_throughput_time()
    plot_throughput_vs_distance()
    plot_queue_latency_cwnd()
    plot_ue_position()
    print("All done. PNGs saved in:", OUTDIR)

if __name__ == "__main__":
    main()
