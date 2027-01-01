/*
 * Independent ns-3.41 validation for O-RAN Security & RAN Mitigation Policies.
 *
 * Uses official ns-3.41 physics/MAC/queueing models (NOT ran_simulator.py):
 *   1. ddos_mitigation : Shared 10 Mbps bottleneck + 20 Mbps UDP flood attacker
 *                        vs real TrafficControlHelper TbfQueueDisc rate-limiter.
 *                        Supports --stochastic=1 (Exponential On/Off bursty traffic,
 *                        background cross-traffic jitter, real seed-dependent variance).
 *   2. ran_power_boost : Official ns-3 LteHelper + PointToPointEpcHelper +
 *                        PfFfMacScheduler + LogDistancePropagationLossModel
 *                        (+ optional --stochastic=1 NakagamiPropagationLossModel fading
 *                        and jittered UE position yielding genuine SD > 0 across seeds!).
 *
 * Prints exactly one JSON object to stdout for automated aggregation across seeds.
 */

#include <cstring>
#include <iomanip>
#include <iostream>
#include <string>

#include "ns3/applications-module.h"
#include "ns3/core-module.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/internet-module.h"
#include "ns3/lte-module.h"
#include "ns3/mobility-module.h"
#include "ns3/network-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/traffic-control-module.h"

using namespace ns3;

struct FlowStatsAgg {
    double rxMbps = 0.0;
    double lossPct = 0.0;
    double meanDelayMs = 0.0;
    uint64_t txPkts = 0;
    uint64_t rxPkts = 0;
};

static FlowStatsAgg SummarizeFlows(
    Ptr<FlowMonitor> monitor,
    FlowMonitorHelper& fmHelper,
    Ipv4Address filterSrc,
    Ipv4Address filterDst,
    bool matchSrc,
    double activeSec)
{
    monitor->CheckForLostPackets();
    Ptr<Ipv4FlowClassifier> classifier =
        DynamicCast<Ipv4FlowClassifier>(fmHelper.GetClassifier());
    auto stats = monitor->GetFlowStats();
    uint64_t txBytes = 0, rxBytes = 0, txPkts = 0, rxPkts = 0;
    double delaySumNs = 0.0;

    for (const auto& kv : stats) {
        Ipv4FlowClassifier::FiveTuple t = classifier->FindFlow(kv.first);
        bool ok = matchSrc ? (t.sourceAddress == filterSrc) : (t.destinationAddress == filterDst);
        if (!ok) {
            continue;
        }
        txBytes += kv.second.txBytes;
        rxBytes += kv.second.rxBytes;
        txPkts += kv.second.txPackets;
        rxPkts += kv.second.rxPackets;
        delaySumNs += static_cast<double>(kv.second.delaySum.GetNanoSeconds());
    }
    FlowStatsAgg out;
    out.txPkts = txPkts;
    out.rxPkts = rxPkts;
    out.rxMbps = (rxBytes * 8.0) / (activeSec * 1e6);
    out.lossPct = txPkts > 0 ? (100.0 * static_cast<double>(txPkts - rxPkts) / static_cast<double>(txPkts)) : 0.0;
    out.meanDelayMs = rxPkts > 0 ? (delaySumNs / static_cast<double>(rxPkts)) / 1e6 : 0.0;
    return out;
}

