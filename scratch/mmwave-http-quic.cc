// ============================================================================
//  mmwave-http-quic.cc — HTTP-like over UDP (QUIC-like) on ns3-mmwave:new-handover
//  - Tiap objek halaman dikirim sebagai burst UdpClient (MaxPackets ~ size/udpChunk)
//  - Interval dihitung dari quicDataRate, sink UdpServer dipakai untuk hitung throughput
//  - Log lengkap: FlowMonitor, queue P2P, jitter/delay, UDP RTT probe, throughput sink,
//    plus [out] logdir=<path> agar gampang dipindahkan oleh shell
// ============================================================================

#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/internet-module.h"
#include "ns3/applications-module.h"
#include "ns3/mobility-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/queue.h"
#include "ns3/drop-tail-queue.h"
#include "ns3/point-to-point-net-device.h"
#include "ns3/constant-velocity-mobility-model.h"
#include "ns3/buildings-module.h"
#include "ns3/random-variable-stream.h"
#include "ns3/udp-client-server-helper.h"
#include "ns3/data-rate.h"

#include "ns3/mmwave-helper.h"
#include "ns3/mmwave-point-to-point-epc-helper.h"

#include <sys/stat.h>
#include <sys/types.h>
#include <ctime>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <iostream>
#include <unordered_map>
#include <map>
#include <vector>
#include <algorithm>
#include <cstring>
#include <cmath>

using namespace ns3;
using namespace ns3::mmwave;

NS_LOG_COMPONENT_DEFINE("MmwaveHttpQUIC");

// ---------- util ----------
static std::string MakeStamp(){
  std::time_t t = std::time(nullptr);
  std::tm tmv; localtime_r(&t, &tmv);
  char buf[64]; std::strftime(buf, sizeof(buf), "%Y-%m-%d_%H-%M-%S", &tmv);
  return std::string(buf);
}
static void EnsureDir(const std::string& d){ ::mkdir(d.c_str(), 0777); }
static std::string Join(const std::string& a, const std::string& b){
  if (a.empty()) return b;
  if (a.back()=='/') return a + b;
  return a + "/" + b;
}

// ---------- globals ----------
static std::string gOutDir;
static std::ofstream thTotCsv, thPerCsv, dlyTotCsv, lossTotCsv, qBytesCsv, qPktsCsv, jitTotCsv, jitPerCsv, rttCsv;
static std::ofstream thSinkQuicCsv; static uint64_t lastSrvPk=0;

static double gIv=0.1; static bool gClipLogs=true; static double gLogLimit=0.0;

struct Prev{ uint64_t rxB=0, txP=0, lostP=0, rxP=0; double dsum=0.0, jsum=0.0; };
static std::unordered_map<uint32_t,Prev> prevByFlow;
static std::map<uint32_t,uint32_t> ip2ue;
static double gLastDelayMs=0.0, gLastJitTotMs=0.0;
static std::vector<double> gLastJitPerUe;

// forward-declare: digunakan oleh tracer queue sebelum definisinya
static inline bool AllowLogNow();

// ---------- queue tracers ----------
static void QBytesCb(uint32_t, uint32_t v){ if (qBytesCsv && AllowLogNow()) qBytesCsv<<Simulator::Now().GetSeconds()<<","<<v<<"\n"; }
static void QPktsCb(uint32_t, uint32_t v){ if (qPktsCsv && AllowLogNow()) qPktsCsv<<Simulator::Now().GetSeconds()<<","<<v<<"\n"; }
static void DropCb(Ptr<const Packet>){ if (AllowLogNow()) std::cout<<std::fixed<<std::setprecision(3)<<"DROP core @ "<<Simulator::Now().GetSeconds()<<"s\n"; }
static inline bool AllowLogNow(){ return !gClipLogs || Simulator::Now().GetSeconds() <= gLogLimit + 1e-9; }

// ---------- UDP RTT probe ----------
static uint16_t gRttPort=65000;
static double   gRttInterval=0.05;
static uint32_t gRttPayload=40;
static double   gLastRttMs=0.0, gLastRttUpdate=-1.0;

struct ProbeHdr{ uint32_t seq; uint64_t tsNs; } __attribute__((packed));

