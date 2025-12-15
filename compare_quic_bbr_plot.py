#!/usr/bin/env python3
"""
plot_compare_quic_bbr.py

Improved plotting for QUIC vs BBR logs (throughput, queue bytes, queue pkts, cwnd, packetloss, jitter).
Usage:
    python3 plot_compare_quic_bbr.py --bbr_dir <dir> --quic_dir <dir> --out_dir <out>
Options:
    --smooth N     : moving-average window (int) for smoothing (default 0 = no smoothing)
    --quiet        : reduce console output
"""
import os
import argparse
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# Colors: BBR = blue, QUIC = orange
COLOR_BBR = '#1f77b4'
COLOR_QUIC = '#ff7f0e'

plt.rcParams.update({
    "figure.dpi": 150,
    "font.size": 11,
    "axes.grid": True,
    "grid.alpha": 0.25,
})


def ensure_dir(d):
    os.makedirs(d, exist_ok=True)


def find_csv_any(dirpath, patterns):
    """Find a CSV in a directory by exact name first, then fuzzy match."""
    if not dirpath:
        return None
    for p in patterns:
        candidate = os.path.join(dirpath, p)
        if os.path.exists(candidate):
            return candidate
    # fuzzy
    for root, _, files in os.walk(dirpath):
        for f in files:
            lf = f.lower()
            for pat in patterns:
                npat = pat.replace('-', '').replace('_', '').lower()
                if npat in lf.replace('-', '').replace('_', ''):
                    return os.path.join(root, f)
    return None


def read_throughput(path):
    if path is None:
        return None
    df = pd.read_csv(path)
    # choose throughput column
    tcol = None
    for c in df.columns:
        if 'throughput' in c.lower() or 'mbps' in c.lower():
            tcol = c; break
    if tcol is None and df.shape[1] >= 2:
        tcol = df.columns[-1]
    timecol = df.columns[0]
    if 'FlowId' in df.columns:
        agg = df.groupby(timecol)[tcol].sum().reset_index()
    else:
        agg = df[[timecol, tcol]].copy()
    agg.columns = ['time', 'throughput_mbps']
    agg = agg.sort_values('time').reset_index(drop=True)
    return agg


def read_generic_time_value(path, out_col='value'):
    if path is None:
        return None
    df = pd.read_csv(path)
    if df.shape[1] < 2:
        return None
    out = df.iloc[:, 0:2].copy()
    out.columns = ['time', out_col]
    out = out.sort_values('time').reset_index(drop=True)
    return out


def read_packetloss(path):
    """Return standardized packetloss df with columns: time,total_tx,lost,dTotal,dLost,loss_pct_interval,loss_pct_cum"""
    if path is None:
        return None
    df = pd.read_csv(path)
    if df.shape[1] < 2:
        return None
    timecol = df.columns[0]
    # heuristics for total_tx and lost
    total_col = None
    lost_col = None
    for c in df.columns:
        cl = c.lower()
        if 'total' in cl and ('tx' in cl or 'pack' in cl):
            total_col = c; break
    for c in df.columns:
        cl = c.lower()
        if 'lost' in cl or 'drop' in cl:
            lost_col = c; break
    # fallback: pick numeric columns after time
    if total_col is None or lost_col is None:
        numeric_cols = [c for c in df.columns[1:] if np.issubdtype(df[c].dtype, np.number)]
        if len(numeric_cols) >= 2:
            total_col = total_col or numeric_cols[0]
            lost_col = lost_col or numeric_cols[1]
    out = pd.DataFrame()
    out['time'] = df[timecol]
    out['total_tx'] = df[total_col].astype(float) if total_col is not None else 0.0
    out['lost'] = df[lost_col].astype(float) if lost_col is not None else 0.0
    out['dTotal'] = out['total_tx'].diff().fillna(out['total_tx']).clip(lower=0.0)
    out['dLost'] = out['lost'].diff().fillna(out['lost']).clip(lower=0.0)
    out['loss_pct_interval'] = np.where(out['dTotal'] > 0, (out['dLost'] / out['dTotal']) * 100.0, 0.0)
    out['loss_pct_cum'] = np.where(out['total_tx'] > 0, (out['lost'] / out['total_tx']) * 100.0, 0.0)
    return out


