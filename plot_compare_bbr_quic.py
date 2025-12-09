#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import glob
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ===================== USER KNOBS =====================

# Tidak dipakai di mode label, biarkan None
ONLY_SCENARIO = None
ONLY_V        = None

LOG_ROOT = "logs"
OUT_DIR  = "fig-compare"
os.makedirs(OUT_DIR, exist_ok=True)

# Plot akan di-clip sampai simTime (30 s)
SIM_TMAX      = 30.0
METRICS_DT    = None   # tidak dipakai, biar simple
PAD_WITH_LAST = True   # tambah titik di t=SIM_TMAX dengan nilai terakhir

# Default RLC untuk label yang tidak punya angka RLC di nama folder
DEFAULT_RLC_MB = 50

# Opsional: smoothing cwnd untuk tampilan yang lebih rapi
CWND_BIN        = 0.1   # ukuran bin waktu (0.1 s)
CWND_MAX_POINTS = 400   # maksimum jumlah titik setelah di-smooth

# ===================== CLAMP & PAD HELPERS =====================

def clamp_pad(df, tmax=SIM_TMAX, dt=METRICS_DT, pad=PAD_WITH_LAST):
    """
    - Clamp kolom Time ke [0, tmax]
    - Jika pad=True, tambahkan titik di t=tmax dengan nilai terakhir
    - Tidak regrid, hanya cut + optional pad
    """
    if df is None or df.empty:
        return df
    if "Time" not in df.columns or "Value" not in df.columns:
        return df

    d = df.copy()
    d = d[d["Time"] >= 0.0]

    if tmax is not None:
        d = d[d["Time"] <= tmax + 1e-9]
        d = d.sort_values("Time")
        if not d.empty and pad and d["Time"].max() < tmax - 1e-9:
            last_val = d["Value"].iloc[-1]
            d = pd.concat(
                [d, pd.DataFrame([{"Time": tmax, "Value": last_val}])],
                ignore_index=True
            ).sort_values("Time")
    else:
        d = d.sort_values("Time")

    return d


def clamp_pad_cwnd(df, tmax=SIM_TMAX, dt=METRICS_DT, pad=PAD_WITH_LAST):
    """
    Versi khusus cwnd dengan kolom:
      - Time
      - CwndBytes
    """
    if df is None or df.empty:
        return df
    if "Time" not in df.columns or "CwndBytes" not in df.columns:
        return df

    d = df.copy()
    d = d[d["Time"] >= 0.0]

    if tmax is not None:
        d = d[d["Time"] <= tmax + 1e-9]
        d = d.sort_values("Time")
        if not d.empty and pad and d["Time"].max() < tmax - 1e-9:
            last_val = d["CwndBytes"].iloc[-1]
            d = pd.concat(
                [d, pd.DataFrame([{"Time": tmax, "CwndBytes": last_val}])],
                ignore_index=True
            ).sort_values("Time")
    else:
        d = d.sort_values("Time")

    return d


def smooth_cwnd(df, bin_size=CWND_BIN, max_points=CWND_MAX_POINTS):
    """
    Mengurangi kepadatan titik cwnd supaya grafik lebih halus:
      - Dikelompokkan per bin waktu (mis. 0.1 s), ambil cwnd maksimum.
      - Jika titik masih terlalu banyak, di-subsample lagi.
    Tidak mengubah tren utama (masih menunjukkan kapan cwnd naik/turun).
    """
    if df is None or df.empty:
        return df

    d = df.copy().sort_values("Time")

    # Bin waktu, misalnya tiap 0.1 s
    if bin_size is not None and bin_size > 0:
        d["tbin"] = (d["Time"] / bin_size).round().astype(int) * bin_size
        d = (
            d.groupby("tbin", as_index=False)["CwndBytes"]
            .max()
            .rename(columns={"tbin": "Time"})
        )

    # Batasi jumlah titik kalau masih terlalu padat
    if max_points is not None and len(d) > max_points:
        idx = np.linspace(0, len(d) - 1, max_points).astype(int)
        d = d.iloc[idx].reset_index(drop=True)

    return d