class UdpRttServer : public Application {
public: void Setup(uint16_t port){ m_port=port; }
private:
  virtual void StartApplication(){
    m_sock = Socket::CreateSocket(GetNode(), UdpSocketFactory::GetTypeId());
    m_sock->Bind(InetSocketAddress(Ipv4Address::GetAny(), m_port));
    m_sock->SetRecvCallback(MakeCallback(&UdpRttServer::HandleRead, this));
  }
  virtual void StopApplication(){ if (m_sock){ m_sock->Close(); m_sock=0; } }
  void HandleRead(Ptr<Socket> socket){ Address from; Ptr<Packet> p; while ((p = socket->RecvFrom(from))) { socket->SendTo(p,0,from); } }
  Ptr<Socket> m_sock; uint16_t m_port=0;
};

class UdpRttClient : public Application {
public:
  UdpRttClient(): m_seq(0) {}
  void Setup(Ipv4Address dst,uint16_t port,double interval,uint32_t payload){
    m_dst=dst; m_port=port; m_interval=interval; m_payload=std::max<uint32_t>(payload, sizeof(ProbeHdr));
  }
private:
  virtual void StartApplication(){
    m_sock=Socket::CreateSocket(GetNode(), UdpSocketFactory::GetTypeId());
    m_sock->Bind();
    m_sock->Connect(InetSocketAddress(m_dst, m_port));
    m_sock->SetRecvCallback(MakeCallback(&UdpRttClient::HandleRead, this));
    SendProbe();
  }
  virtual void StopApplication(){
    if (m_event.IsPending()) Simulator::Cancel(m_event);
    if (m_sock){ m_sock->Close(); m_sock=0; }
  }
  void SendProbe(){
    ProbeHdr h{ m_seq++, (uint64_t)Simulator::Now().GetNanoSeconds() };
    std::vector<uint8_t> buf(m_payload,0); std::memcpy(buf.data(), &h, sizeof(h));
    Ptr<Packet> p = Create<Packet>(buf.data(), buf.size());
    m_sock->Send(p);
    m_event = Simulator::Schedule(Seconds(m_interval), &UdpRttClient::SendProbe, this);
  }
  void HandleRead(Ptr<Socket> socket){
    Address from; Ptr<Packet> p;
    while ((p = socket->RecvFrom(from))){
      if ((size_t)p->GetSize() < sizeof(ProbeHdr)) continue;
      std::vector<uint8_t> buf(p->GetSize()); p->CopyData(buf.data(), buf.size());
      ProbeHdr h{}; std::memcpy(&h, buf.data(), sizeof(h));
      Time rtt = Simulator::Now() - Time::FromInteger((int64_t)h.tsNs, Time::NS);
      gLastRttMs = rtt.GetSeconds()*1000.0; gLastRttUpdate = Simulator::Now().GetSeconds();
    }
  }
  Ptr<Socket> m_sock; Ipv4Address m_dst; EventId m_event;
  uint16_t m_port=0; double m_interval=0.05; uint32_t m_payload=40; uint32_t m_seq;
};

static void RttTick(){
  double now=Simulator::Now().GetSeconds();
  if (gClipLogs && now>gLogLimit+1e-9) return;
  if (rttCsv) rttCsv<<now<<","<<gLastRttMs<<"\n";
  double next=now+gIv;
  if (!gClipLogs || next<=gLogLimit+1e-9) Simulator::Schedule(Seconds(gIv), &RttTick);
}