def read_jitter_from_latency(path):
    if path is None:
        return None
    df = pd.read_csv(path)
    if df.shape[1] < 2:
        return None
    timecol = df.columns[0]
    valcol = df.columns[1]
    out = pd.DataFrame()
    out['time'] = df[timecol]
    out['delay_ms'] = pd.to_numeric(df[valcol], errors='coerce').fillna(0.0)
    out = out.sort_values('time').reset_index(drop=True)
    out['jitter_inst'] = out['delay_ms'].diff().abs().fillna(0.0)
    out['jitter_rollstd'] = out['delay_ms'].rolling(window=10, min_periods=1).std().fillna(0.0)
    return out


def moving_average(s, w):
    if w is None or w <= 1:
        return s
    return s.rolling(window=w, min_periods=1).mean()


def compute_stats(arr):
    if arr is None or len(arr) == 0:
        return {}
    a = np.asarray(arr)
    return {
        'count': int(a.size),
        'mean': float(np.nanmean(a)),
        'median': float(np.nanmedian(a)),
        'p95': float(np.nanpercentile(a, 95)),
        'max': float(np.nanmax(a)),
    }


def plot_timeseries_two(a_df, b_df, a_col, b_col, outpath, a_label='BBR', b_label='QUIC',
                        a_color=COLOR_BBR, b_color=COLOR_QUIC, smooth=0, ylabel='', title=''):
    # merge on time outer and plot
    if a_df is None and b_df is None:
        return None
    if a_df is None:
        df = b_df.copy()
        df.columns = ['time', b_col] if b_df.shape[1] >= 2 else b_df.columns[:2]
        plt.figure(figsize=(10,3))
        plt.plot(df['time'], moving_average(df.iloc[:,1], smooth), color=b_color, label=b_label)
        plt.xlabel('Time (s)'); plt.ylabel(ylabel); plt.title(title); plt.legend()
        plt.tight_layout(); plt.savefig(outpath); plt.close()
        return df
    if b_df is None:
        df = a_df.copy()
        plt.figure(figsize=(10,3))
        plt.plot(df['time'], moving_average(df.iloc[:,1], smooth), color=a_color, label=a_label)
        plt.xlabel('Time (s)'); plt.ylabel(ylabel); plt.title(title); plt.legend()
        plt.tight_layout(); plt.savefig(outpath); plt.close()
        return df
    merged = pd.merge(a_df, b_df, on='time', how='outer', suffixes=('_a', '_b')).sort_values('time').fillna(0)
    t = merged['time']
    a_series = moving_average(merged.iloc[:, 1], smooth)
    b_series = moving_average(merged.iloc[:, 2], smooth) if merged.shape[1] > 2 else moving_average(merged.iloc[:, 1], smooth)
    plt.figure(figsize=(10,3))
    plt.plot(t, a_series, color=a_color, label=a_label, linewidth=1.5)
    plt.plot(t, b_series, color=b_color, label=b_label, linewidth=1.5)
    plt.xlabel('Time (s)')
    plt.ylabel(ylabel)
    plt.title(title)
    plt.legend(loc='upper right')
    plt.tight_layout()
    plt.savefig(outpath)
    plt.close()
    return merged


def plot_single(df, colname, outpath, color=COLOR_BBR, title='', ylabel='', smooth=0, kind='line'):
    if df is None:
        return
    x = df['time']
    y = moving_average(df[colname] if colname in df.columns else df.iloc[:,1], smooth)
    plt.figure(figsize=(10,3))
    if kind == 'step':
        plt.step(x, y, where='post', color=color)
    else:
        plt.plot(x, y, color=color)
    plt.xlabel('Time (s)')
    plt.ylabel(ylabel)
    plt.title(title)
    plt.tight_layout()
    plt.savefig(outpath)
    plt.close()


