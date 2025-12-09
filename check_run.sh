#!/bin/bash
set -e
LOGDIR=$1  # e.g. log-quic
if [ -z "$LOGDIR" ]; then echo "Usage: $0 <log-dir>"; exit 1; fi

echo "Files in $LOGDIR:"
ls -l $LOGDIR

echo "Queue max (bytes):"
awk -F, 'NR>1{ if($2>m) m=$2 } END{ print m+0 }' $LOGDIR/queue-size-quic-log.csv || true

echo "Queue nonzero %:"
awk -F, 'NR>1{ if($2>0) c++ } END{ print (c/(NR-1))*100 }' $LOGDIR/queue-size-quic-log.csv || true

echo "Throughput stats (Mbps):"
awk -F, 'NR>1{ s+=$2; if($2>m)m=$2; n++ } END{ print "mean="s/n", max="m }' $LOGDIR/throughput-quic-log.csv || true

echo "Packetloss (last row):"
tail -n 3 $LOGDIR/packetloss-quic-log.csv || true
