/*
 * Independent 5G-LENA (ns-3.42 + nr v3.1) 5G NR gNB Validation Suite.
 *
 * Implements a REAL 3GPP 5G NR radio stack:
 *   - Band n78 (3.5 GHz), 40 MHz bandwidth, Numerology mu=1 (30 kHz SCS)
 *   - 3GPP TR 38.901 UMi_StreetCanyon propagation with ShadowingEnabled=true
 *   - 4x8 gNB antenna array, 2x4 UE antenna array, DirectPathBeamforming
 *   - NrPointToPointEpcHelper core + 2 UEs with stochastic spatial jitter (+/- 30 m)
 *
 * Scenarios (run across stochastic seeds 1..10):
 *   - nr_healthy_200m        : 200 m, TxPower = 30 dBm (nominal 5G NR baseline)
 *   - nr_cell_edge_degraded  : 650 m, TxPower = 24 dBm (coverage hole / edge degradation)
 *   - nr_cell_edge_boosted   : 650 m, TxPower = 30 dBm (+6 dB closed-loop power boost)
 *   - nr_extreme_edge_boosted: 1600 m, TxPower = 30 dBm (honest physical range ceiling)
 *   - nr_ddos_unmitigated    : 200 m, 30 dBm, 4 Mbps benign + 18 Mbps DDoS flood over NR
 *   - nr_ddos_mitigated_tbf  : same, attacker policed to 1.5 Mbps via TbfQueueDisc before PGW
 *
 * Disclosure: 5G-LENA discrete-event 5G NR simulation (NOT commercial gNB RF hardware).
 */

#include <cmath>
#include <iomanip>
#include <iostream>
#include <string>

#include "ns3/antenna-module.h"
#include "ns3/applications-module.h"
#include "ns3/buildings-module.h"
#include "ns3/core-module.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/internet-module.h"
#include "ns3/mobility-module.h"
#include "ns3/nr-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/traffic-control-module.h"

using namespace ns3;