// ---------- FlowMonitor sampler ----------
static void Sample(Ptr<FlowMonitor> fm, Ptr<Ipv4FlowClassifier> clf, uint32_t nUe){
  double now=Simulator::Now().GetSeconds();
  if (gClipLogs && now>gLogLimit+1e-9) return;

  if (gLastJitPerUe.size()!=nUe) gLastJitPerUe.assign(nUe,0.0);

  auto stats=fm->GetFlowStats();
  double totMbps=0, totDelayMs=0; uint64_t totRxPk=0;
  double totJitMsSum=0.0; uint64_t totJitSamples=0;

  std::vector<double> perUeMbps(nUe,0.0);
  std::vector<double> perUeJitMsSum(nUe,0.0);
  std::vector<uint64_t> perUeJitSamples(nUe,0);

  for (auto &kv: stats){
    uint32_t fid=kv.first; auto &st=kv.second;
    Prev &p = prevByFlow[fid];

    uint64_t dRxB = (st.rxBytes>=p.rxB)? (st.rxBytes-p.rxB): st.rxBytes;
    uint64_t dRxP = (st.rxPackets>=p.rxP)? (st.rxPackets-p.rxP): st.rxPackets;
    double dDel=st.delaySum.GetSeconds()-p.dsum;
    double dJit=st.jitterSum.GetSeconds()-p.jsum;

    p.rxB=st.rxBytes; p.txP=st.txPackets; p.lostP=st.lostPackets; p.rxP=st.rxPackets;
    p.dsum=st.delaySum.GetSeconds(); p.jsum=st.jitterSum.GetSeconds();

    if (dRxB==0) continue;

    double mbps=(double)dRxB*8.0/(gIv*1e6); totMbps+=mbps;
    if (dRxP>0){ totDelayMs += dDel*1000.0; totRxPk += dRxP; }
    uint64_t jSamp=(dRxP>1)? (dRxP-1):0;
    if (jSamp>0){ totJitMsSum += dJit*1000.0; totJitSamples += jSamp; }

    Ipv4FlowClassifier::FiveTuple t = clf->FindFlow(fid);
    auto it = ip2ue.find(t.sourceAddress.Get());
    if (it==ip2ue.end()) it = ip2ue.find(t.destinationAddress.Get());
    if (it!=ip2ue.end() && it->second<nUe){
      perUeMbps[it->second]+=mbps;
      if (jSamp>0){ perUeJitMsSum[it->second]+=dJit*1000.0; perUeJitSamples[it->second]+=jSamp; }
    }
  }

  if (thTotCsv) thTotCsv<<now<<","<<totMbps<<"\n";
  if (thPerCsv){ for (uint32_t u=0; u<nUe; ++u) thPerCsv<<now<<","<<u<<","<<perUeMbps[u]<<"\n"; }

  double avgDelayMs=(totRxPk>0)? (totDelayMs/(double)totRxPk): gLastDelayMs;
  gLastDelayMs=avgDelayMs; if (dlyTotCsv) dlyTotCsv<<now<<","<<avgDelayMs<<"\n";

  if (lossTotCsv){ uint64_t lost=0; for (auto &kv: fm->GetFlowStats()) lost+=kv.second.lostPackets; lossTotCsv<<now<<","<<lost<<"\n"; }

  double avgJitMs=(totJitSamples>0)? (totJitMsSum/(double)totJitSamples): gLastJitTotMs;
  gLastJitTotMs=avgJitMs; if (jitTotCsv) jitTotCsv<<now<<","<<avgJitMs<<"\n";

  if (jitPerCsv){
    for (uint32_t u=0; u<nUe; ++u){
      double avgJitUe=(perUeJitSamples[u]>0)? (perUeJitMsSum[u]/(double)perUeJitSamples[u]): gLastJitPerUe[u];
      gLastJitPerUe[u]=avgJitUe; jitPerCsv<<now<<","<<u<<","<<avgJitUe<<"\n";
    }
  }

  double next=now+gIv;
  if (!gClipLogs || next<=gLogLimit+1e-9) Simulator::Schedule(Seconds(gIv), &Sample, fm, clf, nUe);
}

// ---------- obstacle diag ----------
static void PrintObstacleCrossing(double startPos,double ueSpeed,double simTime,double ox1,double ox2,double oy,bool useObstacle){
  std::cout<<std::fixed<<std::setprecision(3);
  if (!useObstacle){ std::cout<<"[check] useObstacle=0 => no obstacle.\n"; return; }
  if (oy<=0){ std::cout<<"[check] obsY<=0 => jalur Y=0 tidak terhalang.\n"; return; }
  double x0=startPos, x1=startPos+ueSpeed*simTime;
  if (ueSpeed==0.0){
    bool inside=(x0>=ox1 && x0<=ox2);
    std::cout<<"[check] UE statis @x="<<x0<<", obstacle=["<<ox1<<","<<ox2<<"] => "<<(inside?"DI DALAM NLOS sepanjang simulasi":"TIDAK melintasi obstacle")<<"\n";
    return;
  }
  double xa=std::min(x0,x1), xb=std::max(x0,x1);
  bool overlap=!(xb<ox1 || xa>ox2);
  if (!overlap){ std::cout<<"[check] UE path ["<<xa<<","<<xb<<"] TIDAK memotong obstacle ["<<ox1<<","<<ox2<<"]\n"; return; }
  double tEnter=(ox1-startPos)/ueSpeed, tExit=(ox2-startPos)/ueSpeed; if (tEnter>tExit) std::swap(tEnter,tExit);
  double t0=std::max(0.0,tEnter), t1=std::min(simTime,tExit);
  std::cout<<"[check] UE crosses obstacle ~ t="<<t0<<".."<<t1<<" s\n";
}