# ===================== FLEXIBLE NAME PARSER =====================

def parse_folder_name(name: str):
    """
    Mendukung 2 mode:
      1) Mode lama: 'sc<d>...v<d>...rlc<d>...{bbr|quic}'
      2) Mode label: contoh:
         - 'usk-btsA-titikA-bbr-5Mb'
         - 'usk-btsA-titikA-quic-5Mb'
         - 'usk-btsB-titikA-bbr-50Mb'
         - 'usk-btsB-titikB-quic-50Mb'
    """
    raw = name.rstrip("/")
    s   = raw.lower().rstrip("/")

    # Mode 1: sc/v/rlc
    m = re.search(r"sc(\d+).*?v(\d+).*?rlc(\d+).*?(quic|bbr)", s, flags=re.I)
    if m:
        sc, v, rlc, typ = m.groups()
        return {
            "mode": "svr",
            "sc": int(sc),
            "v": int(v),
            "rlc": int(rlc),
            "typ": typ.lower(),
            "label": f"SC{int(sc)}-V{int(v)}-RLC{int(rlc)}",
        }

    # Mode 2: label-...-(bbr|quic)[-5mb][-dl]
    m = re.match(
        r"^(?P<label>.+?)-(?P<proto>bbr|quic)(?:[-_](?P<rlc>\d+mb))?(?P<dir>-(?:dl|ul))?$",
        s,
        flags=re.I,
    )
    if m:
        label = m.group("label")
        typ   = m.group("proto").lower()
        rlc_s = m.group("rlc")
        direc = m.group("dir")

        rlc_mb = int(rlc_s[:-2]) if rlc_s else None  # '50mb' -> 50

        if rlc_mb is None:
            m2 = re.search(r"rlc(\d+)", s)
            if m2:
                rlc_mb = int(m2.group(1))
        if rlc_mb is None and DEFAULT_RLC_MB is not None:
            rlc_mb = DEFAULT_RLC_MB

        base_label = raw[: raw.lower().rfind("-" + typ)]

        return {
            "mode": "label",
            "label": base_label,
            "typ": typ,
            "rlc": rlc_mb,
            "direction": (direc[1:].lower() if direc else None),
        }

    return None


def find_pairs():
    """
    Mengelompokkan folder log menjadi pair BBR/QUIC:
      - Mode lama: key = (sc, v, rlc)
      - Mode label: key = (label-string, rlc_mb)
    Value: {"bbr":dir, "quic":dir, "_rlc":maybe_int, "_dir":maybe_str}
    """
    pairs = {}
    all_dirs = [p for p in glob.glob(os.path.join(LOG_ROOT, "*")) if os.path.isdir(p)]
    print(f"[DEBUG] total subfolder di '{LOG_ROOT}': {len(all_dirs)}")

    for p in sorted(all_dirs):
        name = os.path.basename(p.rstrip("/"))
        meta = parse_folder_name(name)
        print(f"[DEBUG] cek folder: {name} -> meta={meta}")
        if not meta:
            continue

        if meta["mode"] == "svr":
            if (ONLY_SCENARIO is not None and meta["sc"] != ONLY_SCENARIO) or \
               (ONLY_V is not None and meta["v"] != ONLY_V):
                continue
            key = (meta["sc"], meta["v"], meta["rlc"])
        else:
            rlc_mb = meta.get("rlc", DEFAULT_RLC_MB)
            key = (meta["label"], rlc_mb)

        pairs.setdefault(key, {})
        if meta.get("typ"):
            pairs[key][meta["typ"]] = p
        if meta.get("rlc") is not None:
            pairs[key]["_rlc"] = meta["rlc"]
        if meta.get("direction"):
            pairs[key]["_dir"] = meta["direction"]

    print(f"[DEBUG] total pair key ditemukan: {len(pairs)}")
    return pairs

# ===================== CSV READER (ROBUST) =====================

