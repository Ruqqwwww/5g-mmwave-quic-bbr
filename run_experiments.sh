#!/usr/bin/env bash
# run_experiments.sh (fixed for bash)
# Usage:
#   chmod +x run_experiments.sh
#   ./run_experiments.sh

set -euo pipefail

NS3CMD="./ns3"    # ubah jika wrapper ns3 ada di lokasi lain, atau cukup "ns3" bila di PATH
SIMSCRIPT_BBR="scratch/mmwave-buffer-bbr"
SIMSCRIPT_QUIC="scratch/mmwave-buffer-quic"

# --- Config (ubah sesuai kebutuhan) ---
RLC_VALUES="0.5 1 4 20"        # MB (spasi-separated)
QUEUE_VALUES="200 1000 20000"  # KB
REPS=2

SIMTIME=60
P2P_RATE="400Mb/s"
P2P_DELAY="10ms"
METRICS_INTERVAL="0.1"

RESULT_ROOT="results"
mkdir -p "${RESULT_ROOT}"

# run single experiment (does not exit whole script on failure)
run_one() {
  local stack="$1"       # "bbr" atau "quic"
  local rlc_mb="$2"
  local queue_kb="$3"
  local rep="$4"

  local simscript logdir_name runid outdir STATUS
  if [ "${stack}" = "bbr" ]; then
    simscript="${SIMSCRIPT_BBR}"
    logdir_name="log-bbr"
  else
    simscript="${SIMSCRIPT_QUIC}"
    logdir_name="log-quic"
  fi

  runid="${stack}_rlc${rlc_mb}_q${queue_kb}_rep${rep}"
  outdir="${RESULT_ROOT}/${runid}"
  mkdir -p "${outdir}"

  # clear old logs (in project root) if any
  if [ -d "${logdir_name}" ]; then
    rm -rf "${logdir_name}"
  fi

  printf '=== RUN: %s ===\n' "${runid}"
  printf 'Command: %s run %s -- --simTime=%s --rlcBufferMb=%s --queueSizeKb=%s --p2pDataRate=%s --p2pDelay=%s --metricsInterval=%s\n' \
    "${NS3CMD}" "${simscript}" "${SIMTIME}" "${rlc_mb}" "${queue_kb}" "${P2P_RATE}" "${P2P_DELAY}" "${METRICS_INTERVAL}"

  # Run and capture stdout+stderr into run.log inside outdir
  # Note the `--` after script name to forward args to the simulation script
  if ! "${NS3CMD}" run "${simscript}" -- \
       --simTime="${SIMTIME}" \
       --rlcBufferMb="${rlc_mb}" \
       --queueSizeKb="${queue_kb}" \
       --p2pDataRate="${P2P_RATE}" \
       --p2pDelay="${P2P_DELAY}" \
       --metricsInterval="${METRICS_INTERVAL}" \
       > "${outdir}/run.log" 2>&1
  then
    STATUS=$?
    printf "!! Simulation exited with status %s for %s (continuing). See %s/run.log\n" "${STATUS}" "${runid}" "${outdir}"
  else
    STATUS=0
    printf "Run completed (exit 0). Log: %s/run.log\n" "${outdir}"
  fi

  # Move produced log directory (if present)
  if [ -d "${logdir_name}" ]; then
    mv "${logdir_name}" "${outdir}/" || true
  else
    printf "Warning: %s not found after run %s.\n" "${logdir_name}" "${runid}"
  fi

  # Move other artifacts if any (flowmon, xml, csv, log-*)
  for f in ./*.flowmon ./*.xml ./*.csv ./log-*; do
    # the glob expands to literal pattern if no files; check -e
    if [ -e "$f" ]; then
      mv "$f" "${outdir}/" 2>/dev/null || true
    fi
  done

  printf "=== DONE %s (exit %s) -> %s ===\n" "${runid}" "${STATUS}" "${outdir}"
  # small pause to avoid races
  sleep 1
}

# If NS3CMD does not exist or not executable, warn
if [ ! -x "${NS3CMD}" ]; then
  printf "Warning: NS3CMD '%s' not found or not executable. Make sure path is correct.\n" "${NS3CMD}"
  printf "You can edit top of this script to set NS3CMD to your ns-3 wrapper.\n"
fi

# iterate experiments (POSIX-safe loops)
for rlc in ${RLC_VALUES}; do
  for q in ${QUEUE_VALUES}; do
    for rep in $(seq 1 "${REPS}"); do
      run_one "bbr" "${rlc}" "${q}" "${rep}"
      run_one "quic" "${rlc}" "${q}" "${rep}"
    done
  done
done

echo "All experiments done. Results under: ${RESULT_ROOT}"