// ---------- 3GPP config ----------
static void Configure3gpp(MmWaveHelper* mmw,const std::string& scen,bool useBuildingsCcm){
  std::string plType;
  if      (scen=="UMi") plType="ns3::ThreeGppUmiStreetCanyonPropagationLossModel";
  else if (scen=="UMa") plType="ns3::ThreeGppUmaPropagationLossModel";
  else if (scen=="RMa") plType="ns3::ThreeGppRmaPropagationLossModel";
  else if (scen=="InH") plType="ns3::ThreeGppIndoorOfficePropagationLossModel";
  else std::cout<<"[warn] Unknown plScenario="<<scen<<", keep module default.\n";

  TypeId tid;
  if (!plType.empty() && TypeId::LookupByNameFailSafe(plType,&tid)){
    mmw->SetPathlossModelType(plType);
    std::cout<<"[set] PathlossModel="<<plType<<"\n";
  } else if (!plType.empty()){
    std::cout<<"[warn] "<<plType<<" not found; keep module default.\n";
  }

  if (useBuildingsCcm){
    Ptr<BuildingsChannelConditionModel> ccm = CreateObject<BuildingsChannelConditionModel>();
    Config::SetDefault("ns3::ThreeGppPropagationLossModel::ChannelConditionModel", PointerValue(ccm));
    Config::SetDefault("ns3::ThreeGppChannelModel::ChannelConditionModel",        PointerValue(ccm));
    std::cout<<"[set] ChannelConditionModel=BuildingsChannelConditionModel (LOS bisa terhalang box Building).\n";
  }
}

// ---------- http-like over udp helpers ----------
static uint32_t SamplePositive(Ptr<NormalRandomVariable> rv, uint32_t minBytes=100){
  double v; do { v = rv->GetValue(); } while (v < (double)minBytes);
  return (uint32_t) std::round(v);
}

static void ScheduleUdpObjectBurst(Ptr<Node> sender, Ipv4Address dst, uint16_t port,
                                   uint32_t bytes, uint32_t pktSize,
                                   const DataRate& rate, double tStart)
{
  uint32_t nPkts = std::max(1u, (bytes + pktSize - 1) / pktSize);
  double intervalSec = (double)pktSize * 8.0 / (double)rate.GetBitRate();
  Time interval = Seconds(intervalSec);

  UdpClientHelper cli(dst, port);
  cli.SetAttribute("MaxPackets", UintegerValue(nPkts));
  cli.SetAttribute("Interval",   TimeValue(interval));
  cli.SetAttribute("PacketSize", UintegerValue(pktSize));

  ApplicationContainer app = cli.Install(sender);
  app.Start(Seconds(tStart));
}

// sink throughput sampler (QUIC)
static void UdpSinkTick(Ptr<UdpServer> srv, uint32_t pktSize){
  double now=Simulator::Now().GetSeconds();
  if (gClipLogs && now>gLogLimit+1e-9) return;
  uint64_t curPk = srv->GetReceived();
  uint64_t dBytes = (curPk - lastSrvPk) * pktSize;
  double mbps = dBytes * 8.0 / (gIv * 1e6);
  if (thSinkQuicCsv) thSinkQuicCsv<<now<<","<<mbps<<"\n";
  lastSrvPk = curPk;
  double next=now+gIv; if (!gClipLogs || next<=gLogLimit+1e-9) Simulator::Schedule(Seconds(gIv), &UdpSinkTick, srv, pktSize);
}

