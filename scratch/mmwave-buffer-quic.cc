// mmwave-buffer-quic.cc — ns3-mmwave:new-handover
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

#include "ns3/mmwave-helper.h"
#include "ns3/mmwave-point-to-point-epc-helper.h"
#include "ns3/mmwave-ue-net-device.h"
#include "ns3/epc-tft.h"

#include "ns3/packet-sink.h"
#include "ns3/onoff-application.h"
#include "ns3/udp-socket-factory.h"

#include <sys/stat.h>
#include <ctime>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <unordered_map>
#include <map>
#include <vector>
#include <cstring>

using namespace ns3;
using namespace ns3::mmwave;

NS_LOG_COMPONENT_DEFINE("MmwaveBufferQUIC");

static std::string MakeStamp()
{
  std::time_t t = time(nullptr);
  std::tm tmv;
  localtime_r(&t, &tmv);
  char b[64];
  std::strftime(b, sizeof(b), "%Y-%m-%d_%H-%M-%S", &tmv);
  return b;
}
static void EnsureDir(const std::string &d) { ::mkdir(d.c_str(), 0777); }
static std::string Join(const std::string &a, const std::string &b)
{
  return a.empty() ? b : (a.back() == '/' ? a + b : a + "/" + b);
}

static std::string gOutDir;
static std::ofstream thTotCsv, thPerCsv, dlyTotCsv, lossTotCsv, qBytesCsv, qPktsCsv,
                     jitTotCsv, jitPerCsv, rttCsv;
static double gIv = 0.1, gLogLimit = 0.0;
static bool gClipLogs = true;
static inline bool AllowLogNow()
{
  return !gClipLogs || Simulator::Now().GetSeconds() <= gLogLimit + 1e-9;
}

struct Prev
{
  uint64_t rxB = 0, txP = 0, lostP = 0, rxP = 0;
  double dsum = 0.0, jsum = 0.0;
};
static std::unordered_map<uint32_t, Prev> prevByFlow;
static std::map<uint32_t, uint32_t> ip2ue;

static double gLastRttMs = 0.0;

// === Throughput dari PacketSink (UDP) ===
static Ptr<PacketSink> gSink;
static uint64_t gSinkLastRx = 0;
static double gSinkLastT = 0.0;

static void QBytesCb(uint32_t, uint32_t v)
{
  if (qBytesCsv && AllowLogNow())
    qBytesCsv << Simulator::Now().GetSeconds() << "," << v << "\n";
}
static void QPktsCb(uint32_t, uint32_t v)
{
  if (qPktsCsv && AllowLogNow())
    qPktsCsv << Simulator::Now().GetSeconds() << "," << v << "\n";
}
static void DropCb(Ptr<const Packet>)
{
  if (AllowLogNow())
    std::cout << std::fixed << std::setprecision(3)
              << "DROP core @ " << Simulator::Now().GetSeconds() << "s\n";
}