def plot_cdf(series, outpath, title='', xlabel='Value'):
    arr = np.sort(np.asarray(series[~np.isnan(series)])) if series is not None else np.array([])
    if arr.size == 0:
        return
    p = np.arange(1, arr.size+1) / arr.size
    plt.figure(figsize=(6,4))
    plt.plot(arr, p, color='black')
    plt.xlabel(xlabel); plt.ylabel('CDF'); plt.title(title)
    plt.tight_layout(); plt.savefig(outpath); plt.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--bbr_dir', required=True)
    p.add_argument('--quic_dir', required=True)
    p.add_argument('--out_dir', required=True)
    p.add_argument('--smooth', type=int, default=0, help='moving average window (samples)')
    p.add_argument('--quiet', action='store_true')
    args = p.parse_args()

    ensure_dir(args.out_dir)
    quiet = args.quiet

    # locate files
    bbr_th = find_csv_any(args.bbr_dir, ['throughput-bbr-log.csv', 'throughput-bbr.csv', 'throughput.csv'])
    quic_th = find_csv_any(args.quic_dir, ['throughput-quic-log.csv', 'throughput-quic.csv', 'throughput.csv'])

    bbr_qb = find_csv_any(args.bbr_dir, ['queue-bytes-bbr-log.csv', 'queue-bytes-bbr.csv', 'queue-bytes.csv', 'queue-size'])
    quic_qb = find_csv_any(args.quic_dir, ['queue-bytes-quic-log.csv', 'queue-bytes-quic.csv', 'queue-bytes.csv', 'queue-size'])

    bbr_cwnd = find_csv_any(args.bbr_dir, ['cwnd-bbr-log.csv', 'cwnd-bbr.csv', 'cwnd.csv'])
    quic_cwnd = find_csv_any(args.quic_dir, ['cwnd-quic-log.csv', 'cwnd-quic.csv', 'cwnd.csv'])

    bbr_pl = find_csv_any(args.bbr_dir, ['packetloss-bbr-log.csv', 'packetloss-bbr.csv', 'packetloss.csv'])
    quic_pl = find_csv_any(args.quic_dir, ['packetloss-quic-log.csv', 'packetloss-quic.csv', 'packetloss.csv'])

    bbr_lat = find_csv_any(args.bbr_dir, ['latency-bbr-log.csv', 'latency-bbr.csv', 'latency.csv'])
    quic_lat = find_csv_any(args.quic_dir, ['latency-quic-log.csv', 'latency-quic.csv', 'latency.csv'])

    if not quiet:
        print("Located files:")
        print("  bbr_th:", bbr_th)
        print("  quic_th:", quic_th)
        print("  bbr_qb:", bbr_qb)
        print("  quic_qb:", quic_qb)
        print("  bbr_cwnd:", bbr_cwnd)
        print("  bbr_pl:", bbr_pl)
        print("  quic_pl:", quic_pl)
        print("  bbr_lat:", bbr_lat)
        print("  quic_lat:", quic_lat)

    # read
    bbr_th_df = read_throughput(bbr_th)
    quic_th_df = read_throughput(quic_th)

    bbr_qb_df = read_generic_time_value(bbr_qb, out_col='value_brb')
    quic_qb_df = read_generic_time_value(quic_qb, out_col='value_quic')

    bbr_cwnd_df = read_generic_time_value(bbr_cwnd, out_col='cwnd_bytes') if bbr_cwnd else None
    quic_cwnd_df = read_generic_time_value(quic_cwnd, out_col='cwnd_bytes') if quic_cwnd else None

    bbr_pl_df = read_packetloss(bbr_pl)
    quic_pl_df = read_packetloss(quic_pl)

    bbr_j_df = read_jitter_from_latency(bbr_lat)
    quic_j_df = read_jitter_from_latency(quic_lat)

    stats = {'bbr': {}, 'quic': {}}

    # throughput overlay
    if bbr_th_df is not None or quic_th_df is not None:
        merged_th = plot_timeseries_two(bbr_th_df, quic_th_df, 'throughput_mbps', 'throughput_mbps',
                                       os.path.join(args.out_dir, 'throughput_bbr_vs_quic.png'),
                                       a_label='BBR', b_label='QUIC', a_color=COLOR_BBR, b_color=COLOR_QUIC,
                                       smooth=args.smooth, ylabel='Throughput (Mbps)', title='Throughput: BBR vs QUIC')
        if bbr_th_df is not None:
            stats['bbr']['throughput'] = compute_stats(bbr_th_df['throughput_mbps'].to_numpy())
        if quic_th_df is not None:
            stats['quic']['throughput'] = compute_stats(quic_th_df['throughput_mbps'].to_numpy())

    # queue overlay
    if bbr_qb_df is not None or quic_qb_df is not None:
        merged_q = plot_timeseries_two(bbr_qb_df, quic_qb_df, 'value_brb', 'value_quic',
                                       os.path.join(args.out_dir, 'queue_bytes_bbr_vs_quic.png'),
                                       a_label='BBR queue', b_label='QUIC queue', a_color=COLOR_BBR, b_color=COLOR_QUIC,
                                       smooth=args.smooth, ylabel='Queue bytes', title='Queue occupancy (bytes)')
        if bbr_qb_df is not None:
            stats['bbr']['queue_bytes'] = compute_stats(bbr_qb_df.iloc[:, 1].to_numpy())
        if quic_qb_df is not None:
            stats['quic']['queue_bytes'] = compute_stats(quic_qb_df.iloc[:, 1].to_numpy())

    # cwnd (BBR)
    if bbr_cwnd_df is not None:
        plot_single(bbr_cwnd_df, 'cwnd_bytes', os.path.join(args.out_dir, 'bbr_cwnd.png'),
                    color=COLOR_BBR, title='BBR cwnd over time', ylabel='cwnd (bytes)', smooth=args.smooth)
        stats['bbr']['cwnd'] = compute_stats(bbr_cwnd_df['cwnd_bytes'].to_numpy())
    if quic_cwnd_df is not None:
        plot_single(quic_cwnd_df, 'cwnd_bytes', os.path.join(args.out_dir, 'quic_cwnd.png'),
                    color=COLOR_QUIC, title='QUIC cwnd over time', ylabel='cwnd (bytes)', smooth=args.smooth)
        stats['quic']['cwnd'] = compute_stats(quic_cwnd_df['cwnd_bytes'].to_numpy())

    # packetloss: time-series + CDF
    if bbr_pl_df is not None:
        plot_single(bbr_pl_df, 'loss_pct_interval', os.path.join(args.out_dir, 'bbr_packetloss_time.png'),
                    color=COLOR_BBR, title='BBR packet loss % (interval)', ylabel='Loss (%)', smooth=args.smooth)
        plot_cdf(bbr_pl_df['loss_pct_interval'], os.path.join(args.out_dir, 'bbr_packetloss_cdf.png'),
                 title='BBR packetloss CDF', xlabel='Loss %')
        stats['bbr']['packetloss'] = {
            'interval': compute_stats(bbr_pl_df['loss_pct_interval'].to_numpy()),
            'cumulative': compute_stats(bbr_pl_df['loss_pct_cum'].to_numpy()),
            'total_tx': float(bbr_pl_df['total_tx'].iloc[-1]) if bbr_pl_df.shape[0] > 0 else 0.0,
            'total_lost': float(bbr_pl_df['lost'].iloc[-1]) if bbr_pl_df.shape[0] > 0 else 0.0,
        }
    if quic_pl_df is not None:
        plot_single(quic_pl_df, 'loss_pct_interval', os.path.join(args.out_dir, 'quic_packetloss_time.png'),
                    color=COLOR_QUIC, title='QUIC packet loss % (interval)', ylabel='Loss (%)', smooth=args.smooth)
        plot_cdf(quic_pl_df['loss_pct_interval'], os.path.join(args.out_dir, 'quic_packetloss_cdf.png'),
                 title='QUIC packetloss CDF', xlabel='Loss %')
        stats['quic']['packetloss'] = {
            'interval': compute_stats(quic_pl_df['loss_pct_interval'].to_numpy()),
            'cumulative': compute_stats(quic_pl_df['loss_pct_cum'].to_numpy()),
            'total_tx': float(quic_pl_df['total_tx'].iloc[-1]) if quic_pl_df.shape[0] > 0 else 0.0,
            'total_lost': float(quic_pl_df['lost'].iloc[-1]) if quic_pl_df.shape[0] > 0 else 0.0,
        }

    # jitter (derived from latency) time-series + CDF
    if bbr_j_df is not None:
        plot_single(bbr_j_df, 'jitter_inst', os.path.join(args.out_dir, 'bbr_jitter_time.png'),
                    color=COLOR_BBR, title='BBR jitter (instant)', ylabel='jitter (ms)', smooth=args.smooth)
        plot_cdf(bbr_j_df['jitter_inst'], os.path.join(args.out_dir, 'bbr_jitter_cdf.png'), title='BBR jitter CDF', xlabel='ms')
        stats['bbr']['jitter_ms'] = compute_stats(bbr_j_df['jitter_inst'].to_numpy())
    if quic_j_df is not None:
        plot_single(quic_j_df, 'jitter_inst', os.path.join(args.out_dir, 'quic_jitter_time.png'),
                    color=COLOR_QUIC, title='QUIC jitter (instant)', ylabel='jitter (ms)', smooth=args.smooth)
        plot_cdf(quic_j_df['jitter_inst'], os.path.join(args.out_dir, 'quic_jitter_cdf.png'), title='QUIC jitter CDF', xlabel='ms')
        stats['quic']['jitter_ms'] = compute_stats(quic_j_df['jitter_inst'].to_numpy())

    # Save stats summary
    stats_path = os.path.join(args.out_dir, 'stats_summary.json')
    with open(stats_path, 'w') as f:
        json.dump(stats, f, indent=2)
    if not quiet:
        print("Saved stats to", stats_path)
        print("Plots saved to", args.out_dir)


if __name__ == '__main__':
    main()
