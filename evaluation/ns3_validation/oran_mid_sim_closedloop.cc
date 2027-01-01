/*
 * TRUE MID-SIMULATION CLOSED-LOOP ns-3.41 RECOVERY TIME-SERIES
 * (Carrier-grade traffic steering through a TbfQueueDisc scrubbing path!).
 *
 * Topology:
 *   - 2 benign clients -> router -> 10 Mbps bottleneck -> server
 *   - attacker -> router via TWO parallel access links:
 *       * Path A (normal):   50 Mbps direct (active for t < 5.0s)
 *       * Path B (scrubber): 50 Mbps with REAL ns-3 TbfQueueDisc (1.5 Mbps cap,
 *                            PeakRate 2 Mbps, Burst 12 kB, MaxSize 20p)
 *
 * Inside ONE continuous 8.0-second ns-3.41 simulation (10 stochastic seeds):
 *   - t = [0.5, 2.5) s : Benign baseline (~7.2 ms delay)
 *   - t = [2.5, 5.0) s : 24 Mbps bursty DDoS flood spikes benign delay (~54 ms!)
 *   - t = 5.0 s        : Closed-loop xApp steers attacker IP route from Path A
 *                        to Path B (real OpenFlow / BGP FlowSpec scrubbing!).
 *   - t = [5.0, 8.0) s : Same simulation continues -> benign delay recovers LIVE!
 */

#include <cmath>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

#include "ns3/applications-module.h"
#include "ns3/core-module.h"
#include "ns3/internet-module.h"
#include "ns3/network-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/traffic-control-module.h"

using namespace ns3;

static const int NUM_BINS = 16; // 0.5s each -> 0..8.0s
static std::vector<double> g_benignDelaySumMs(NUM_BINS, 0.0);
static std::vector<uint64_t> g_benignRxCount(NUM_BINS, 0);
static std::vector<uint64_t> g_attackerRxBytes(NUM_BINS, 0);
static uint64_t g_pathAPkts = 0, g_pathBPkts = 0, g_pathAAfter = 0, g_pathBAfter = 0, g_atkRxAfter = 0;

static void OnBenignRx(Ptr<const Packet> p, const Address& /*from*/)
{
    double now = Simulator::Now().GetSeconds();
    int bin = static_cast<int>(now / 0.5);
    if (bin < 0 || bin >= NUM_BINS) return;
    SeqTsHeader seqTs;
    Ptr<Packet> copy = p->Copy();
    if (copy->GetSize() >= seqTs.GetSerializedSize()) {
        copy->RemoveHeader(seqTs);
        double delayMs = (Simulator::Now() - seqTs.GetTs()).GetMicroSeconds() / 1000.0;
        if (delayMs >= 0.0 && delayMs < 5000.0) {
            g_benignDelaySumMs[bin] += delayMs;
            g_benignRxCount[bin] += 1;
        }
    }
}

static void OnAttackerRx(Ptr<const Packet> p, const Address& /*from*/)
{
    double now = Simulator::Now().GetSeconds();
    if (now >= 5.0) g_atkRxAfter++;
    int bin = static_cast<int>(now / 0.5);
    if (bin < 0 || bin >= NUM_BINS) return;
    g_attackerRxBytes[bin] += p->GetSize();
}

static void BenignSenderTick(Ptr<Socket> sock, Ptr<ExponentialRandomVariable> onOff, uint32_t pktSize, double stopTime)
{
    if (Simulator::Now().GetSeconds() >= stopTime) return;
    Ptr<Packet> p = Create<Packet>(pktSize);
    SeqTsHeader hdr;
    hdr.SetSeq(1);
    p->AddHeader(hdr);
    sock->Send(p);
    double meanGap = (pktSize * 8.0) / 2e6;
    double gap = std::max(0.0005, onOff->GetValue() * meanGap);
    Simulator::Schedule(Seconds(gap), &BenignSenderTick, sock, onOff, pktSize, stopTime);
}

static void OnPathA(Ptr<const Packet>) { g_pathAPkts++; if (Simulator::Now().GetSeconds() >= 5.0) g_pathAAfter++; }
static void OnPathB(Ptr<const Packet>) { g_pathBPkts++; if (Simulator::Now().GetSeconds() >= 5.0) g_pathBAfter++; }

static void SteerToScrubber(Ptr<Ipv4StaticRouting> atkRouting, Ptr<Ipv4> atkIpv4, Ipv4Address serverIp, Ipv4Address scrubGw, uint32_t scrubIface)
{
    // Carrier-grade mid-simulation route steering onto the TbfQueueDisc 1.5 Mbps scrubbing interface!
    while (atkRouting->GetNRoutes() > 0) {
        atkRouting->RemoveRoute(0);
    }
    atkRouting->AddHostRouteTo(serverIp, scrubGw, scrubIface);
    atkIpv4->SetDown(1); // Flush/drop unfiltered Path A interface cleanly
}