static void Sample(Ptr<FlowMonitor> fm, Ptr<Ipv4FlowClassifier> clf, uint32_t nUe)
{
  double now = Simulator::Now().GetSeconds();
  if (gClipLogs && now > gLogLimit + 1e-9)
    return;

  static std::vector<double> gLastJ(nUe, 0.0);

  auto stats = fm->GetFlowStats();
  double totMbps = 0, totDelayMs = 0;
  uint64_t totRxPk = 0;
  double totJitMs = 0;
  uint64_t totJS = 0;

  std::vector<double> perUeMbps(nUe, 0), perUeJ(nUe, 0);
  std::vector<uint64_t> perUeJS(nUe, 0);

  for (auto &kv : stats)
  {
    uint32_t fid = kv.first;
    auto &st = kv.second;
    Prev &p = prevByFlow[fid];

    uint64_t dB = (st.rxBytes >= p.rxB) ? (st.rxBytes - p.rxB) : st.rxBytes;
    uint64_t dP = (st.rxPackets >= p.rxP) ? (st.rxPackets - p.rxP) : st.rxPackets;
    double dD = st.delaySum.GetSeconds() - p.dsum;
    double dJ = st.jitterSum.GetSeconds() - p.jsum;
    p.rxB = st.rxBytes;
    p.rxP = st.rxPackets;
    p.dsum = st.delaySum.GetSeconds();
    p.jsum = st.jitterSum.GetSeconds();

    if (!dB)
      continue;

    double mbps = (double)dB * 8.0 / (gIv * 1e6);
    totMbps += mbps;

    if (dP > 0)
    {
      totDelayMs += dD * 1000.0;
      totRxPk += dP;
    }

    uint64_t jS = (dP > 1) ? (dP - 1) : 0;
    if (jS)
    {
      totJitMs += dJ * 1000.0;
      totJS += jS;
    }

    Ipv4FlowClassifier::FiveTuple t = clf->FindFlow(fid);
    auto it = ip2ue.find(t.sourceAddress.Get());
    if (it == ip2ue.end())
      it = ip2ue.find(t.destinationAddress.Get());

    if (it != ip2ue.end() && it->second < nUe)
    {
      perUeMbps[it->second] += mbps;
      if (jS)
      {
        perUeJ[it->second] += dJ * 1000.0;
        perUeJS[it->second] += jS;
      }
    }
  }

  // Throughput tidak lagi ditulis dari FlowMonitor (sudah diganti PacketSink)
  // if (thTotCsv) thTotCsv << now << "," << totMbps << "\n";
  // if (thPerCsv) for (uint32_t u=0; u<nUe; ++u) thPerCsv << now << "," << u << "," << perUeMbps[u] << "\n";

  double avgD = (totRxPk ? totDelayMs / totRxPk : 0.0);
  if (dlyTotCsv)
    dlyTotCsv << now << "," << avgD << "\n";

  if (lossTotCsv)
  {
    uint64_t lost = 0;
    for (auto &kv : fm->GetFlowStats())
      lost += kv.second.lostPackets;
    lossTotCsv << now << "," << lost << "\n";
  }

  double avgJ = (totJS ? totJitMs / totJS : 0.0);
  if (jitTotCsv)
    jitTotCsv << now << "," << avgJ << "\n";

  if (jitPerCsv)
  {
    for (uint32_t u = 0; u < nUe; ++u)
    {
      double aj = (perUeJS[u] ? perUeJ[u] / perUeJS[u] : gLastJ[u]);
      gLastJ[u] = aj;
      jitPerCsv << now << "," << u << "," << aj << "\n";
    }
  }

  // ⬇️ PENTING: jadwal ulang supaya Sample jalan periodik (bug fix)
  Simulator::Schedule(Seconds(gIv), &Sample, fm, clf, nUe);
}

// Throughput QUIC dari PacketSink
static void SinkSample()
{
  double now = Simulator::Now().GetSeconds();
  if (gClipLogs && now > gLogLimit + 1e-9)
    return;

  if (!gSink || !thTotCsv)
  {
    Simulator::Schedule(Seconds(gIv), &SinkSample);
    return;
  }

  uint64_t rx = gSink->GetTotalRx();
  double dt = now - gSinkLastT;
  if (gSinkLastT == 0.0)
  {
    dt = gIv;
  }

  uint64_t dB = (rx >= gSinkLastRx) ? (rx - gSinkLastRx) : 0;
  double mbps = (dt > 0.0 && dB > 0)
                  ? (double)dB * 8.0 / (dt * 1e6)
                  : 0.0;

  thTotCsv << now << "," << mbps << "\n";
  if (thPerCsv)
  {
    thPerCsv << now << "," << 0 << "," << mbps << "\n";
  }

  gSinkLastT = now;
  gSinkLastRx = rx;

  Simulator::Schedule(Seconds(gIv), &SinkSample);
}

static void PrintObstacleCrossing(double x0, double v, double T,
                                  double a, double b, double oy, bool useObs)
{
  std::cout << std::fixed << std::setprecision(3);
  if (!useObs)
  {
    std::cout << "[check] useObstacle=0 => no obstacle.\n";
    return;
  }
  if (oy <= 0)
  {
    std::cout << "[check] obsY<=0 => jalur Y=0 tidak terhalang.\n";
    return;
  }
  if (v == 0)
  {
    bool inside = (x0 >= a && x0 <= b);
    std::cout << "[check] UE statis @x=" << x0 << ", obstacle=[" << a << "," << b
              << "] => " << (inside ? "DI DALAM NLOS" : "TIDAK melintasi") << "\n";
    return;
  }
  double xa = std::min(x0, x0 + v * T);
  double xb = std::max(x0, x0 + v * T);
  if (xb < a || xa > b)
  {
    std::cout << "[check] tidak memotong obstacle.\n";
    return;
  }
  double tEnter = (a - x0) / v;
  double tExit = (b - x0) / v;
  if (tEnter > tExit)
    std::swap(tEnter, tExit);
  std::cout << "[check] UE crosses obstacle ~ t=" << std::max(0.0, tEnter)
            << ".." << std::min(T, tExit) << " s\n";
}