// ============================================================================
// MAIN
// ============================================================================
int main(int argc, char* argv[]){
  // CLI defaults
  uint32_t numUe=1, rlcMb=20;
  double simTime=60, startPos=10.0, ueSpeed=0.0, metricsInterval=0.1;
  std::string p2pRate="100Gb/s", p2pDelay="22ms"; uint32_t queueKb=100000000;
  bool useObstacle=false; double obsX1=20, obsX2=40, obsY=10, obsZ=15;
  uint32_t rngRun=1; bool saveFlowXml=true;
  std::string plScenario="UMi"; bool useBuildingsCcm=true;
  double enbX=0.0, enbY=0.0, enbHeight=75.0;
  std::string traffic="DL";

  // HTTP-like params
  uint32_t pages=1, embeds=4;
  double mainMean=11000, mainStd=7700;
  double embMean=7750,  embStd=12600;
  double readTime=10.0, parseTime=0.13;

  // QUIC-like
  std::string quicDataRate="2Gb/s";
  uint32_t udpChunk=1200;

  // RTT probe
  double rttInterval=gRttInterval; uint32_t rttPayload=gRttPayload; uint16_t rttPort=gRttPort;

  CommandLine cmd;
  cmd.AddValue("RngRun","RNG run",rngRun);
  cmd.AddValue("numUe","Number of UEs",numUe);
  cmd.AddValue("simTime","Simulation time (s)",simTime);
  cmd.AddValue("startPos","UE0 start X (m)",startPos);
  cmd.AddValue("ueSpeed","UE speed along +X (m/s)",ueSpeed);

  cmd.AddValue("enbX","BTS/eNB X position (m)", enbX);
  cmd.AddValue("enbY","BTS/eNB Y position (m)", enbY);
  cmd.AddValue("enbHeight","BTS/eNB height (m)", enbHeight);
  cmd.AddValue("traffic","UL (UE->RH) or DL (RH->UE). Default DL.", traffic);

  cmd.AddValue("useObstacle","Create building obstacle (1/0)",useObstacle);
  cmd.AddValue("obsX1","Obstacle x-min (m)",obsX1);
  cmd.AddValue("obsX2","Obstacle x-max (m)",obsX2);
  cmd.AddValue("obsY","Obstacle |y| half-width (m)",obsY);
  cmd.AddValue("obsZ","Obstacle height (m)",obsZ);

  cmd.AddValue("p2pDataRate","Core link data rate",p2pRate);
  cmd.AddValue("p2pDelay","Core link one-way delay",p2pDelay);
  cmd.AddValue("queueSizeKb","Core queue size (KB)",queueKb);
  cmd.AddValue("rlcBufferMb","RLC MaxTx buffer (MB)",rlcMb);
  cmd.AddValue("plScenario","3GPP scenario: UMi|UMa|RMa|InH",plScenario);
  cmd.AddValue("useBuildingsCcm","1=use BuildingsChannelConditionModel",useBuildingsCcm);

  cmd.AddValue("pages","Number of pages",pages);
  cmd.AddValue("embeds","Embedded objects per page",embeds);
  cmd.AddValue("mainMean","Main object mean size (bytes)",mainMean);
  cmd.AddValue("mainStd","Main object stddev (bytes)",mainStd);
  cmd.AddValue("embMean","Embedded object mean size (bytes)",embMean);
  cmd.AddValue("embStd","Embedded object stddev (bytes)",embStd);
  cmd.AddValue("readTime","User reading time per page (s)",readTime);
  cmd.AddValue("parseTime","Parsing time per page (s)",parseTime);

  cmd.AddValue("quicDataRate","UDP app rate (e.g., 2Gb/s)", quicDataRate);
  cmd.AddValue("udpChunk","UDP packet size per chunk (bytes)", udpChunk);

  cmd.AddValue("rttProbeInterval","UDP RTT probe interval (s)", rttInterval);
  cmd.AddValue("rttProbePayload","UDP RTT probe payload bytes", rttPayload);
  cmd.AddValue("rttProbePort","UDP RTT probe port", rttPort);

  cmd.AddValue("metricsInterval","Metrics sampling interval (s)",metricsInterval);
  cmd.Parse(argc, argv);

  RngSeedManager::SetRun(rngRun);
  gIv=metricsInterval; gClipLogs=true; gLogLimit=simTime;

  // ---- RLC/HARQ (aktifkan & set kapasitas buffer) ----
  uint32_t rlcBytes = rlcMb * 1024 * 1024;
  Config::SetDefault("ns3::LteRlcAm::MaxTxBufferSize", UintegerValue(rlcBytes));
  Config::SetDefault("ns3::LteRlcUm::MaxTxBufferSize", UintegerValue(rlcBytes));
  Config::SetDefault("ns3::MmWaveHelper::RlcAmEnabled", BooleanValue(true));
  Config::SetDefault("ns3::MmWaveHelper::HarqEnabled", BooleanValue(true));
  Config::SetDefault("ns3::MmWaveFlexTtiMacScheduler::HarqEnabled", BooleanValue(true));
  std::cout << "[set] RLC MaxTx=" << rlcMb << " MB; HARQ=ON\n";

  // ---- Output files ----
  EnsureDir("logs"); gOutDir=Join("logs", MakeStamp());
  EnsureDir(gOutDir); EnsureDir(Join(gOutDir,"pcap"));
  std::cout<<"[out] logdir="<<gOutDir<<"\n";

  thTotCsv.open( Join(gOutDir,"throughput-quic-total.csv") );
  thPerCsv.open( Join(gOutDir,"throughput-quic-perue.csv") );
  dlyTotCsv.open( Join(gOutDir,"delay-quic-total.csv") );
  lossTotCsv.open( Join(gOutDir,"packetloss-quic-total.csv") );
  qBytesCsv.open( Join(gOutDir,"queue-bytes-quic.csv") );
  qPktsCsv.open ( Join(gOutDir,"queue-pkts-quic.csv") );
  jitTotCsv.open( Join(gOutDir,"jitter-quic-total.csv") );
  jitPerCsv.open( Join(gOutDir,"jitter-quic-perue.csv") );
  rttCsv.open    ( Join(gOutDir,"rtt-quic.csv") );
  thSinkQuicCsv.open( Join(gOutDir,"throughput-sink-quic.csv") );

  thTotCsv<<"Time(s),Throughput(Mbps)\n"; thPerCsv<<"Time(s),UE,Throughput(Mbps)\n";
  dlyTotCsv<<"Time(s),Delay(ms)\n";      lossTotCsv<<"Time(s),LostPackets\n";
  qBytesCsv<<"Time(s),BytesInQueue\n";   qPktsCsv<<"Time(s),PacketsInQueue\n";
  jitTotCsv<<"Time(s),Jitter(ms)\n";     jitPerCsv<<"Time(s),UE,Jitter(ms)\n";
  rttCsv   <<"Time(s),RTT(ms)\n";        thSinkQuicCsv<<"Time(s),Throughput(Mbps)\n";

  // ---- Helpers ----
  Ptr<MmWaveHelper> mmw = CreateObject<MmWaveHelper>();
  Ptr<MmWavePointToPointEpcHelper> epc = CreateObject<MmWavePointToPointEpcHelper>();
  mmw->SetEpcHelper(epc);
  Configure3gpp(PeekPointer(mmw), plScenario, useBuildingsCcm);

  // ---- Core network PGW<->RemoteHost ----
  Ptr<Node> pgw = epc->GetPgwNode();
  NodeContainer remoteHostContainer; remoteHostContainer.Create(1);
  Ptr<Node> remoteHost=remoteHostContainer.Get(0);
  InternetStackHelper internet; internet.Install(remoteHostContainer);

  PointToPointHelper p2p;
  p2p.SetDeviceAttribute("DataRate", StringValue(p2pRate));
  p2p.SetChannelAttribute("Delay", StringValue(p2pDelay));
  std::ostringstream maxS; maxS<<(uint64_t)queueKb*1024ULL<<"B";
  p2p.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize", StringValue(maxS.str()));
  NetDeviceContainer coreDevs = p2p.Install(pgw, remoteHost);

  for (uint32_t i=0;i<coreDevs.GetN();++i){
    Ptr<PointToPointNetDevice> pp = DynamicCast<PointToPointNetDevice>(coreDevs.Get(i));
    if (!pp) continue;
    Ptr<Queue<Packet>> q = pp->GetQueue(); if (!q) continue;
    q->TraceConnectWithoutContext("BytesInQueue", MakeCallback(&QBytesCb));
    q->TraceConnectWithoutContext("PacketsInQueue", MakeCallback(&QPktsCb));
    q->TraceConnectWithoutContext("Drop", MakeCallback(&DropCb));
  }
  // Optional: p2p.EnablePcapAll( Join(gOutDir,"pcap/p2p") );

  // ---- RAN ----
  NodeContainer enb; enb.Create(1);
  NodeContainer ue;  ue.Create(numUe);
  InternetStackHelper ueStack; ueStack.Install(ue); ueStack.Install(enb);

  MobilityHelper enbMob; Ptr<ListPositionAllocator> enbPos = CreateObject<ListPositionAllocator>();
  enbPos->Add(Vector(enbX,enbY,enbHeight));
  enbMob.SetPositionAllocator(enbPos);
  enbMob.SetMobilityModel("ns3::ConstantPositionMobilityModel");
  enbMob.Install(enb);
  std::cout<<"[set] eNB pos=("<<enbX<<","<<enbY<<")  h="<<enbHeight<<" m\n";

  MobilityHelper ueMob; ueMob.SetMobilityModel("ns3::ConstantVelocityMobilityModel"); ueMob.Install(ue);
  for (uint32_t u=0; u<numUe; ++u){
    auto m = ue.Get(u)->GetObject<ConstantVelocityMobilityModel>();
    m->SetPosition(Vector(startPos + 2.0*u, 0, 1));
    m->SetVelocity(Vector(ueSpeed,0,0));
  }

  if (useBuildingsCcm){ BuildingsHelper::Install(enb); BuildingsHelper::Install(ue);
    std::cout<<"[set] BuildingsHelper installed for CCM (building-aware channel condition)\n"; }

  if (useObstacle){
    Ptr<Building> b=CreateObject<Building>();
    b->SetBoundaries(Box(obsX1,obsX2,-obsY,obsY,0,obsZ));
    b->SetBuildingType(Building::Office);
    b->SetExtWallsType(Building::ConcreteWithWindows);
    b->SetNFloors(2); b->SetNRoomsX(1); b->SetNRoomsY(1);
    std::cout<<"[info] obstacle created (geometry active for building-aware channel condition).\n";
    std::cout<<"[note] Obstacle box = ["<<obsX1<<","<<obsX2<<"] x |y|<="<<obsY<<" x z<="<<obsZ<<"\n";
  } else { std::cout<<"[info] no obstacle\n"; }

  PrintObstacleCrossing(startPos, ueSpeed, simTime, obsX1, obsX2, obsY, useObstacle);

  NetDeviceContainer enbDevs = mmw->InstallEnbDevice(enb);
  NetDeviceContainer ueDevs  = mmw->InstallUeDevice(ue);
  Ipv4InterfaceContainer ueIf = epc->AssignUeIpv4Address(ueDevs);
  mmw->AttachToClosestEnb(ueDevs, enbDevs);

  // ---- IP & routes ----
  Ipv4AddressHelper ipv4h; ipv4h.SetBase("1.0.0.0","255.0.0.0");
  Ipv4InterfaceContainer coreIf = ipv4h.Assign(coreDevs);
  Ipv4Address remoteAddr = coreIf.GetAddress(1);
  Ipv4Address ue0Addr    = ueIf.GetAddress(0);

  Ipv4StaticRoutingHelper rh;
  Ptr<Ipv4StaticRouting> rhr = rh.GetStaticRouting(remoteHost->GetObject<Ipv4>());
  rhr->AddNetworkRouteTo(Ipv4Address("7.0.0.0"), Ipv4Mask("255.0.0.0"), 1);
  for (uint32_t i=0;i<ue.GetN();++i){
    Ptr<Ipv4StaticRouting> s = rh.GetStaticRouting(ue.Get(i)->GetObject<Ipv4>());
    s->SetDefaultRoute(epc->GetUeDefaultGatewayAddress(),1);
  }
  for (uint32_t i=0;i<ueIf.GetN(); ++i) ip2ue[ ueIf.GetAddress(i).Get() ] = i;

  std::cout<<"[cfg] traffic="<<traffic<<"\n";
  bool isDL=(traffic=="DL"||traffic=="dl"||traffic=="Dl"||traffic=="dL");

  // ---- UDP data sink ----
  uint16_t dataPort=6001;
  ApplicationContainer sinkApp;
  if (isDL){ UdpServerHelper srv(dataPort); sinkApp = srv.Install(ue.Get(0)); }
  else      { UdpServerHelper srv(dataPort); sinkApp = srv.Install(remoteHost); }
  sinkApp.Start(Seconds(0.0)); sinkApp.Stop(Seconds(simTime+0.5));

  // ---- RTT probe ----
  if (isDL){
    Ptr<UdpRttServer> rttSrv = CreateObject<UdpRttServer>(); rttSrv->Setup(gRttPort);
    ue.Get(0)->AddApplication(rttSrv); rttSrv->SetStartTime(Seconds(0.0)); rttSrv->SetStopTime(Seconds(simTime+0.5));
    Ptr<UdpRttClient> rttCli = CreateObject<UdpRttClient>(); rttCli->Setup(ue0Addr, gRttPort, rttInterval, rttPayload);
    remoteHost->AddApplication(rttCli); rttCli->SetStartTime(Seconds(0.40)); rttCli->SetStopTime(Seconds(simTime));
  } else {
    Ptr<UdpRttServer> rttSrv = CreateObject<UdpRttServer>(); rttSrv->Setup(gRttPort);
    remoteHost->AddApplication(rttSrv); rttSrv->SetStartTime(Seconds(0.0)); rttSrv->SetStopTime(Seconds(simTime+0.5));
    Ptr<UdpRttClient> rttCli = CreateObject<UdpRttClient>(); rttCli->Setup(remoteAddr, gRttPort, rttInterval, rttPayload);
    ue.Get(0)->AddApplication(rttCli); rttCli->SetStartTime(Seconds(0.40)); rttCli->SetStopTime(Seconds(simTime));
  }
  Simulator::Schedule(Seconds(gIv), &RttTick);

  // ---- HTTP-like scheduler ----
  Ptr<NormalRandomVariable> mainRv = CreateObject<NormalRandomVariable>();
  mainRv->SetAttribute("Mean", DoubleValue(mainMean));
  mainRv->SetAttribute("Variance", DoubleValue(mainStd*mainStd));
  Ptr<NormalRandomVariable> embRv = CreateObject<NormalRandomVariable>();
  embRv->SetAttribute("Mean", DoubleValue(embMean));
  embRv->SetAttribute("Variance", DoubleValue(embStd*embStd));

  DataRate rate(quicDataRate);
  double t = 0.5;

  for (uint32_t p=0;p<pages;++p){
    uint32_t mbytes = SamplePositive(mainRv, 200);
    if (isDL) ScheduleUdpObjectBurst(remoteHost, ue0Addr, dataPort, mbytes, udpChunk, rate, t);
    else      ScheduleUdpObjectBurst(ue.Get(0), remoteAddr, dataPort, mbytes, udpChunk, rate, t);

    for (uint32_t k=0;k<embeds;++k){
      uint32_t ebytes = SamplePositive(embRv, 200);
      double toff = 0.02*(k+1);
      if (isDL) ScheduleUdpObjectBurst(remoteHost, ue0Addr, dataPort, ebytes, udpChunk, rate, t+toff);
      else      ScheduleUdpObjectBurst(ue.Get(0), remoteAddr, dataPort, ebytes, udpChunk, rate, t+toff);
    }

    t += (parseTime + readTime);
    if (t>simTime) break;
  }

  // ---- sink throughput sampler ----
  Ptr<UdpServer> us = DynamicCast<UdpServer>(sinkApp.Get(0));
  Simulator::Schedule(Seconds(gIv), &UdpSinkTick, us, udpChunk);

  // ---- FlowMonitor ----
  FlowMonitorHelper fmh; Ptr<FlowMonitor> mon=fmh.InstallAll();
  Ptr<Ipv4FlowClassifier> clf=DynamicCast<Ipv4FlowClassifier>(fmh.GetClassifier());
  Simulator::Schedule(Seconds(gIv), &Sample, mon, clf, numUe);

  // ---- Run ----
  Simulator::Stop(Seconds(simTime+0.5));
  Simulator::Run();

  // ---- summary (berdasarkan sink packets * udpChunk) ----
  {
    Ptr<UdpServer> sp = DynamicCast<UdpServer>(sinkApp.Get(0));
    uint64_t rxBytes = sp? (uint64_t)sp->GetReceived() * udpChunk : 0;
    double avgMbps = (double)rxBytes*8.0/(std::max(0.0001,simTime)*1e6);
    std::cout<<"=== HTTP-like over UDP Summary ("<<(isDL?"DL":"UL")<<") ===\n"
             <<"Total bytes: "<<rxBytes<<"  Avg: "<<std::fixed<<std::setprecision(3)<<avgMbps<<" Mbps\n";
  }

  if (saveFlowXml){ mon->CheckForLostPackets(); mon->SerializeToXmlFile( Join(gOutDir,"flowmon-quic-http.xml"), true, true ); }

  Simulator::Destroy(); return 0;
}
