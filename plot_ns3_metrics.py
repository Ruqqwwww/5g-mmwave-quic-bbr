import os, re, glob
import pandas as pd
import matplotlib.pyplot as plt

ONLY_SCENARIO = None   # e.g., 1 or None for all
ONLY_V = None          # e.g., 1 or None for all
LOG_ROOT = "logs"
OUT_DIR = "fig-compare"
os.makedirs(OUT_DIR, exist_ok=True)

# Lebih toleran: boleh "bbr" di posisi mana pun, yang penting ada sc, v, rlc.
RE_ANY = re.compile(
    r"^sc(?P<sc>\d+)[-_]"
    r"(?:(?P<p1>bbr)[-_])?"
    r"v(?P<v>\d+)[-_]"
    r"(?:(?P<p2>bbr)[-_])?"
    r".*?[-_]rlc(?P<rlc>\d+)$",
    re.IGNORECASE
)

def parse_meta(name):
    m = RE_ANY.match(name)
    if not m:
        return None
    sc = int(m.group("sc"))
    v  = int(m.group("v"))
    rlc = int(m.group("rlc"))
    # anggap BBR jika ada kata 'bbr' di mana pun
    is_bbr = (m.group("p1") is not None) or (m.group("p2") is not None) or ("-bbr-" in name.lower())
    typ = "bbr" if is_bbr else "quic"
    return typ, sc, v, rlc

def find_pairs():
    pairs = {}
    if not os.path.isdir(LOG_ROOT):
        print(f"[WARN] '{LOG_ROOT}' not found.")
        return pairs

    detected = []  # untuk debug
    for p in sorted(glob.glob(os.path.join(LOG_ROOT, "*"))):
        if not os.path.isdir(p): 
            continue
        name = os.path.basename(p.rstrip("/"))
        meta = parse_meta(name)
        if not meta:
            # debug: tunjukkan yang dilewati
            print(f"[skip name] {name} (tidak cocok pola)")
            continue
        typ, sc, v, rlc = meta
        if (ONLY_SCENARIO is not None and sc != ONLY_SCENARIO) or \
           (ONLY_V is not None and v != ONLY_V):
            continue
        key = (sc, v, rlc)
        pairs.setdefault(key, {})
        pairs[key][typ] = p
        detected.append((name, typ, sc, v, rlc))
    if detected:
        print("[found runs]")
        for name, typ, sc, v, rlc in detected:
            print(f"  - {name:30s} -> {typ.upper()}  (SC={sc}, V={v}, RLC={rlc})")

    # keep only keys that have both quic & bbr
    pairs = {k: v for k, v in pairs.items() if "quic" in v and "bbr" in v}
    if not pairs:
        print("[INFO] No matching pairs with the same (SC,V,RLC).")
    else:
        print("[pairs]")
        for (sc, v, rlc), mp in sorted(pairs.items()):
            print(f"  SC{sc} V{v} RLC{rlc}: QUIC={os.path.basename(mp['quic'])} | BBR={os.path.basename(mp['bbr'])}")
    return pairs

def _read_csv_generic(path, value_col):
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    # cari kolom waktu
    tcol = next((c for c in df.columns if c.lower().startswith("time")), None)
    if tcol is None:
        raise ValueError(f"No Time column in {path}")
    df[tcol] = pd.to_numeric(df[tcol], errors="coerce")
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    df = df.dropna(subset=[tcol, value_col]).sort_values(tcol)
    return df[[tcol, value_col]].rename(columns={tcol:"Time", value_col:"Value"})

def load_series(run_dir, kind, proto):
    if kind == "throughput":
        fname = "throughput-quic-total.csv" if proto=="quic" else "throughput-bbr-total.csv"
        vcol = "Throughput(Mbps)"
    elif kind == "delay":
        fname = "delay-quic-total.csv" if proto=="quic" else "delay-bbr-total.csv"
        vcol = "Delay(ms)"
    elif kind == "loss":
        fname = "packetloss-quic-total.csv" if proto=="quic" else "packetloss-bbr-total.csv"
        vcol = "LostPackets"
    elif kind == "qbytes":
        fname = "queue-bytes-quic.csv" if proto=="quic" else "queue-bytes-bbr.csv"
        vcol = "BytesInQueue"
    elif kind == "qpkts":
        fname = "queue-pkts-quic.csv" if proto=="quic" else "queue-pkts-bbr.csv"
        vcol = "PacketsInQueue"
    else:
        raise ValueError(kind)
    path = os.path.join(run_dir, fname)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    return _read_csv_generic(path, vcol)