static void Configure3gpp(MmWaveHelper *mmw, const std::string &scen, bool useCcm)
{
  std::string pl;
  if (scen == "UMi")
    pl = "ns3::ThreeGppUmiStreetCanyonPropagationLossModel";
  else if (scen == "UMa")
    pl = "ns3::ThreeGppUmaPropagationLossModel";
  else if (scen == "RMa")
    pl = "ns3::ThreeGppRmaPropagationLossModel";
  else if (scen == "InH")
    pl = "ns3::ThreeGppIndoorOfficePropagationLossModel";
  if (!pl.empty())
  {
    mmw->SetPathlossModelType(pl);
    std::cout << "[set] PathlossModel=" << pl << "\n";
  }
  if (useCcm)
  {
    Ptr<BuildingsChannelConditionModel> ccm = CreateObject<BuildingsChannelConditionModel>();
    Config::SetDefault("ns3::ThreeGppPropagationLossModel::ChannelConditionModel", PointerValue(ccm));
    Config::SetDefault("ns3::ThreeGppChannelModel::ChannelConditionModel", PointerValue(ccm));
    std::cout << "[set] ChannelConditionModel=BuildingsChannelConditionModel (LOS bisa terhalang box Building).\n";
  }
}

// --- UDP RTT probe (echo) ---
static uint16_t gRttPort = 65000;
static double gRttInterval = 0.05;
static uint32_t gRttPayload = 40;
struct ProbeHdr
{
  uint32_t seq;
  uint64_t tsNs;
} __attribute__((packed));

class UdpRttServer : public Application
{
public:
  void Setup(uint16_t p) { m_port = p; }

private:
  void StartApplication() override
  {
    m_sock = Socket::CreateSocket(GetNode(), UdpSocketFactory::GetTypeId());
    m_sock->Bind(InetSocketAddress(Ipv4Address::GetAny(), m_port));
    m_sock->SetRecvCallback(MakeCallback(&UdpRttServer::Rx, this));
  }
  void StopApplication() override
  {
    if (m_sock)
    {
      m_sock->Close();
      m_sock = 0;
    }
  }
  void Rx(Ptr<Socket> s)
  {
    Address from;
    Ptr<Packet> p;
    while ((p = s->RecvFrom(from)))
      s->SendTo(p, 0, from);
  }

  Ptr<Socket> m_sock;
  uint16_t m_port = 0;
};

class UdpRttClient : public Application
{
public:
  void Setup(Ipv4Address dst, uint16_t port, double interval, uint32_t payload)
  {
    m_dst = dst;
    m_port = port;
    m_int = interval;
    m_len = std::max<uint32_t>(payload, sizeof(ProbeHdr));
  }

private:
  void StartApplication() override
  {
    m_sock = Socket::CreateSocket(GetNode(), UdpSocketFactory::GetTypeId());
    m_sock->Bind();
    m_sock->Connect(InetSocketAddress(m_dst, m_port));
    m_sock->SetRecvCallback(MakeCallback(&UdpRttClient::Rx, this));
    Send();
  }

  void StopApplication() override
  {
    if (m_ev.IsPending())
      Simulator::Cancel(m_ev);
    if (m_sock)
    {
      m_sock->Close();
      m_sock = 0;
    }
  }

  void Send()
  {
    ProbeHdr h{m_seq++, (uint64_t)Simulator::Now().GetNanoSeconds()};
    std::vector<uint8_t> buf(m_len, 0);
    std::memcpy(buf.data(), &h, sizeof(h));
    m_sock->Send(Create<Packet>(buf.data(), buf.size()));
    m_ev = Simulator::Schedule(Seconds(m_int), &UdpRttClient::Send, this);
  }

  void Rx(Ptr<Socket> s)
  {
    Address from;
    Ptr<Packet> p;
    while ((p = s->RecvFrom(from)))
    {
      if (p->GetSize() < sizeof(ProbeHdr))
        continue;
      std::vector<uint8_t> b(p->GetSize());
      p->CopyData(b.data(), b.size());
      ProbeHdr h{};
      std::memcpy(&h, b.data(), sizeof(h));
      Time rtt = Simulator::Now() - Time::FromInteger((int64_t)h.tsNs, Time::NS);
      gLastRttMs = rtt.GetSeconds() * 1000.0;
    }
  }