def _read_series(path, value_hint=None):
    df = pd.read_csv(path)
    df.columns = [str(c).strip() for c in df.columns]

    tcol = next((c for c in df.columns if str(c).lower().startswith("time")), None)
    if tcol is None:
        raise ValueError(f"No Time column in {path}")
    df[tcol] = pd.to_numeric(df[tcol], errors="coerce")

    vcol = None
    if value_hint and value_hint in df.columns:
        vcol = value_hint

    if vcol is None:
        key_map = {
            "throughput": ["throughput", "mbps"],
            "delay":      ["delay"],
            "jitter":     ["jitter"],
            "loss":       ["lost", "loss"],
            "qbytes":     ["bytesinqueue", "bytes"],
            "qpkts":      ["packetsinqueue", "pkts"],
            "rtt":        ["rtt"],
        }
        fname = os.path.basename(path).lower()
        guess_kind = next((k for k in key_map if k in fname), None)
        if guess_kind:
            for cand in key_map[guess_kind]:
                for c in df.columns:
                    if cand in c.lower():
                        vcol = c
                        break
                if vcol:
                    break

    if vcol is None:
        non_time = [c for c in df.columns if c != tcol]
        if not non_time:
            raise ValueError(f"No value column in {path}")
        vcol = non_time[0]

    df[vcol] = pd.to_numeric(df[vcol], errors="coerce")
    df = df.dropna(subset=[tcol, vcol]).sort_values(tcol)

    out = df.rename(columns={tcol: "Time", vcol: "Value"})[["Time", "Value"]]
    out = clamp_pad(out)
    return out


def _first_existing(path_list):
    for p in path_list:
        if p and os.path.isfile(p):
            return p
    return None


def _series_path_candidates(run_dir, kind, proto):
    if kind == "throughput":
        return [
            os.path.join(run_dir, "throughput-quic-total.csv") if proto == "quic"
                else os.path.join(run_dir, "throughput-bbr-total.csv"),
            os.path.join(run_dir, "throughput-total.csv"),
            os.path.join(run_dir, "throughput.csv"),
        ]
    if kind == "delay":
        return [
            os.path.join(run_dir, "delay-quic-total.csv") if proto == "quic"
                else os.path.join(run_dir, "delay-bbr-total.csv"),
            os.path.join(run_dir, "delay-total.csv"),
            os.path.join(run_dir, "delay.csv"),
        ]
    if kind == "jitter":
        return [
            os.path.join(run_dir, "jitter-quic-total.csv") if proto == "quic"
                else os.path.join(run_dir, "jitter-bbr-total.csv"),
            os.path.join(run_dir, "jitter-total.csv"),
            os.path.join(run_dir, "jitter.csv"),
        ]
    if kind == "loss":
        return [
            os.path.join(run_dir, "packetloss-quic-total.csv") if proto == "quic"
                else os.path.join(run_dir, "packetloss-bbr-total.csv"),
            os.path.join(run_dir, "loss-total.csv"),
            os.path.join(run_dir, "loss.csv"),
        ]
    if kind == "qbytes":
        return [
            os.path.join(run_dir, "queue-bytes-quic.csv") if proto == "quic"
                else os.path.join(run_dir, "queue-bytes-bbr.csv"),
            os.path.join(run_dir, "queue_bytes.csv"),
        ]
    if kind == "qpkts":
        return [
            os.path.join(run_dir, "queue-pkts-quic.csv") if proto == "quic"
                else os.path.join(run_dir, "queue-pkts-bbr.csv"),
            os.path.join(run_dir, "queue_pkts.csv"),
        ]
    if kind == "rtt":
        if proto == "quic":
            return [
                os.path.join(run_dir, "rtt-quic.csv"),
                os.path.join(run_dir, "rtt-quic-probe.csv"),
                os.path.join(run_dir, "rtt_probe.csv"),
                os.path.join(run_dir, "rtt.csv"),
            ]
        else:
            return [
                os.path.join(run_dir, "rtt-bbr.csv"),
                os.path.join(run_dir, "rtt-bbr-probe.csv"),
                os.path.join(run_dir, "rtt-tcp-probe.csv"),
                os.path.join(run_dir, "rtt.csv"),
            ]
    raise ValueError(kind)