def plot_pair(sc, v, rlc, dirs):
    out = {}
    def try_plot(kind, ylab, title_suffix, fname_suffix):
        try:
            q = load_series(dirs["quic"], kind, "quic")
            b = load_series(dirs["bbr"],  kind, "bbr")
            plt.figure()
            plt.plot(q["Time"], q["Value"], label="QUIC")
            plt.plot(b["Time"], b["Value"], label="BBR")
            plt.xlabel("Time (s)"); plt.ylabel(ylab)
            plt.title(f"{title_suffix} — SC{sc} V{v} RLC{rlc}")
            plt.legend()
            p = os.path.join(OUT_DIR, f"sc{sc}_v{v}_rlc{rlc}_{fname_suffix}.png")
            plt.savefig(p, dpi=150, bbox_inches="tight"); plt.close()
            out[fname_suffix] = p
        except Exception as e:
            print(f"[skip {kind} SC{sc} V{v} RLC{rlc}] {e}")

    try_plot("throughput", "Throughput (Mbps)", "Throughput", "throughput")
    try_plot("delay",      "Avg Delay (ms)",   "Delay",      "delay")
    # Loss cumulative
    try:
        lq = load_series(dirs["quic"], "loss", "quic")
        lb = load_series(dirs["bbr"],  "loss", "bbr")
        plt.figure()
        plt.plot(lq["Time"], lq["Value"], label="QUIC")
        plt.plot(lb["Time"], lb["Value"], label="BBR")
        plt.xlabel("Time (s)"); plt.ylabel("Cumulative Lost Packets"); plt.title(f"Packet Loss (Cum) — SC{sc} V{v} RLC{rlc}")
        plt.legend()
        p = os.path.join(OUT_DIR, f"sc{sc}_v{v}_rlc{rlc}_loss_cum.png")
        plt.savefig(p, dpi=150, bbox_inches="tight"); plt.close()
        out["loss_cum"] = p
        # Per-interval
        def per_int(d):
            d = d.copy().sort_values("Time")
            return d.assign(dLost=d["Value"].diff().clip(lower=0).fillna(0))
        lqi, lbi = per_int(lq), per_int(lb)
        plt.figure()
        plt.plot(lqi["Time"], lqi["dLost"], label="QUIC")
        plt.plot(lbi["Time"], lbi["dLost"], label="BBR")
        plt.xlabel("Time (s)"); plt.ylabel("Lost Packets / interval"); plt.title(f"Packet Loss (Interval) — SC{sc} V{v} RLC{rlc}")
        plt.legend()
        p = os.path.join(OUT_DIR, f"sc{sc}_v{v}_rlc{rlc}_loss_interval.png")
        plt.savefig(p, dpi=150, bbox_inches="tight"); plt.close()
        out["loss_interval"] = p
    except Exception as e:
        print(f"[skip loss SC{sc} V{v} RLC{rlc}] {e}")

    # Core queue bytes
    try_plot("qbytes", "Core Queue (Bytes)", "Core Queue Bytes", "queue_bytes")
    return out

def main():
    pairs = find_pairs()
    if not pairs:
        return
    rows = []
    for (sc, v, rlc), mp in sorted(pairs.items()):
        out = plot_pair(sc, v, rlc, mp)
        row = {"scenario": sc, "variant": v, "rlc_mb": rlc,
               "quic_folder": mp["quic"], "bbr_folder": mp["bbr"]}
        for k, vpath in out.items():
            row[f"fig_{k}"] = vpath
        rows.append(row)
    if rows:
        df = pd.DataFrame(rows).sort_values(["scenario","variant","rlc_mb"])
        csv_out = os.path.join(OUT_DIR, "summary_extras.csv")
        df.to_csv(csv_out, index=False)
        print(f"[OK] Wrote summary: {csv_out}")
        print(df)

if __name__ == "__main__":
    main()