  Ptr<Socket> m_sock;
  Ipv4Address m_dst;
  EventId m_ev;
  uint16_t m_port = 0;
  double m_int = 0.05;
  uint32_t m_len = 40;
  uint32_t m_seq = 0;
};

static void RttTick()
{
  double t = Simulator::Now().GetSeconds();
  if (gClipLogs && t > gLogLimit + 1e-9)
    return;
  if (rttCsv)
    rttCsv << t << "," << gLastRttMs << "\n";
  Simulator::Schedule(Seconds(gIv), &RttTick);
}

int main(int argc, char *argv[])
{
  uint32_t numUe = 1, rlcMb = 20, queueKb = 100000000, rngRun = 1;
  bool saveFlowXml = true, enablePcap = false;
  double simTime = 60, startPos = 10, ueSpeed = 0,
         metricsInterval = 0.1, enbX = 0, enbY = 0, enbH = 30;
  std::string p2pRate = "100Gb/s", p2pDelay = "22ms",
              plScenario = "UMi", traffic = "UL";
  bool useCcm = true, useObs = false, harq = true,
       clipLogsToSimTime = true;
  double ox1 = 20, ox2 = 40, oy = 10, oz = 15, stopGrace = 0.5;
  std::string onRate = "2Gb/s";
  uint32_t pkt = 1400;
  double onT = 1, offT = 0;
  double rttInt = gRttInterval;
  uint32_t rttLen = gRttPayload;
  uint16_t rttPort = gRttPort;

  CommandLine cmd;
  cmd.AddValue("RngRun", "RNG", rngRun);
  cmd.AddValue("numUe", "UEs", numUe);
  cmd.AddValue("simTime", "T", simTime);
  cmd.AddValue("startPos", "x0", startPos);
  cmd.AddValue("ueSpeed", "v", ueSpeed);
  cmd.AddValue("enbX", "eNB X", enbX);
  cmd.AddValue("enbY", "eNB Y", enbY);
  cmd.AddValue("enbHeight", "eNB Z", enbH);
  cmd.AddValue("traffic", "UL|DL", traffic);
  cmd.AddValue("useObstacle", "1/0", useObs);
  cmd.AddValue("obsX1", "ox1", ox1);
  cmd.AddValue("obsX2", "ox2", ox2);
  cmd.AddValue("obsY", "oy", oy);
  cmd.AddValue("obsZ", "oz", oz);
  cmd.AddValue("p2pDataRate", "core rate", p2pRate);
  cmd.AddValue("p2pDelay", "core delay", p2pDelay);
  cmd.AddValue("queueSizeKb", "core KB", queueKb);
  cmd.AddValue("rlcBufferMb", "RLC MB", rlcMb);
  cmd.AddValue("plScenario", "UMi|UMa|RMa|InH", plScenario);
  cmd.AddValue("useBuildingsCcm", "1/0", useCcm);
  cmd.AddValue("onoffDataRate", "UDP rate", onRate);
  cmd.AddValue("packetSize", "UDP pkt", pkt);
  cmd.AddValue("onTime", "onT", onT);
  cmd.AddValue("offTime", "offT", offT);
  cmd.AddValue("rttProbeInterval", "probe dt", rttInt);
  cmd.AddValue("rttProbePayload", "probe bytes", rttLen);
  cmd.AddValue("rttProbePort", "probe port", rttPort);
  cmd.AddValue("metricsInterval", "metrics dt", metricsInterval);
  cmd.AddValue("saveFlowXml", "1/0", saveFlowXml);
  cmd.AddValue("enablePcap", "1/0", enablePcap);
  cmd.AddValue("stopGrace", "extra stop", stopGrace);
  cmd.AddValue("clipLogsToSimTime", "1/0", clipLogsToSimTime);
  cmd.AddValue("harq", "HARQ 1/0", harq);
  cmd.Parse(argc, argv);

  RngSeedManager::SetRun(rngRun);
  gIv = metricsInterval;
  gClipLogs = clipLogsToSimTime;
  gLogLimit = simTime;

  EnsureDir("logs");
  gOutDir = Join("logs", MakeStamp());
  EnsureDir(gOutDir);
  EnsureDir(Join(gOutDir, "pcap"));

  std::cout << "[out] logdir=" << gOutDir << "\n";

  thTotCsv.open(Join(gOutDir, "throughput-quic-total.csv"));
  thPerCsv.open(Join(gOutDir, "throughput-quic-perue.csv"));
  dlyTotCsv.open(Join(gOutDir, "delay-quic-total.csv"));
  lossTotCsv.open(Join(gOutDir, "packetloss-quic-total.csv"));
  qBytesCsv.open(Join(gOutDir, "queue-bytes-quic.csv"));
  qPktsCsv.open(Join(gOutDir, "queue-pkts-quic.csv"));
  jitTotCsv.open(Join(gOutDir, "jitter-quic-total.csv"));
  jitPerCsv.open(Join(gOutDir, "jitter-quic-perue.csv"));
  rttCsv.open(Join(gOutDir, "rtt-quic.csv"));

  thTotCsv << "Time(s),Throughput(Mbps)\n";
  thPerCsv << "Time(s),UE,Throughput(Mbps)\n";
  dlyTotCsv << "Time(s),Delay(ms)\n";
  lossTotCsv << "Time(s),LostPackets\n";
  qBytesCsv << "Time(s),BytesInQueue\n";
  qPktsCsv << "Time(s),PacketsInQueue\n";
  jitTotCsv << "Time(s),Jitter(ms)\n";
  jitPerCsv << "Time(s),UE,Jitter(ms)\n";
  rttCsv << "Time(s),RTT(ms)\n";

  Ptr<MmWaveHelper> mmw = CreateObject<MmWaveHelper>();
  Ptr<MmWavePointToPointEpcHelper> epc = CreateObject<MmWavePointToPointEpcHelper>();
  mmw->SetEpcHelper(epc);
  Configure3gpp(PeekPointer(mmw), plScenario, useCcm);

  uint32_t rlcBytes = rlcMb * 1024 * 1024;
  Config::SetDefault("ns3::LteRlcAm::MaxTxBufferSize", UintegerValue(rlcBytes));
  Config::SetDefault("ns3::LteRlcUm::MaxTxBufferSize", UintegerValue(rlcBytes));
  Config::SetDefault("ns3::MmWaveHelper::RlcAmEnabled", BooleanValue(true));
  Config::SetDefault("ns3::MmWaveHelper::HarqEnabled", BooleanValue(harq));
  Config::SetDefault("ns3::MmWaveFlexTtiMacScheduler::HarqEnabled", BooleanValue(harq));

  Ptr<Node> pgw = epc->GetPgwNode();
  NodeContainer rhc;
  rhc.Create(1);
  Ptr<Node> remoteHost = rhc.Get(0);
  InternetStackHelper stk;
  stk.Install(rhc);

  PointToPointHelper p2p;
  p2p.SetDeviceAttribute("DataRate", StringValue(p2pRate));
  p2p.SetChannelAttribute("Delay", StringValue(p2pDelay));
  std::ostringstream maxS;
  maxS << (uint64_t)queueKb * 1024ULL << "B";
  p2p.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize", StringValue(maxS.str()));
  NetDeviceContainer core = p2p.Install(pgw, remoteHost);

  for (uint32_t i = 0; i < core.GetN(); ++i)
  {
    auto pp = DynamicCast<PointToPointNetDevice>(core.Get(i));
    if (!pp)
      continue;
    auto q = pp->GetQueue();
    if (!q)
      continue;
    q->TraceConnectWithoutContext("BytesInQueue", MakeCallback(&QBytesCb));
    q->TraceConnectWithoutContext("PacketsInQueue", MakeCallback(&QPktsCb));
    q->TraceConnectWithoutContext("Drop", MakeCallback(&DropCb));
  }

  NodeContainer enb;
  enb.Create(1);
  NodeContainer ue;
  ue.Create(numUe);

  InternetStackHelper host;
  host.Install(ue);
  host.Install(enb);

  MobilityHelper enbMob;
  Ptr<ListPositionAllocator> epos = CreateObject<ListPositionAllocator>();
  epos->Add(Vector(enbX, enbY, enbH));
  enbMob.SetPositionAllocator(epos);
  enbMob.SetMobilityModel("ns3::ConstantPositionMobilityModel");
  enbMob.Install(enb);
  std::cout << "[set] eNB pos=(" << enbX << "," << enbY << ")  h=" << enbH << " m\n";

  MobilityHelper ueMob;
  ueMob.SetMobilityModel("ns3::ConstantVelocityMobilityModel");
  ueMob.Install(ue);
  for (uint32_t u = 0; u < numUe; ++u)
  {
    auto m = ue.Get(u)->GetObject<ConstantVelocityMobilityModel>();
    m->SetPosition(Vector(startPos + 2 * u, 0, 1));
    m->SetVelocity(Vector(ueSpeed, 0, 0));
  }

  if (useCcm)
  {
    BuildingsHelper::Install(enb);
    BuildingsHelper::Install(ue);
    std::cout << "[set] BuildingsHelper installed for CCM (building-aware channel condition)\n";
  }

  if (useObs)
  {
    Ptr<Building> b = CreateObject<Building>();
    b->SetBoundaries(Box(ox1, ox2, -oy, oy, 0, oz));
    b->SetBuildingType(Building::Office);
    b->SetExtWallsType(Building::ConcreteWithWindows);
    b->SetNFloors(2);
    b->SetNRoomsX(1);
    b->SetNRoomsY(1);
    std::cout << "[info] obstacle created (geometry active for building-aware channel condition).\n";
    std::cout << "[note] Obstacle box = [" << ox1 << "," << ox2 << "] x |y|<=" << oy << " x z<=" << oz << "\n";
  }
  else
  {
    std::cout << "[info] no obstacle\n";
  }

  double T = simTime;
  PrintObstacleCrossing(startPos, ueSpeed, T, ox1, ox2, oy, useObs);

  NetDeviceContainer enbDevs = mmw->InstallEnbDevice(enb);
  NetDeviceContainer ueDevs = mmw->InstallUeDevice(ue);
  Ipv4InterfaceContainer ueIf = epc->AssignUeIpv4Address(ueDevs);
  mmw->AttachToClosestEnb(ueDevs, enbDevs);

  // Aktivasi bearer pakai IMSI dari MmWaveUeNetDevice
  Ptr<EpcTft> tft = Create<EpcTft>();
  EpsBearer bearer(EpsBearer::GBR_CONV_VOICE);
  for (uint32_t u = 0; u < ueDevs.GetN(); ++u)
  {
    Ptr<NetDevice> dev = ueDevs.Get(u);
    Ptr<MmWaveUeNetDevice> ueNd = DynamicCast<MmWaveUeNetDevice>(dev);
    uint64_t imsi = ueNd ? ueNd->GetImsi() : (uint64_t)(u + 1);
    epc->ActivateEpsBearer(dev, imsi, tft, bearer);
  }

  Ipv4AddressHelper ipv4;
  ipv4.SetBase("1.0.0.0", "255.0.0.0");
  Ipv4InterfaceContainer coreIf = ipv4.Assign(core);
  Ipv4Address rhAddr = coreIf.GetAddress(1), ue0 = ueIf.GetAddress(0);

  Ipv4StaticRoutingHelper rt;
  Ptr<Ipv4StaticRouting> rhRoute = rt.GetStaticRouting(remoteHost->GetObject<Ipv4>());
  rhRoute->AddNetworkRouteTo(Ipv4Address("7.0.0.0"), Ipv4Mask("255.0.0.0"), 1);
  for (uint32_t i = 0; i < ue.GetN(); ++i)
  {
    Ptr<Ipv4StaticRouting> s = rt.GetStaticRouting(ue.Get(i)->GetObject<Ipv4>());
    s->SetDefaultRoute(epc->GetUeDefaultGatewayAddress(), 1);
  }
  for (uint32_t i = 0; i < ueIf.GetN(); ++i)
    ip2ue[ueIf.GetAddress(i).Get()] = i;

  std::cout << "[cfg] traffic=" << traffic << "\n";

  bool isDL = (traffic == "DL" || traffic == "dl" || traffic == "Dl" || traffic == "dL");
  uint16_t dataPort = 6001;
  ApplicationContainer sinkApp;

  if (!isDL)
  {
    // UL: UE -> RemoteHost
    PacketSinkHelper sink("ns3::UdpSocketFactory",
                          InetSocketAddress(Ipv4Address::GetAny(), dataPort));
    sinkApp = sink.Install(remoteHost);
    sinkApp.Start(Seconds(0.0));
    sinkApp.Stop(Seconds(simTime + stopGrace));

    OnOffHelper on("ns3::UdpSocketFactory", InetSocketAddress(rhAddr, dataPort));
    on.SetAttribute("OnTime", StringValue("ns3::ConstantRandomVariable[Constant=1]"));
    on.SetAttribute("OffTime", StringValue("ns3::ConstantRandomVariable[Constant=0]"));
    on.SetAttribute("DataRate", StringValue(onRate));
    on.SetAttribute("PacketSize", UintegerValue(pkt));
    auto app = on.Install(ue.Get(0));
    app.Start(Seconds(0.5));
    app.Stop(Seconds(simTime));

    // RTT probe UL: UE client -> RemoteHost server
    Ptr<UdpRttServer> srv = CreateObject<UdpRttServer>();
    srv->Setup(rttPort);
    remoteHost->AddApplication(srv);
    srv->SetStartTime(Seconds(0.0));
    srv->SetStopTime(Seconds(simTime + stopGrace));

    Ptr<UdpRttClient> cli = CreateObject<UdpRttClient>();
    cli->Setup(rhAddr, rttPort, rttInt, rttLen);
    ue.Get(0)->AddApplication(cli);
    cli->SetStartTime(Seconds(0.4));
    cli->SetStopTime(Seconds(simTime));
  }
  else
  {
    // DL: RemoteHost -> UE
    PacketSinkHelper sink("ns3::UdpSocketFactory",
                          InetSocketAddress(Ipv4Address::GetAny(), dataPort));
    sinkApp = sink.Install(ue.Get(0));
    sinkApp.Start(Seconds(0.0));
    sinkApp.Stop(Seconds(simTime + stopGrace));

    OnOffHelper on("ns3::UdpSocketFactory", InetSocketAddress(ue0, dataPort));
    on.SetAttribute("OnTime", StringValue("ns3::ConstantRandomVariable[Constant=1]"));
    on.SetAttribute("OffTime", StringValue("ns3::ConstantRandomVariable[Constant=0]"));
    on.SetAttribute("DataRate", StringValue(onRate));
    on.SetAttribute("PacketSize", UintegerValue(pkt));
    auto app = on.Install(remoteHost);
    app.Start(Seconds(0.5));
    app.Stop(Seconds(simTime));

    // RTT probe DL: RemoteHost client -> UE server
    Ptr<UdpRttServer> srv = CreateObject<UdpRttServer>();
    srv->Setup(rttPort);
    ue.Get(0)->AddApplication(srv);
    srv->SetStartTime(Seconds(0.0));
    srv->SetStopTime(Seconds(simTime + stopGrace));

    Ptr<UdpRttClient> cli = CreateObject<UdpRttClient>();
    cli->Setup(ue0, rttPort, rttInt, rttLen);
    remoteHost->AddApplication(cli);
    cli->SetStartTime(Seconds(0.4));
    cli->SetStopTime(Seconds(simTime));
  }

  // simpan pointer sink untuk throughput sampling
  gSink = DynamicCast<PacketSink>(sinkApp.Get(0));

  Simulator::Schedule(Seconds(gIv), &RttTick);

  FlowMonitorHelper fmh;
  Ptr<FlowMonitor> mon = fmh.InstallAll();
  Ptr<Ipv4FlowClassifier> clf = DynamicCast<Ipv4FlowClassifier>(fmh.GetClassifier());
  Simulator::Schedule(Seconds(gIv), &Sample, mon, clf, numUe);

  // Throughput total berbasis PacketSink
  Simulator::Schedule(Seconds(gIv), &SinkSample);

  Simulator::Stop(Seconds(simTime + 0.5));
  Simulator::Run();

  auto sp = DynamicCast<PacketSink>(sinkApp.Get(0));
  uint64_t rx = sp ? sp->GetTotalRx() : 0;

  std::cout << "=== QUIC-like Summary (" << (isDL ? "DL" : "UL") << ") ===\n"
            << "Total bytes: " << rx
            << "  Avg: " << std::fixed << std::setprecision(3)
            << (rx * 8.0 / (simTime * 1e6)) << " Mbps\n";

  if (saveFlowXml)
  {
    mon->CheckForLostPackets();
    mon->SerializeToXmlFile(Join(gOutDir, "flowmon-quic.xml"), true, true);
  }

  Simulator::Destroy();
  return 0;
}