def try_load(run_dir, kind, proto):
    path = _first_existing(_series_path_candidates(run_dir, kind, proto))
    if not path:
        print(f"[DEBUG] {kind} {proto}: file tidak ditemukan di {run_dir}")
        return None

    hint = {
        "throughput": "Throughput(Mbps)",
        "delay":      "Delay(ms)",
        "jitter":     "Jitter(ms)",
        "loss":       "LostPackets",
        "qbytes":     "BytesInQueue",
        "qpkts":      "PacketsInQueue",
        "rtt":        "RTT(ms)",
    }.get(kind, None)

    try:
        s = _read_series(path, hint)
        print(f"[DEBUG] load {kind} {proto}: {path}, n={len(s)}")
        return s
    except Exception as e:
        print(f"[WARN] read fail {path}: {e}")
        return None

# ===================== CWND LOADER =====================

def load_cwnd(run_dir):
    path = _first_existing([
        os.path.join(run_dir, "cwnd-bbr.csv"),
        os.path.join(run_dir, "cwnd.csv"),
    ])
    if not path:
        print(f"[DEBUG] cwnd: file tidak ditemukan di {run_dir}")
        return None

    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]

    tcol = next((c for c in df.columns if c.lower().startswith("time")), None)
    ccol = next((c for c in df.columns if "cwnd" in c.lower()), None)

    if not tcol or not ccol:
        print(f"[DEBUG] cwnd: kolom time/cwnd tidak ketemu di {path}")
        return None

    df[tcol] = pd.to_numeric(df[tcol], errors="coerce")
    df[ccol] = pd.to_numeric(df[ccol], errors="coerce")
    df = df.dropna(subset=[tcol, ccol]).sort_values(tcol)

    out = df.rename(columns={tcol: "Time", ccol: "CwndBytes"})[["Time", "CwndBytes"]]
    out = clamp_pad_cwnd(out)
    out = smooth_cwnd(out)

    print(f"[DEBUG] load cwnd: {path}, n={len(out)}")
    return out

# ===================== PLOTTING CORE =====================