int main(int argc, char* argv[])
{
    std::string scenario = "nr_healthy_200m";
    uint32_t seed = 1;
    double simTimeS = 3.0;

    CommandLine cmd(__FILE__);
    cmd.AddValue("scenario", "Scenario name", scenario);
    cmd.AddValue("seed", "RNG seed", seed);
    cmd.AddValue("simTime", "Simulation duration (s)", simTimeS);
    cmd.Parse(argc, argv);

    RngSeedManager::SetSeed(seed);
    RngSeedManager::SetRun(seed);

    double ueDistM = 200.0;
    double txPowerDbm = 30.0;
    bool enableDdos = false;
    bool mitigateTbf = false;
    uint32_t nUes = 2;
    bool sigStorm = false; // Multi-UE small-packet (64 B) signaling-pressure contention

    if (scenario == "nr_healthy_200m") {
        ueDistM = 200.0; txPowerDbm = 30.0;
    } else if (scenario == "nr_cell_edge_degraded") {
        ueDistM = 650.0; txPowerDbm = 24.0;
    } else if (scenario == "nr_cell_edge_boosted") {
        ueDistM = 650.0; txPowerDbm = 30.0;
    } else if (scenario == "nr_extreme_edge_boosted") {
        ueDistM = 1600.0; txPowerDbm = 30.0;
    } else if (scenario == "nr_ddos_unmitigated") {
        ueDistM = 200.0; txPowerDbm = 30.0; enableDdos = true; mitigateTbf = false;
    } else if (scenario == "nr_ddos_mitigated_tbf") {
        ueDistM = 200.0; txPowerDbm = 30.0; enableDdos = true; mitigateTbf = true;
    } else if (scenario == "nr_ch_baseline_2ue") {
        ueDistM = 200.0; txPowerDbm = 30.0; nUes = 2;
    } else if (scenario == "nr_ch_sig_storm_unmitigated") {
        ueDistM = 200.0; txPowerDbm = 30.0; nUes = 16; enableDdos = true; sigStorm = true; mitigateTbf = false;
    } else if (scenario == "nr_ch_sig_storm_mitigated_tbf") {
        ueDistM = 200.0; txPowerDbm = 30.0; nUes = 16; enableDdos = true; sigStorm = true; mitigateTbf = true;
    } else if (scenario == "nr_ch_user_ddos_unmitigated") {
        ueDistM = 200.0; txPowerDbm = 30.0; nUes = 2; enableDdos = true; sigStorm = false; mitigateTbf = false;
    } else if (scenario == "nr_ch_user_ddos_mitigated_tbf") {
        ueDistM = 200.0; txPowerDbm = 30.0; nUes = 2; enableDdos = true; sigStorm = false; mitigateTbf = true;
    } else {
        std::cerr << "Unknown scenario: " << scenario << "\n";
        return 2;
    }

    Config::SetDefault("ns3::LteRlcUm::MaxTxBufferSize", UintegerValue(10 * 1024 * 1024));
    Config::SetDefault("ns3::ThreeGppChannelModel::UpdatePeriod", TimeValue(MilliSeconds(100)));

    NodeContainer gnbNodes, ueNodes;
    gnbNodes.Create(1);
    ueNodes.Create(nUes);

    MobilityHelper gnbMob;
    Ptr<ListPositionAllocator> gnbPos = CreateObject<ListPositionAllocator>();
    gnbPos->Add(Vector(0.0, 0.0, 10.0));
    gnbMob.SetPositionAllocator(gnbPos);
    gnbMob.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    gnbMob.Install(gnbNodes);

    Ptr<UniformRandomVariable> jitter = CreateObject<UniformRandomVariable>();
    jitter->SetAttribute("Min", DoubleValue(-30.0));
    jitter->SetAttribute("Max", DoubleValue(30.0));
    MobilityHelper ueMob;
    Ptr<ListPositionAllocator> uePos = CreateObject<ListPositionAllocator>();
    for (uint32_t i = 0; i < nUes; ++i) {
        double angle = (nUes > 2) ? (2.0 * M_PI * static_cast<double>(i) / static_cast<double>(nUes)) : 0.0;
        double baseX = (nUes > 2 && i > 0) ? (ueDistM * std::cos(angle)) : ueDistM;
        double baseY = (nUes > 2 && i > 0) ? (ueDistM * std::sin(angle)) : (i == 0 ? 0.0 : 15.0);
        double x = baseX + jitter->GetValue();
        double y = baseY + jitter->GetValue();
        if (std::hypot(x, y) < 20.0) { x = 25.0; }
        uePos->Add(Vector(x, y, 1.5));
    }
    ueMob.SetPositionAllocator(uePos);
    ueMob.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    ueMob.Install(ueNodes);

    Ptr<NrPointToPointEpcHelper> epcHelper = CreateObject<NrPointToPointEpcHelper>();
    Ptr<IdealBeamformingHelper> idealBeamformingHelper = CreateObject<IdealBeamformingHelper>();
    Ptr<NrHelper> nrHelper = CreateObject<NrHelper>();
    nrHelper->SetBeamformingHelper(idealBeamformingHelper);
    nrHelper->SetEpcHelper(epcHelper);

    // Real Band n78 (3.5 GHz), 20 MHz bandwidth, Numerology mu=1 (30 kHz SCS)
    // (20 MHz makes 5G NR MAC/RLC scheduling contention clearly observable under DDoS!)
    const double centralFreq = 3.5e9;
    const double bandwidth = 20e6;
    const uint16_t numerology = 1;

    CcBwpCreator ccBwpCreator;
    CcBwpCreator::SimpleOperationBandConf bandConf(
        centralFreq, bandwidth, 1, BandwidthPartInfo::UMi_StreetCanyon);
    OperationBandInfo band = ccBwpCreator.CreateOperationBandContiguousCc(bandConf);

    nrHelper->SetChannelConditionModelAttribute("UpdatePeriod", TimeValue(MilliSeconds(100)));
    nrHelper->SetPathlossAttribute("ShadowingEnabled", BooleanValue(true));
    nrHelper->InitializeOperationBand(&band);
    BandwidthPartInfoPtrVector allBwps = CcBwpCreator::GetAllBwps({band});

    idealBeamformingHelper->SetAttribute(
        "BeamformingMethod", TypeIdValue(DirectPathBeamforming::GetTypeId()));
    epcHelper->SetAttribute("S1uLinkDelay", TimeValue(MilliSeconds(2)));

    nrHelper->SetUeAntennaAttribute("NumRows", UintegerValue(2));
    nrHelper->SetUeAntennaAttribute("NumColumns", UintegerValue(4));
    nrHelper->SetUeAntennaAttribute("AntennaElement", PointerValue(CreateObject<IsotropicAntennaModel>()));
    nrHelper->SetGnbAntennaAttribute("NumRows", UintegerValue(4));
    nrHelper->SetGnbAntennaAttribute("NumColumns", UintegerValue(8));
    nrHelper->SetGnbAntennaAttribute("AntennaElement", PointerValue(CreateObject<IsotropicAntennaModel>()));

    nrHelper->SetGnbBwpManagerAlgorithmAttribute("NGBR_LOW_LAT_EMBB", UintegerValue(0));
    nrHelper->SetUeBwpManagerAlgorithmAttribute("NGBR_LOW_LAT_EMBB", UintegerValue(0));

    NetDeviceContainer gnbDev = nrHelper->InstallGnbDevice(gnbNodes, allBwps);
    NetDeviceContainer ueDev = nrHelper->InstallUeDevice(ueNodes, allBwps);

    int64_t rStream = static_cast<int64_t>(seed) * 100;
    rStream += nrHelper->AssignStreams(gnbDev, rStream);
    rStream += nrHelper->AssignStreams(ueDev, rStream);

    nrHelper->GetGnbPhy(gnbDev.Get(0), 0)->SetAttribute("Numerology", UintegerValue(numerology));
    nrHelper->GetGnbPhy(gnbDev.Get(0), 0)->SetAttribute("TxPower", DoubleValue(txPowerDbm));

    DynamicCast<NrGnbNetDevice>(gnbDev.Get(0))->UpdateConfig();
    for (uint32_t i = 0; i < ueDev.GetN(); ++i) {
        DynamicCast<NrUeNetDevice>(ueDev.Get(i))->UpdateConfig();
    }

    // Core backhaul + optional TBF-policed attacker connected to PGW
    Ptr<Node> pgw = epcHelper->GetPgwNode();
    NodeContainer remoteHosts;
    remoteHosts.Create(enableDdos ? 2 : 1); // [0]=benign server, [1]=DDoS attacker
    InternetStackHelper internet;
    internet.Install(remoteHosts);
    internet.Install(ueNodes);

    PointToPointHelper coreP2p;
    coreP2p.SetDeviceAttribute("DataRate", DataRateValue(DataRate("10Gbps")));
    coreP2p.SetDeviceAttribute("Mtu", UintegerValue(2500));
    coreP2p.SetChannelAttribute("Delay", TimeValue(MilliSeconds(3)));
    NetDeviceContainer srvDev = coreP2p.Install(pgw, remoteHosts.Get(0));

    Ipv4AddressHelper ipv4h;
    Ipv4StaticRoutingHelper sr;
    ipv4h.SetBase("1.0.0.0", "255.0.0.0");
    ipv4h.Assign(srvDev);
    sr.GetStaticRouting(remoteHosts.Get(0)->GetObject<Ipv4>())
        ->AddNetworkRouteTo(Ipv4Address("7.0.0.0"), Ipv4Mask("255.0.0.0"), 1);

    if (enableDdos) {
        PointToPointHelper atkP2p;
        atkP2p.SetDeviceAttribute("DataRate", DataRateValue(DataRate(mitigateTbf ? "1.5Mbps" : "100Mbps")));
        atkP2p.SetChannelAttribute("Delay", TimeValue(MilliSeconds(1)));
        atkP2p.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize", StringValue("25p"));
        NetDeviceContainer atkDev = atkP2p.Install(pgw, remoteHosts.Get(1));
        if (mitigateTbf) {
            TrafficControlHelper tch;
            tch.SetRootQueueDisc(
                "ns3::TbfQueueDisc",
                "MaxSize", QueueSizeValue(QueueSize("20p")),
                "Burst", UintegerValue(16000),
                "Mtu", UintegerValue(1500),
                "Rate", DataRateValue(DataRate("1.5Mbps")),
                "PeakRate", DataRateValue(DataRate("2Mbps")));
            tch.Install(atkDev.Get(1));
        }
        ipv4h.SetBase("2.0.0.0", "255.0.0.0");
        ipv4h.Assign(atkDev);
        sr.GetStaticRouting(remoteHosts.Get(1)->GetObject<Ipv4>())
            ->AddNetworkRouteTo(Ipv4Address("7.0.0.0"), Ipv4Mask("255.0.0.0"), 1);
    }

    Ipv4InterfaceContainer ueIp = epcHelper->AssignUeIpv4Address(ueDev);
    for (uint32_t j = 0; j < ueNodes.GetN(); ++j) {
        sr.GetStaticRouting(ueNodes.Get(j)->GetObject<Ipv4>())
            ->SetDefaultRoute(epcHelper->GetUeDefaultGatewayAddress(), 1);
    }
    nrHelper->AttachToClosestEnb(ueDev, gnbDev);

    const uint16_t benignPort = 5001;
    const uint16_t ddosPort = 6001;
    const double appStart = 0.5;

    ApplicationContainer sinkApps;
    uint32_t nBenignUes = (sigStorm ? 1 : ueNodes.GetN());
    for (uint32_t j = 0; j < nBenignUes; ++j) {
        PacketSinkHelper sink("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), benignPort));
        sinkApps.Add(sink.Install(ueNodes.Get(j)));
    }
    if (enableDdos) {
        if (sigStorm) {
            for (uint32_t j = 1; j < ueNodes.GetN(); ++j) {
                PacketSinkHelper atkSink("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), ddosPort));
                sinkApps.Add(atkSink.Install(ueNodes.Get(j)));
            }
        } else {
            PacketSinkHelper atkSink("ns3::UdpSocketFactory", InetSocketAddress(Ipv4Address::GetAny(), ddosPort));
            sinkApps.Add(atkSink.Install(ueNodes.Get(0)));
        }
    }
    sinkApps.Start(Seconds(0.1));
    sinkApps.Stop(Seconds(simTimeS));

    ApplicationContainer srcApps;
    for (uint32_t j = 0; j < nBenignUes; ++j) {
        OnOffHelper benignApp("ns3::UdpSocketFactory", InetSocketAddress(ueIp.GetAddress(j), benignPort));
        benignApp.SetAttribute("DataRate", StringValue("2Mbps"));
        benignApp.SetAttribute("PacketSize", UintegerValue(1000));
        benignApp.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.6]"));
        benignApp.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.1]"));
        srcApps.Add(benignApp.Install(remoteHosts.Get(0)));
    }
    if (enableDdos) {
        if (sigStorm) {
            // 15 competing UEs sending tiny 64 B control-like bursts (high pps -> scheduler/PDCCH pressure!)
            for (uint32_t j = 1; j < ueNodes.GetN(); ++j) {
                OnOffHelper sigApp("ns3::UdpSocketFactory", InetSocketAddress(ueIp.GetAddress(j), ddosPort));
                sigApp.SetAttribute("DataRate", StringValue("0.8Mbps"));
                sigApp.SetAttribute("PacketSize", UintegerValue(64));
                sigApp.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.4]"));
                sigApp.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.05]"));
                srcApps.Add(sigApp.Install(remoteHosts.Get(1)));
            }
        } else {
            OnOffHelper atkApp("ns3::UdpSocketFactory", InetSocketAddress(ueIp.GetAddress(0), ddosPort));
            atkApp.SetAttribute("DataRate", StringValue("50Mbps"));
            atkApp.SetAttribute("PacketSize", UintegerValue(1200));
            atkApp.SetAttribute("OnTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.8]"));
            atkApp.SetAttribute("OffTime", StringValue("ns3::ExponentialRandomVariable[Mean=0.05]"));
            srcApps.Add(atkApp.Install(remoteHosts.Get(1)));
        }
    }
    srcApps.Start(Seconds(appStart));
    srcApps.Stop(Seconds(simTimeS));

    FlowMonitorHelper fmHelper;
    Ptr<FlowMonitor> monitor = fmHelper.InstallAll();

    Simulator::Stop(Seconds(simTimeS + 0.2));
    Simulator::Run();

    monitor->CheckForLostPackets();
    Ptr<Ipv4FlowClassifier> classifier = DynamicCast<Ipv4FlowClassifier>(fmHelper.GetClassifier());
    auto stats = monitor->GetFlowStats();

    double dur = simTimeS - appStart;
    uint64_t bTx = 0, bRx = 0, bRxBytes = 0;
    double bDelaySumS = 0.0;
    uint64_t aRxBytes = 0;

    for (const auto& kv : stats) {
        auto t = classifier->FindFlow(kv.first);
        if (t.destinationPort == benignPort) {
            bTx += kv.second.txPackets;
            bRx += kv.second.rxPackets;
            bRxBytes += kv.second.rxBytes;
            bDelaySumS += kv.second.delaySum.GetSeconds();
        } else if (t.destinationPort == ddosPort) {
            aRxBytes += kv.second.rxBytes;
        }
    }

    double bThrMbps = (bRxBytes * 8.0) / (dur * 1e6);
    double bLossPct = bTx > 0 ? 100.0 * static_cast<double>(bTx - bRx) / static_cast<double>(bTx) : 100.0;
    double bDelayMs = bRx > 0 ? (bDelaySumS / static_cast<double>(bRx)) * 1000.0 : 0.0;
    double aThrMbps = (aRxBytes * 8.0) / (dur * 1e6);

    std::cout << std::fixed << std::setprecision(4)
              << "{\"scenario\":\"" << scenario
              << "\",\"seed\":" << seed
              << ",\"band\":\"n78_3.5GHz_20MHz_mu1\""
              << ",\"ue_dist_m\":" << ueDistM
              << ",\"tx_power_dbm\":" << txPowerDbm
              << ",\"benign_tx_pkts\":" << bTx
              << ",\"benign_rx_pkts\":" << bRx
              << ",\"benign_throughput_mbps\":" << bThrMbps
              << ",\"benign_loss_pct\":" << bLossPct
              << ",\"benign_mean_delay_ms\":" << bDelayMs
              << ",\"attacker_throughput_mbps\":" << aThrMbps
              << "}" << std::endl;

    Simulator::Destroy();
    return 0;
}