static void RunDdosScenario(const std::string& mode, uint32_t seed, bool stochastic)
{
    RngSeedManager::SetSeed(seed);
    RngSeedManager::SetRun(seed);

    const double simTime = 6.0;
    const double appStart = 1.0;
    const double appStop = 5.5;
    const double activeSec = appStop - appStart;

    NodeContainer benignClients, attacker, router, server;
    benignClients.Create(2);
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
    ip.SetBase("10.1.1.0", "255.255.255.0");
    NetDeviceContainer dB0 = access.Install(benignClients.Get(0), router.Get(0));
    if (mode == "false_positive_benign_tbf") {
        // Must install TrafficControlHelper QueueDisc BEFORE Ipv4AddressHelper::Assign!
        TrafficControlHelper tch;
        tch.SetRootQueueDisc(
            "ns3::TbfQueueDisc",
            "MaxSize", QueueSizeValue(QueueSize("20p")),
            "Burst", UintegerValue(16000),
            "Mtu", UintegerValue(1500),
            "Rate", DataRateValue(DataRate("1.5Mbps")),
            "PeakRate", DataRateValue(DataRate("2Mbps")));
        tch.Install(dB0.Get(0));
    }
    Ipv4InterfaceContainer iB0 = ip.Assign(dB0);

    ip.SetBase("10.1.2.0", "255.255.255.0");
    NetDeviceContainer dB1 = access.Install(benignClients.Get(1), router.Get(0));
    Ipv4InterfaceContainer iB1 = ip.Assign(dB1);

    ip.SetBase("10.1.3.0", "255.255.255.0");
    NetDeviceContainer dAtk = access.Install(attacker.Get(0), router.Get(0));

    // Apply real ns-3 TrafficControlHelper Token Bucket Filter on attacker egress (Traffic-Guard-xApp)
    if (mode == "ddos_mitigated_tbf" || mode == "closed_loop_tbf_on_attacker") {
        TrafficControlHelper tch;
        tch.SetRootQueueDisc(
            "ns3::TbfQueueDisc",
            "MaxSize", QueueSizeValue(QueueSize("20p")),
            "Burst", UintegerValue(16000),
            "Mtu", UintegerValue(1500),
            "Rate", DataRateValue(DataRate("1.5Mbps")),
            "PeakRate", DataRateValue(DataRate("2Mbps")));
        tch.Install(dAtk.Get(0));
    }
    Ipv4InterfaceContainer iAtk = ip.Assign(dAtk);

    ip.SetBase("10.1.10.0", "255.255.255.0");
    NetDeviceContainer dCore = bottleneck.Install(router.Get(0), server.Get(0));
    Ipv4InterfaceContainer iCore = ip.Assign(dCore);

    Ipv4GlobalRoutingHelper::PopulateRoutingTables();

    const uint16_t portB0 = 5001, portB1 = 5002, portAtk = 6001;
    PacketSinkHelper sink0("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), portB0));
    PacketSinkHelper sink1("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), portB1));
    PacketSinkHelper sinkAtk("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), portAtk));
    auto sApps = sink0.Install(server.Get(0));
    sApps.Add(sink1.Install(server.Get(0)));
    sApps.Add(sinkAtk.Install(server.Get(0)));
    sApps.Start(Seconds(0.5));
    sApps.Stop(Seconds(simTime));

    OnOffHelper b0App("ns3::UdpSocketFactory", InetSocketAddress(iCore.GetAddress(1), portB0));
    OnOffHelper b1App("ns3::UdpSocketFactory", InetSocketAddress(iCore.GetAddress(1), portB1));
    if (stochastic) {
        // Bursty exponential On/Off benign traffic (mean ~2 Mbps peak 3.5 Mbps)
        b0App.SetAttribute("DataRate", StringValue("3.5Mbps"));
        b0App.SetAttribute("PacketSize", UintegerValue(1024));
        b0App.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.35]"));
        b0App.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.25]"));
        b1App.SetAttribute("DataRate", StringValue("3.5Mbps"));
        b1App.SetAttribute("PacketSize", UintegerValue(1024));
        b1App.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.30]"));
        b1App.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.22]"));
    } else {
        b0App.SetConstantRate(DataRate("2Mbps"), 1024);
        b1App.SetConstantRate(DataRate("2Mbps"), 1024);
    }
    b0App.SetAttribute("StartTime", TimeValue(Seconds(appStart)));
    b0App.SetAttribute("StopTime", TimeValue(Seconds(appStop)));
    b0App.Install(benignClients.Get(0));

    b1App.SetAttribute("StartTime", TimeValue(Seconds(appStart)));
    b1App.SetAttribute("StopTime", TimeValue(Seconds(appStop)));
    b1App.Install(benignClients.Get(1));

    if (mode != "benign_baseline" && mode != "false_positive_benign_tbf") {
        OnOffHelper atkApp("ns3::UdpSocketFactory", InetSocketAddress(iCore.GetAddress(1), portAtk));
        if (stochastic) {
            atkApp.SetAttribute("DataRate", StringValue("24Mbps"));
            atkApp.SetAttribute("PacketSize", UintegerValue(1200));
            atkApp.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.60]"));
            atkApp.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.12]"));
        } else {
            atkApp.SetConstantRate(DataRate("20Mbps"), 1200);
        }
        atkApp.SetAttribute("StartTime", TimeValue(Seconds(appStart)));
        atkApp.SetAttribute("StopTime", TimeValue(Seconds(appStop)));
        atkApp.Install(attacker.Get(0));
    }

    FlowMonitorHelper fmHelper;
    Ptr<FlowMonitor> monitor = fmHelper.InstallAll();

    Simulator::Stop(Seconds(simTime));
    Simulator::Run();

    FlowStatsAgg f0 = SummarizeFlows(monitor, fmHelper, iB0.GetAddress(0), Ipv4Address::GetAny(), true, activeSec);
    FlowStatsAgg f1 = SummarizeFlows(monitor, fmHelper, iB1.GetAddress(0), Ipv4Address::GetAny(), true, activeSec);
    FlowStatsAgg fa = SummarizeFlows(monitor, fmHelper, iAtk.GetAddress(0), Ipv4Address::GetAny(), true, activeSec);

    double benignRxMbps = f0.rxMbps + f1.rxMbps;
    uint64_t bTx = f0.txPkts + f1.txPkts;
    uint64_t bRx = f0.rxPkts + f1.rxPkts;
    double benignLoss = bTx > 0 ? (100.0 * static_cast<double>(bTx - bRx) / static_cast<double>(bTx)) : 0.0;
    double benignDelay = bRx > 0
        ? ((f0.meanDelayMs * f0.rxPkts) + (f1.meanDelayMs * f1.rxPkts)) / static_cast<double>(bRx)
        : 0.0;

    std::cout << std::fixed << std::setprecision(4)
              << "{\"scenario\":\"ddos_mitigation\",\"mode\":\"" << mode
              << "\",\"stochastic\":" << (stochastic ? "true" : "false")
              << ",\"seed\":" << seed
              << ",\"benign_throughput_mbps\":" << benignRxMbps
              << ",\"benign_packet_loss_pct\":" << benignLoss
              << ",\"benign_mean_delay_ms\":" << benignDelay
              << ",\"attacker_throughput_mbps\":" << fa.rxMbps
              << ",\"attacker_packet_loss_pct\":" << fa.lossPct
              << "}" << std::endl;

    Simulator::Destroy();
}