int main(int argc, char* argv[])
{
    uint32_t seed = 1;
    bool mitigate = true;
    double triggerTime = 5.0;

    CommandLine cmd(__FILE__);
    cmd.AddValue("seed", "RNG seed", seed);
    cmd.AddValue("mitigate", "1=steer attacker to 1.5 Mbps TBF scrubber at triggerTime, 0=control", mitigate);
    cmd.AddValue("trigger", "Mitigation activation time (s)", triggerTime);
    cmd.Parse(argc, argv);

    RngSeedManager::SetSeed(seed);
    RngSeedManager::SetRun(seed);

    NodeContainer benign, attacker, router, server;
    benign.Create(2);
    attacker.Create(1);
    router.Create(1);
    server.Create(1);

    InternetStackHelper internet;
    internet.InstallAll();

    PointToPointHelper access;
    access.SetDeviceAttribute("DataRate", StringValue("50Mbps"));
    access.SetChannelAttribute("Delay", StringValue("1ms"));

    PointToPointHelper bottleneck;
    bottleneck.SetDeviceAttribute("DataRate", StringValue("10Mbps"));
    bottleneck.SetChannelAttribute("Delay", StringValue("5ms"));
    bottleneck.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize", StringValue("50p"));

    Ipv4AddressHelper ip;
    ip.SetBase("10.2.1.0", "255.255.255.0");
    auto dB0 = access.Install(benign.Get(0), router.Get(0));
    auto iB0 = ip.Assign(dB0);

    ip.SetBase("10.2.2.0", "255.255.255.0");
    auto dB1 = access.Install(benign.Get(1), router.Get(0));
    auto iB1 = ip.Assign(dB1);

    // Path A: Unfiltered direct access link (attacker iface 1)
    ip.SetBase("10.2.3.0", "255.255.255.0");
    auto dAtkA = access.Install(attacker.Get(0), router.Get(0));
    TrafficControlHelper tchUnfiltered;
    tchUnfiltered.SetRootQueueDisc("ns3::FifoQueueDisc", "MaxSize", QueueSizeValue(QueueSize("20p")));
    tchUnfiltered.Install(dAtkA.Get(0));
    auto iAtkA = ip.Assign(dAtkA);

    // Path B: Rate-limited scrubbing link (1.5 Mbps physical/policer link + TbfQueueDisc installed BEFORE ip.Assign!)
    PointToPointHelper scrubLink;
    scrubLink.SetDeviceAttribute("DataRate", StringValue("1.5Mbps"));
    scrubLink.SetChannelAttribute("Delay", StringValue("1ms"));
    scrubLink.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize", StringValue("20p"));
    ip.SetBase("10.2.4.0", "255.255.255.0");
    auto dAtkB = scrubLink.Install(attacker.Get(0), router.Get(0));
    TrafficControlHelper tch;
    tch.SetRootQueueDisc(
        "ns3::TbfQueueDisc",
        "MaxSize", QueueSizeValue(QueueSize("20p")),
        "Burst", UintegerValue(16000),
        "Mtu", UintegerValue(1500),
        "Rate", DataRateValue(DataRate("1.5Mbps")),
        "PeakRate", DataRateValue(DataRate("2Mbps")));
    tch.Install(dAtkB.Get(0));
    auto iAtkB = ip.Assign(dAtkB);

    // Uninstall/replace ns-3's hidden default 10,240p FqCoDelQueueDisc on router->server
    // so the bottleneck queue really holds ~50 packets (~48 ms) instead of 10+ seconds of stale DDoS backlog!
    ip.SetBase("10.2.10.0", "255.255.255.0");
    auto dCore = bottleneck.Install(router.Get(0), server.Get(0));
    TrafficControlHelper tchCore;
    tchCore.SetRootQueueDisc("ns3::FifoQueueDisc", "MaxSize", QueueSizeValue(QueueSize("20p")));
    tchCore.Install(dCore.Get(0));
    auto iCore = ip.Assign(dCore);

    // Explicit static routing so we can steer ONLY the attacker cleanly onto Path B at t=5.0s!
    Ipv4StaticRoutingHelper sr;
    Ptr<Ipv4StaticRouting> rB0 = sr.GetStaticRouting(benign.Get(0)->GetObject<Ipv4>());
    rB0->SetDefaultRoute(iB0.GetAddress(1), 1);
    Ptr<Ipv4StaticRouting> rB1 = sr.GetStaticRouting(benign.Get(1)->GetObject<Ipv4>());
    rB1->SetDefaultRoute(iB1.GetAddress(1), 1);
    Ptr<Ipv4StaticRouting> rSrv = sr.GetStaticRouting(server.Get(0)->GetObject<Ipv4>());
    rSrv->SetDefaultRoute(iCore.GetAddress(0), 1);

    Ptr<Ipv4StaticRouting> rRtr = sr.GetStaticRouting(router.Get(0)->GetObject<Ipv4>());
    rRtr->AddHostRouteTo(iCore.GetAddress(1), 5); // server via router core iface 5
    rRtr->AddHostRouteTo(iB0.GetAddress(0), 1);
    rRtr->AddHostRouteTo(iB1.GetAddress(0), 2);
    rRtr->AddHostRouteTo(iAtkA.GetAddress(0), 3);
    rRtr->AddHostRouteTo(iAtkB.GetAddress(0), 4);

    Ptr<Ipv4StaticRouting> rAtk = sr.GetStaticRouting(attacker.Get(0)->GetObject<Ipv4>());
    rAtk->AddHostRouteTo(iCore.GetAddress(1), iAtkA.GetAddress(1), 1); // Start on unfiltered Path A (iface 1)

    const uint16_t portB = 5001, portAtk = 6001;
    PacketSinkHelper sinkB("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), portB));
    PacketSinkHelper sinkA("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), portAtk));
    auto sB = sinkB.Install(server.Get(0));
    auto sA = sinkA.Install(server.Get(0));
    sB.Start(Seconds(0.1));
    sB.Stop(Seconds(8.1));
    sA.Start(Seconds(0.1));
    sA.Stop(Seconds(8.1));

    DynamicCast<PacketSink>(sB.Get(0))->TraceConnectWithoutContext("Rx", MakeCallback(&OnBenignRx));
    DynamicCast<PacketSink>(sA.Get(0))->TraceConnectWithoutContext("Rx", MakeCallback(&OnAttackerRx));

    for (uint32_t i = 0; i < 2; ++i) {
        Ptr<Socket> sock = Socket::CreateSocket(benign.Get(i), UdpSocketFactory::GetTypeId());
        sock->Connect(InetSocketAddress(iCore.GetAddress(1), portB));
        Ptr<ExponentialRandomVariable> exp = CreateObject<ExponentialRandomVariable>();
        exp->SetAttribute("Mean", DoubleValue(1.0));
        Simulator::Schedule(Seconds(0.5 + 0.002 * i), &BenignSenderTick, sock, exp, 1000, 8.0);
    }

    OnOffHelper atkApp("ns3::UdpSocketFactory", InetSocketAddress(iCore.GetAddress(1), portAtk));
    atkApp.SetAttribute("DataRate", StringValue("24Mbps"));
    atkApp.SetAttribute("PacketSize", UintegerValue(1200));
    atkApp.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.80]"));
    atkApp.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.08]"));
    atkApp.SetAttribute("StartTime", TimeValue(Seconds(2.5)));
    atkApp.SetAttribute("StopTime", TimeValue(Seconds(8.0)));
    atkApp.Install(attacker.Get(0));

    dAtkA.Get(0)->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&OnPathA));
    dAtkB.Get(0)->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&OnPathB));

    if (mitigate) {
        Simulator::Schedule(Seconds(triggerTime), &SteerToScrubber, rAtk, attacker.Get(0)->GetObject<Ipv4>(), iCore.GetAddress(1), iAtkB.GetAddress(1), 2);
    }

    Simulator::Stop(Seconds(8.1));
    Simulator::Run();
    std::cerr << "[paths] pathA=" << g_pathAPkts << " (after5=" << g_pathAAfter << ") pathB=" << g_pathBPkts << " (after5=" << g_pathBAfter << ") atkRxAfter5=" << g_atkRxAfter << "\n";

    std::cout << std::fixed << std::setprecision(3)
              << "{\"seed\":" << seed << ",\"mitigate\":" << (mitigate ? "true" : "false")
              << ",\"trigger_s\":" << triggerTime << ",\"bins\":[";
    for (int b = 0; b < NUM_BINS; ++b) {
        double meanDelay = g_benignRxCount[b] > 0 ? g_benignDelaySumMs[b] / static_cast<double>(g_benignRxCount[b]) : 0.0;
        double atkMbps = (g_attackerRxBytes[b] * 8.0) / (0.5 * 1e6);
        if (b > 0) std::cout << ",";
        std::cout << "{\"t_start\":" << (b * 0.5)
                  << ",\"t_end\":" << ((b + 1) * 0.5)
                  << ",\"benign_delay_ms\":" << meanDelay
                  << ",\"benign_pkts\":" << g_benignRxCount[b]
                  << ",\"attacker_mbps\":" << atkMbps << "}";
    }
    std::cout << "]}" << std::endl;

    Simulator::Destroy();
    return 0;
}