def _plot_pair_core(title_slug, title_human, dirs, rlc_for_label=None, dir_for_label=None):
    print(f"[INFO] plot pair: {title_slug}  dirs={dirs}")
    out = {}

    def do_plot(kind, ylab, suffix):
        q = try_load(dirs.get("quic", ""), kind, "quic") if "quic" in dirs else None
        b = try_load(dirs.get("bbr",  ""), kind, "bbr")  if "bbr"  in dirs else None

        if q is None and b is None:
            print(f"[SKIP {suffix} {title_slug}] no data")
            return

        plt.figure()
        added = False
        if q is not None and len(q):
            plt.plot(q["Time"], q["Value"], label="QUIC")
            added = True
        if b is not None and len(b):
            plt.plot(b["Time"], b["Value"], label="BBR")
            added = True

        if not added:
            print(f"[SKIP {suffix} {title_slug}] empty data")
            plt.close()
            return

        plt.xlabel("Time (s)")
        plt.ylabel(ylab)
        plt.grid(True, linestyle=":")

        if SIM_TMAX is not None:
            plt.xlim(0, SIM_TMAX)

        cap = title_human
        if rlc_for_label is not None:
            cap += f" - RLC{rlc_for_label}Mb"
        if dir_for_label:
            cap += f" - {dir_for_label.upper()}"

        plt.title(f"{suffix} - {cap}")
        plt.legend()

        outp = os.path.join(OUT_DIR, f"{title_slug}_{suffix.replace(' ', '_').lower()}.png")
        plt.savefig(outp, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[OK] saved: {outp}")
        out[suffix] = outp

    # Throughput, delay, queue pkts, jitter, rtt (BBR vs QUIC)
    do_plot("throughput", "Throughput (Mbps)",    "throughput")
    do_plot("delay",      "Avg Delay (ms)",       "delay")
    do_plot("qpkts",      "Core Queue (Packets)", "queue_pkts")
    do_plot("jitter",     "Avg Jitter (ms)",      "jitter")
    do_plot("rtt",        "RTT (ms)",             "rtt")

    # Queue bytes per proto (tidak digabung)
    if "bbr" in dirs:
        qb = try_load(dirs["bbr"], "qbytes", "bbr")
        if qb is not None and len(qb):
            plt.figure()
            plt.plot(qb["Time"], qb["Value"])
            plt.xlabel("Time (s)")
            plt.ylabel("Core Queue (Bytes)")
            plt.grid(True, linestyle=":")
            if SIM_TMAX is not None:
                plt.xlim(0, SIM_TMAX)
            plt.title(f"queue_bytes_bbr - {title_human}")
            p_b = os.path.join(OUT_DIR, f"{title_slug}_queue_bytes_bbr.png")
            plt.savefig(p_b, dpi=150, bbox_inches="tight")
            plt.close()
            print(f"[OK] saved: {p_b}")
            out["queue_bytes_bbr"] = p_b

    if "quic" in dirs:
        qq = try_load(dirs["quic"], "qbytes", "quic")
        if qq is not None and len(qq):
            plt.figure()
            plt.plot(qq["Time"], qq["Value"])
            plt.xlabel("Time (s)")
            plt.ylabel("Core Queue (Bytes)")
            plt.grid(True, linestyle=":")
            if SIM_TMAX is not None:
                plt.xlim(0, SIM_TMAX)
            plt.title(f"queue_bytes_quic - {title_human}")
            p_q = os.path.join(OUT_DIR, f"{title_slug}_queue_bytes_quic.png")
            plt.savefig(p_q, dpi=150, bbox_inches="tight")
            plt.close()
            print(f"[OK] saved: {p_q}")
            out["queue_bytes_quic"] = p_q

    # Loss (cumulative dan per-interval)
    lq = try_load(dirs.get("quic", ""), "loss", "quic") if "quic" in dirs else None
    lb = try_load(dirs.get("bbr",  ""), "loss", "bbr")  if "bbr"  in dirs else None

    if lq is not None or lb is not None:
        # cumulative
        plt.figure()
        if lq is not None and len(lq):
            plt.plot(lq["Time"], lq["Value"], label="QUIC")
        if lb is not None and len(lb):
            plt.plot(lb["Time"], lb["Value"], label="BBR")
        plt.xlabel("Time (s)")
        plt.ylabel("Cumulative Lost Packets")
        plt.grid(True, linestyle=":")
        if SIM_TMAX is not None:
            plt.xlim(0, SIM_TMAX)
        plt.title(f"loss_cum - {title_human}")
        plt.legend()
        p1 = os.path.join(OUT_DIR, f"{title_slug}_loss_cum.png")
        plt.savefig(p1, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[OK] saved: {p1}")
        out["loss_cum"] = p1

        # per-interval
        def per_int(d):
            d = d.copy().sort_values("Time")
            d["dLost"] = d["Value"].diff().clip(lower=0).fillna(0)
            return d[["Time", "dLost"]]

        plt.figure()
        if lq is not None and len(lq):
            lqi = per_int(lq)
            plt.plot(lqi["Time"], lqi["dLost"], label="QUIC")
        if lb is not None and len(lb):
            lbi = per_int(lb)
            plt.plot(lbi["Time"], lbi["dLost"], label="BBR")
        plt.xlabel("Time (s)")
        plt.ylabel("Lost Packets / interval")
        plt.grid(True, linestyle=":")
        if SIM_TMAX is not None:
            plt.xlim(0, SIM_TMAX)
        plt.title(f"loss_interval - {title_human}")
        plt.legend()
        p2 = os.path.join(OUT_DIR, f"{title_slug}_loss_interval.png")
        plt.savefig(p2, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[OK] saved: {p2}")
        out["loss_interval"] = p2

    # CWND (BBR only) - digambar sebagai step (tangga)
    if "bbr" in dirs:
        cw = load_cwnd(dirs["bbr"])
        if cw is not None and len(cw):
            plt.figure()
            plt.step(cw["Time"], cw["CwndBytes"], where="post")
            plt.xlabel("Time (s)")
            plt.ylabel("cwnd (bytes)")
            plt.grid(True, linestyle=":")

            tmax_cw = cw["Time"].max()
            if SIM_TMAX is not None:
                plt.xlim(0, min(SIM_TMAX, tmax_cw + 0.1))

            ymax = cw["CwndBytes"].max()
            plt.ylim(0, ymax * 1.1)

            plt.title(f"cwnd_bbr - {title_human}")
            pc = os.path.join(OUT_DIR, f"{title_slug}_cwnd_bbr.png")
            plt.savefig(pc, dpi=150, bbox_inches="tight")
            plt.close()
            print(f"[OK] saved: {pc}")
            out["cwnd_bbr"] = pc

    return out

# ===================== SUMMARY WRITER =====================

def write_index(rows):
    if not rows:
        print("[INFO] Tidak ada row untuk ditulis ke summary_extras.csv")
        return

    df = pd.DataFrame(rows)
    sort_cols = [c for c in ["label", "scenario", "variant", "rlc_mb", "direction"] if c in df.columns]
    df = df.sort_values(sort_cols)

    csv_out = os.path.join(OUT_DIR, "summary_extras.csv")
    df.to_csv(csv_out, index=False)
    print(f"[OK] plots saved, index: {csv_out}")

    cols = [c for c in ["label", "direction", "scenario", "variant", "rlc_mb", "quic_folder", "bbr_folder"] if c in df.columns]
    md_path = os.path.join(OUT_DIR, "SUMMARY.md")
    with open(md_path, "w") as f:
        f.write("| " + " | ".join(cols) + " |\n")
        f.write("|" + "|".join(["---"] * len(cols)) + "|\n")
        for _, r in df[cols].iterrows():
            f.write("| " + " | ".join(str(r[c]) for c in cols) + " |\n")
    print(f"[OK] markdown summary: {md_path}")

# ===================== MAIN =====================

def main():
    print("[INFO] scan folder logs/ ...")
    pairs = find_pairs()
    if not pairs:
        print("[INFO] No matching folders under 'logs/'.")
        print("[INFO] Pastikan nama subfolder seperti: usk-btsA-titikA-bbr-5Mb, usk-btsA-titikA-quic-5Mb, dst.")
        return

    rows = []
    for key, mp in sorted(pairs.items(), key=lambda x: str(x[0])):
        # Mode svr: key = (sc, v, rlc)
        if isinstance(key, tuple) and len(key) == 3:
            sc, v, rlc = key
            title_slug  = f"sc{sc}_v{v}_rlc{rlc}"
            title_human = f"SC{sc} V{v} RLC{rlc}"
            out = _plot_pair_core(title_slug, title_human, mp, rlc_for_label=rlc, dir_for_label=None)
            row = {
                "scenario": sc,
                "variant": v,
                "rlc_mb": rlc,
                "quic_folder": mp.get("quic", ""),
                "bbr_folder": mp.get("bbr", ""),
            }
            row.update({f"fig_{k}": v for k, v in out.items()})
            rows.append(row)
        else:
            # Mode label: key bisa (label, rlc) atau label saja
            if isinstance(key, tuple) and len(key) == 2:
                label, rlc_hint = key
            else:
                label = key
                rlc_hint = mp.get("_rlc", None)

            safe_label = re.sub(r"[^a-zA-Z0-9_\-]+", "-", label)
            title_slug = safe_label
            if rlc_hint is not None:
                title_slug += f"_rlc{rlc_hint}"

            dir_hint = mp.get("_dir", None)

            if rlc_hint is not None:
                title_human = f"{label} - RLC{rlc_hint}Mb"
            else:
                title_human = label

            out = _plot_pair_core(title_slug, title_human, mp, rlc_for_label=rlc_hint, dir_for_label=dir_hint)
            row = {
                "label": label,
                "quic_folder": mp.get("quic", ""),
                "bbr_folder": mp.get("bbr", ""),
            }
            if rlc_hint is not None:
                row["rlc_mb"] = rlc_hint
            if dir_hint:
                row["direction"] = dir_hint
            row.update({f"fig_{k}": v for k, v in out.items()})
            rows.append(row)

    write_index(rows)


if __name__ == "__main__":
    main()
