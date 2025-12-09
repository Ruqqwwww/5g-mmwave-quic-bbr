#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
inspect_ns3_logs.py — cek kelengkapan & isi log ns-3 (BBR/QUIC)
- Mendeteksi file-file log yang ada per root (folder)
- Menghitung statistik ringkas (n, t_min, t_max, mean/max)
- Menandai panel mana yang siap diplot oleh plot_ns3_metrics.py
- Menyimpan ringkasan ke CSV: <root>/_summary.csv dan combined_summary.csv

Usage:
  python inspect_ns3_logs.py --roots ./log-bbr ./log-quic --labels BBR QUIC
"""
import argparse, os, sys, glob, textwrap
from collections import OrderedDict
import pandas as pd
import numpy as np

EXPECTED = OrderedDict([
  ("throughput",   ["throughput-bbr-log.csv", "throughput-quic-log.csv"]),
  ("latency",      ["latency-bbr-log.csv", "latency-quic-log.csv"]),
  ("jitter",       ["jitter-bbr-log.csv", "jitter-quic-log.csv"]),
  ("loss",         ["packetloss-bbr-log.csv", "packetloss-quic-log.csv"]),
  ("qbytes",       ["queue-bytes-bbr-log.csv", "queue-bytes-quic-log.csv"]),
  ("qpkts",        ["queue-pkts-bbr-log.csv", "queue-pkts-quic-log.csv"]),
  ("cwnd",         ["cwnd-bbr-log.csv"]),  # hanya BBR
  ("pos",          ["position-bbr-log.csv", "position-log.csv", "position-quic-log.csv"]),
])

COLS = {
  "throughput": ("Time(s)", "Throughput(Mbps)"),
  "latency":    ("Time(s)", "AvgDelayMs"),
  "jitter":     ("Time(s)", "ApproxJitterMs"),
  "loss":       ("Time(s)", "PacketLossPercent"),
  "qbytes":     ("Time(s)", "BytesInQueue"),
  "qpkts":      ("Time(s)", "PacketsInQueue"),
  "cwnd":       ("Time(s)", "CwndBytes"),
  "pos":        ("Time(s)", "X"),  # cuma untuk range waktu
}

def find_file(root, candidates):
  for name in candidates:
    p = os.path.join(root, name)
    if os.path.isfile(p):
      return p
  return None

def stats_time(df, tcol):
  if df.empty or tcol not in df.columns:
    return None
  t = df[tcol].astype(float).values
  return float(np.nanmin(t)), float(np.nanmax(t)), float(np.nanmedian(np.diff(t))) if len(t)>1 else np.nan

def stats_value(df, vcol):
  if df.empty or vcol not in df.columns:
    return None
  s = pd.to_numeric(df[vcol], errors="coerce")
  return dict(mean=float(np.nanmean(s)), min=float(np.nanmin(s)), max=float(np.nanmax(s)))

def load_csv_safe(path):
  try:
    return pd.read_csv(path)
  except Exception as e:
    print(f"[WARN] Gagal baca {path}: {e}")
    return pd.DataFrame()

def inspect_root(root, label):
  res = {"root":root, "label":label}
  available = {}
  panels_ready = []
  per_metric = {}

  for metric, candidates in EXPECTED.items():
    f = find_file(root, candidates)
    available[metric] = f is not None
    if f:
      df = load_csv_safe(f)
      tcol, vcol = COLS.get(metric, (None, None))
      tstats = stats_time(df, tcol) if tcol else None
      vstats = stats_value(df, vcol) if vcol else None
      per_metric[metric] = dict(file=os.path.basename(f), rows=int(df.shape[0]),
                                time_min=tstats[0] if tstats else None,
                                time_max=tstats[1] if tstats else None,
                                dt_median=tstats[2] if tstats else None,
                                **({} if vstats is None else {f"{metric}_mean":vstats["mean"],
                                                               f"{metric}_min":vstats["min"],
                                                               f"{metric}_max":vstats["max"]}))
    else:
      per_metric[metric] = dict(file=None, rows=0)

  # Panel readiness (sesuai plot script)
  if available["throughput"]: panels_ready.append("Throughput")
  if available["latency"]:    panels_ready.append("Latency")
  if available["jitter"]:     panels_ready.append("Jitter")
  if available["loss"]:       panels_ready.append("Packet Loss")
  if available["qbytes"]:     panels_ready.append("Core Queue (bytes)")
  if available["qpkts"]:      panels_ready.append("Core Queue (pkts)")
  if available["cwnd"] and label and "BBR" in label.upper():
    panels_ready.append("TCP cwnd (BBR)")
  if available["pos"]:        panels_ready.append("UE position X")

  res["available"] = available
  res["per_metric"] = per_metric
  res["panels_ready"] = panels_ready
  return res

def pretty_print(report):
  root = report["root"]; label = report["label"]
  print("\n" + "="*88)
  print(f"[{label}] {root}")
  print("-"*88)
  print("Files found:")
  for metric in EXPECTED.keys():
    a = report["available"][metric]
    f = report["per_metric"][metric]["file"]
    print(f"  - {metric:8s}: {'FOUND' if a else '—'}  {f if f else ''}")
  print("-"*88)
  print("Stats:")
  for metric in EXPECTED.keys():
    pm = report["per_metric"][metric]
    if pm["rows"]>0:
      print(f"  * {metric:8s}: rows={pm['rows']}, t=[{pm.get('time_min')}, {pm.get('time_max')}], dt_med={pm.get('dt_median')}")
      # cetak nilai (kalau ada)
      for k in [f"{metric}_mean", f"{metric}_min", f"{metric}_max"]:
        if k in pm:
          print(f"      {k.replace(metric+'_',''):>5s}: {pm[k]}")
  print("-"*88)
  print("Panels ready:", ", ".join(report["panels_ready"]) if report["panels_ready"] else "(none)")

def save_summary_csv(reports, out_path):
  rows = []
  for rep in reports:
    base = {"root":rep["root"], "label":rep["label"]}
    for metric in EXPECTED.keys():
      pm = rep["per_metric"][metric]
      row = base | {"metric":metric} | pm
      rows.append(row)
  pd.DataFrame(rows).to_csv(out_path, index=False)
  print(f"[INFO] summary saved: {out_path}")

def main():
  ap = argparse.ArgumentParser(
    formatter_class=argparse.RawDescriptionHelpFormatter,
    description=textwrap.dedent(__doc__)
  )
  ap.add_argument("--roots", nargs="+", required=True, help="Folder log (mis. ./log-bbr ./log-quic)")
  ap.add_argument("--labels", nargs="*", default=None, help="Label untuk tiap root (opsional)")
  args = ap.parse_args()

  roots = args.roots
  labels = args.labels or [f"run{i+1}" for i in range(len(roots))]
  if len(labels)!=len(roots):
    print("[ERR] Jumlah labels harus sama dengan jumlah roots (atau kosong).")
    sys.exit(2)

  reports=[]
  for r,l in zip(roots,labels):
    if not os.path.isdir(r):
      print(f"[WARN] Root tidak ada: {r}")
      continue
    rep = inspect_root(r,l)
    pretty_print(rep)
    # simpan per-root
    out_csv = os.path.join(r, "_summary.csv")
    save_summary_csv([rep], out_csv)
    reports.append(rep)

  if reports:
    save_summary_csv(reports, "combined_summary.csv")

if __name__=="__main__":
  main()
