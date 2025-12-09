#!/bin/bash
# Jalankan dari folder: ~/ns3-mmwave

set -e  # kalau ada command gagal, script langsung berhenti

cd ~/ns3-mmwave

###########################################################################
# 1) BTS A → Titik A  (jarak 314.85 m dari BTS A, obstacle [320,334], |y|<=60)
###########################################################################

# 1.1 BBR, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=101 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=314.85 --ueSpeed=1 \
  --useObstacle=1 --obsX1=320 --obsX2=334 --obsY=60 --obsZ=14.4 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikA-bbr-5Mb

# 1.2 BBR, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=102 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=314.85 --ueSpeed=1 \
  --useObstacle=1 --obsX1=320 --obsX2=334 --obsY=60 --obsZ=14.4 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikA-bbr-50Mb

# 1.3 QUIC, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=103 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=314.85 --ueSpeed=1 \
  --useObstacle=1 --obsX1=320 --obsX2=334 --obsY=60 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikA-quic-5Mb

# 1.4 QUIC, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=104 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=314.85 --ueSpeed=1 \
  --useObstacle=1 --obsX1=320 --obsX2=334 --obsY=60 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikA-quic-50Mb

###########################################################################
# 2) BTS A → Titik B  (jarak 367.89 m, obstacle [373,386], |y|<=90)
###########################################################################

# 2.1 BBR, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=105 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=367.89 --ueSpeed=1 \
  --useObstacle=1 --obsX1=373 --obsX2=386 --obsY=90 --obsZ=14.4 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikB-bbr-5Mb

# 2.2 BBR, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=106 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=367.89 --ueSpeed=1 \
  --useObstacle=1 --obsX1=373 --obsX2=386 --obsY=90 --obsZ=14.4 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikB-bbr-50Mb

# 2.3 QUIC, RLC 5 MB  (RngRun diganti supaya tidak kena bug Unknown IP lagi)
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=507 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=367.89 --ueSpeed=1 \
  --useObstacle=1 --obsX1=373 --obsX2=386 --obsY=90 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikB-quic-5Mb

# 2.4 QUIC, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=108 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=367.89 --ueSpeed=1 \
  --useObstacle=1 --obsX1=373 --obsX2=386 --obsY=90 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsA-titikB-quic-50Mb

###########################################################################
# 3) BTS B → Titik B  (jarak 494.76 m, obstacle [500,512], |y|<=120)
###########################################################################

# 3.1 BBR, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=109 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=494.76 --ueSpeed=1 \
  --useObstacle=1 --obsX1=500 --obsX2=512 --obsY=120 --obsZ=14.4 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikB-bbr-5Mb

# 3.2 BBR, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=110 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=494.76 --ueSpeed=1 \
  --useObstacle=1 --obsX1=500 --obsX2=512 --obsY=120 --obsZ=14.4 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikB-bbr-50Mb

# 3.3 QUIC, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=111 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=494.76 --ueSpeed=1 \
  --useObstacle=1 --obsX1=500 --obsX2=512 --obsY=120 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikB-quic-5Mb

# 3.4 QUIC, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=112 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=494.76 --ueSpeed=1 \
  --useObstacle=1 --obsX1=500 --obsX2=512 --obsY=120 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikB-quic-50Mb

###########################################################################
# 4) BTS B → Titik A  (jarak 683.94 m, obstacle [690,700], |y|<=120)
###########################################################################

# 4.1 BBR, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=113 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=683.94 --ueSpeed=1 \
  --useObstacle=1 --obsX1=690 --obsX2=700 --obsY=120 --obsZ=14.4 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikA-bbr-5Mb

# 4.2 BBR, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-bbr \
  --traffic=DL --harq=1 \
  --RngRun=114 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=683.94 --ueSpeed=1 \
  --useObstacle=1 --obsX1=690 --obsX2=700 --obsY=120 --obsZ=14.4 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikA-bbr-50Mb

# 4.3 QUIC, RLC 5 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=115 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=683.94 --ueSpeed=1 \
  --useObstacle=1 --obsX1=690 --obsX2=700 --obsY=120 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=5 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikA-quic-5Mb

# 4.4 QUIC, RLC 50 MB
OUT=$(./ns3 run "scratch/mmwave-buffer-quic \
  --traffic=DL --harq=1 \
  --RngRun=116 --numUe=1 --simTime=30 --metricsInterval=1 \
  --plScenario=UMi --useBuildingsCcm=1 \
  --enbX=0 --enbY=0 --enbHeight=60 \
  --startPos=683.94 --ueSpeed=1 \
  --useObstacle=1 --obsX1=690 --obsX2=700 --obsY=120 --obsZ=14.4 \
  --onoffDataRate=2Gb/s --packetSize=1400 \
  --rlcBufferMb=50 --saveFlowXml=1 \
  --p2pDataRate=1Gb/s --p2pDelay=25ms --queueSizeKb=8192" \
  | tee /dev/tty | sed -n 's/^\[out] logdir=//p' | tail -1)

L=${OUT:-$(ls -1dt logs/*/ | head -1 | sed 's:/$::')}
test -n "$L" && mv "$L" logs/usk-btsB-titikA-quic-50Mb

echo "=== SELESAI JALANKAN SEMUA SKENARIO ==="