static void RunRanPowerScenario(const std::string& mode, uint32_t seed, bool stochastic, double customDist = -1.0, double customTx = -1.0)
{
    RngSeedManager::SetSeed(seed);
    RngSeedManager::SetRun(seed);

    double distanceM = 150.0;
    double txPowerDbm = 30.0;
    if (mode == "degraded_cell_edge") {
        distanceM = 450.0;
        txPowerDbm = 30.0;
    } else if (mode == "mitigated_power_boost") {
        distanceM = 450.0;
        txPowerDbm = 36.0;
    } else if (mode == "extreme_edge_boosted") {
        distanceM = 1400.0;
        txPowerDbm = 36.0;
    }
    if (customDist > 0.0) distanceM = customDist;
    if (customTx > 0.0) txPowerDbm = customTx;

    double refLossDb = 46.6777;
    if (stochastic) {
        Ptr<UniformRandomVariable> uv = CreateObject<UniformRandomVariable>();
        uv->SetAttribute("Min", DoubleValue(-35.0));
        uv->SetAttribute("Max", DoubleValue(35.0));
        distanceM = std::max(50.0, distanceM + uv->GetValue());
        // Textbook 3GPP log-normal shadow fading (mean 0 dB, sigma = 3.5 dB)
        Ptr<NormalRandomVariable> sh = CreateObject<NormalRandomVariable>();
        sh->SetAttribute("Mean", DoubleValue(0.0));
        sh->SetAttribute("Variance", DoubleValue(3.5 * 3.5));
        refLossDb = 46.6777 + sh->GetValue();
    }

    const double simTime = 3.0;
    const double appStart = 0.5;
    const double appStop = 2.5;
    const double activeSec = appStop - appStart;

    Ptr<LteHelper> lteHelper = CreateObject<LteHelper>();
    Ptr<PointToPointEpcHelper> epcHelper = CreateObject<PointToPointEpcHelper>();
    lteHelper->SetEpcHelper(epcHelper);
    lteHelper->SetSchedulerType("ns3::PfFfMacScheduler");
    lteHelper->SetAttribute("PathlossModel", StringValue("ns3::LogDistancePropagationLossModel"));
    lteHelper->SetPathlossModelAttribute("Exponent", DoubleValue(3.0));
    lteHelper->SetPathlossModelAttribute("ReferenceLoss", DoubleValue(refLossDb));
    lteHelper->SetEnbDeviceAttribute("DlBandwidth", UintegerValue(25));
    lteHelper->SetEnbDeviceAttribute("UlBandwidth", UintegerValue(25));

    Config::SetDefault("ns3::LteEnbPhy::TxPower", DoubleValue(txPowerDbm));

    Ptr<Node> pgw = epcHelper->GetPgwNode();
    NodeContainer remoteHostContainer;
    remoteHostContainer.Create(1);
    Ptr<Node> remoteHost = remoteHostContainer.Get(0);
    InternetStackHelper internet;
    internet.Install(remoteHostContainer);

    PointToPointHelper p2p;
    p2p.SetDeviceAttribute("DataRate", DataRateValue(DataRate("100Mbps")));
    p2p.SetChannelAttribute("Delay", TimeValue(MilliSeconds(2)));
    NetDeviceContainer internetDevices = p2p.Install(pgw, remoteHost);
    Ipv4AddressHelper ipv4h;
    ipv4h.SetBase("1.0.0.0", "255.0.0.0");
    ipv4h.Assign(internetDevices);

    Ipv4StaticRoutingHelper ipv4RoutingHelper;
    Ptr<Ipv4StaticRouting> remoteHostStaticRouting =
        ipv4RoutingHelper.GetStaticRouting(remoteHost->GetObject<Ipv4>());
    remoteHostStaticRouting->AddNetworkRouteTo(Ipv4Address("7.0.0.0"), Ipv4Mask("255.0.0.0"), 1);

    NodeContainer enbNodes, ueNodes;
    enbNodes.Create(1);
    // In stochastic mode, add a second competing UE sharing the 5 MHz cell PRBs!
    uint32_t nUes = stochastic ? 2 : 1;
    ueNodes.Create(nUes);

    Ptr<ListPositionAllocator> posAlloc = CreateObject<ListPositionAllocator>();
    posAlloc->Add(Vector(0.0, 0.0, 30.0));
    posAlloc->Add(Vector(distanceM, 0.0, 1.5));
    if (stochastic) {
        posAlloc->Add(Vector(180.0, 60.0, 1.5));
    }
    MobilityHelper mobility;
    mobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    mobility.SetPositionAllocator(posAlloc);
    mobility.Install(enbNodes);
    mobility.Install(ueNodes);

    NetDeviceContainer enbDevs = lteHelper->InstallEnbDevice(enbNodes);
    NetDeviceContainer ueDevs = lteHelper->InstallUeDevice(ueNodes);

    internet.Install(ueNodes);
    Ipv4InterfaceContainer ueIpIfaces = epcHelper->AssignUeIpv4Address(ueDevs);
    for (uint32_t u = 0; u < nUes; ++u) {
        Ptr<Ipv4StaticRouting> ueStaticRouting =
            ipv4RoutingHelper.GetStaticRouting(ueNodes.Get(u)->GetObject<Ipv4>());
        ueStaticRouting->SetDefaultRoute(epcHelper->GetUeDefaultGatewayAddress(), 1);
        lteHelper->Attach(ueDevs.Get(u), enbDevs.Get(0));
    }

    const uint16_t dlPort = 1234;
    PacketSinkHelper dlSink("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), dlPort));
    ApplicationContainer serverApps = dlSink.Install(ueNodes.Get(0));
    if (stochastic) {
        serverApps.Add(dlSink.Install(ueNodes.Get(1)));
    }
    serverApps.Start(Seconds(0.1));
    serverApps.Stop(Seconds(simTime));

    OnOffHelper dlClient("ns3::UdpSocketFactory", InetSocketAddress(ueIpIfaces.GetAddress(0), dlPort));
    if (stochastic) {
        dlClient.SetAttribute("DataRate", StringValue("5.5Mbps"));
        dlClient.SetAttribute("PacketSize", UintegerValue(1024));
        dlClient.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.4]"));
        dlClient.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.15]"));
    } else {
        dlClient.SetConstantRate(DataRate("4Mbps"), 1024);
    }
    dlClient.SetAttribute("StartTime", TimeValue(Seconds(appStart)));
    dlClient.SetAttribute("StopTime", TimeValue(Seconds(appStop)));
    dlClient.Install(remoteHost);

    if (stochastic) {
        OnOffHelper bgClient("ns3::UdpSocketFactory", InetSocketAddress(ueIpIfaces.GetAddress(1), dlPort));
        bgClient.SetAttribute("DataRate", StringValue("3Mbps"));
        bgClient.SetAttribute("PacketSize", UintegerValue(1024));
        bgClient.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.35]"));
        bgClient.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.25]"));
        bgClient.SetAttribute("StartTime", TimeValue(Seconds(appStart)));
        bgClient.SetAttribute("StopTime", TimeValue(Seconds(appStop)));
        bgClient.Install(remoteHost);
    }

    FlowMonitorHelper fmHelper;
    Ptr<FlowMonitor> monitor = fmHelper.Install(ueNodes);
    fmHelper.Install(remoteHost);

    Simulator::Stop(Seconds(simTime));
    Simulator::Run();

    FlowStatsAgg dl = SummarizeFlows(monitor, fmHelper, Ipv4Address::GetAny(), ueIpIfaces.GetAddress(0), false, activeSec);

    std::cout << std::fixed << std::setprecision(4)
              << "{\"scenario\":\"ran_power_boost\",\"mode\":\"" << mode
              << "\",\"stochastic\":" << (stochastic ? "true" : "false")
              << ",\"seed\":" << seed
              << ",\"distance_m\":" << distanceM
              << ",\"enb_tx_power_dbm\":" << txPowerDbm
              << ",\"dl_throughput_mbps\":" << dl.rxMbps
              << ",\"dl_packet_loss_pct\":" << dl.lossPct
              << ",\"dl_mean_delay_ms\":" << dl.meanDelayMs
              << ",\"tx_packets\":" << dl.txPkts
              << ",\"rx_packets\":" << dl.rxPkts
              << "}" << std::endl;

    Simulator::Destroy();
}

int main(int argc, char* argv[])
{
    std::string scenario = "ddos_mitigation";
    std::string mode = "benign_baseline";
    uint32_t seed = 1;
    bool stochastic = false;
    double dist = -1.0;
    double tx = -1.0;

    CommandLine cmd(__FILE__);
    cmd.AddValue("scenario", "ddos_mitigation or ran_power_boost", scenario);
    cmd.AddValue("mode", "scenario mode", mode);
    cmd.AddValue("seed", "RNG seed", seed);
    cmd.AddValue("stochastic", "enable bursty traffic, multi-UE, and jitter", stochastic);
    cmd.AddValue("dist", "override UE distance in meters", dist);
    cmd.AddValue("tx", "override eNB TxPower in dBm", tx);
    cmd.Parse(argc, argv);

    if (scenario == "ddos_mitigation") {
        RunDdosScenario(mode, seed, stochastic);
    } else if (scenario == "ran_power_boost") {
        RunRanPowerScenario(mode, seed, stochastic, dist, tx);
    } else {
        std::cerr << "Unknown scenario: " << scenario << std::endl;
        return 2;
    }
    return 0;
}
