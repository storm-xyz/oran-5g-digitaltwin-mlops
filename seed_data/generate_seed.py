import csv
import datetime
import os
import random

# Write next to this script instead of the old hardcoded Windows path
# ("d:\\ai telcom\\..."), which does not exist on the Linux host.
SEED_DIR = os.path.dirname(os.path.abspath(__file__))

def generate_elasticmon():
    cells = ['cell_001', 'cell_002', 'cell_003']
    gnb = 'gnb_oran_01'
    start_time = datetime.datetime(2024, 1, 15, 8, 0, 0)
    
    with open(os.path.join(SEED_DIR, 'elasticmon_sample.csv'), 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['timestamp', 'cell_id', 'gnb_id', 'prb_util_dl', 'prb_util_ul', 'cqi_avg', 'rsrp_avg', 'rsrq_avg', 'sinr_avg', 'rrc_connected_ues', 'dl_throughput_mbps', 'ul_throughput_mbps', 'dl_traffic_volume_mb', 'ul_traffic_volume_mb', 'rach_attempts', 'rach_success'])
        
        for i in range(100):
            current_time = start_time + datetime.timedelta(seconds=30 * i)
            is_anomaly = 70 <= i <= 85
            
            for cell in cells:
                if is_anomaly:
                    prb_dl = random.uniform(90, 99)
                    rsrp = random.uniform(-95, -80)
                    ues = int(random.uniform(200, 300))
                else:
                    prb_dl = random.uniform(20, 60)
                    rsrp = random.uniform(-85, -60)
                    ues = int(random.uniform(50, 100))
                
                prb_ul = prb_dl * random.uniform(0.4, 0.6)
                sinr = (rsrp + 103) + random.uniform(-2, 2)
                rsrq = (rsrp + 76) + random.uniform(-2, 2)
                cqi = max(1, min(15, round((sinr + 6.7) / 2.55)))
                
                dl_tput = 150 * (1 - prb_dl/120) * (cqi / 15)
                ul_tput = dl_tput * 0.25
                
                dl_vol = dl_tput * 30 / 8
                ul_vol = ul_tput * 30 / 8
                
                rach_att = int(ues * random.uniform(0.1, 0.3))
                rach_succ = int(rach_att * random.uniform(0.8, 1.0)) if not is_anomaly else int(rach_att * random.uniform(0.4, 0.6))
                
                writer.writerow([
                    current_time.isoformat() + "Z", cell, gnb,
                    f"{prb_dl:.2f}", f"{prb_ul:.2f}", cqi, f"{rsrp:.2f}", f"{rsrq:.2f}", f"{sinr:.2f}",
                    ues, f"{dl_tput:.2f}", f"{ul_tput:.2f}", f"{dl_vol:.2f}", f"{ul_vol:.2f}",
                    rach_att, rach_succ
                ])

def generate_tractor():
    cells = ['cell_001', 'cell_002', 'cell_003']
    gnb = 'gnb_oran_01'
    slices = [1, 2, 3]
    start_time = datetime.datetime(2024, 1, 15, 8, 0, 0)
    
    with open(os.path.join(SEED_DIR, 'tractor_kpm_sample.csv'), 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['timestamp', 'gnb_id', 'cell_id', 'slice_id', 'prb_usage_dl', 'prb_usage_ul', 'avg_throughput_dl_mbps', 'avg_throughput_ul_mbps', 'active_ues', 'rsrp', 'rsrq', 'sinr', 'cqi', 'bler', 'ho_success_count', 'ho_fail_count', 'latency_ms', 'packet_loss_rate'])
        
        for i in range(100):
            current_time = start_time + datetime.timedelta(seconds=30 * i)
            is_anomaly = 50 <= i <= 60
            
            for cell in cells:
                for slice_id in slices:
                    if is_anomaly:
                        sinr = random.uniform(-3, 2)
                        rsrq = random.uniform(-20, -18)
                        dl_tput = random.uniform(10, 30)
                        pl = random.uniform(0.08, 0.15)
                    else:
                        sinr = random.uniform(10, 25)
                        rsrq = random.uniform(-10, -5)
                        dl_tput = random.uniform(50, 200) if slice_id == 1 else random.uniform(10, 50)
                        pl = random.uniform(0.001, 0.01)
                    
                    rsrp = sinr - 103 + random.uniform(-2, 2)
                    cqi = max(1, min(15, round((sinr + 6.7) / 2.55)))
                    prb_dl = min(99, dl_tput / 2)
                    prb_ul = prb_dl * 0.5
                    ul_tput = dl_tput * 0.25
                    ues = int(random.uniform(10, 50))
                    bler = pl * 2
                    ho_succ = int(ues * random.uniform(0.05, 0.1))
                    ho_fail = int(ho_succ * random.uniform(0, 0.1)) if not is_anomaly else int(ho_succ * random.uniform(0.3, 0.6))
                    lat = random.uniform(5, 15) if slice_id == 2 else random.uniform(20, 50)
                    if is_anomaly: lat *= 3
                    
                    writer.writerow([
                        current_time.isoformat() + "Z", gnb, cell, slice_id,
                        f"{prb_dl:.2f}", f"{prb_ul:.2f}", f"{dl_tput:.2f}", f"{ul_tput:.2f}",
                        ues, f"{rsrp:.2f}", f"{rsrq:.2f}", f"{sinr:.2f}", cqi, f"{bler:.4f}",
                        ho_succ, ho_fail, f"{lat:.2f}", f"{pl:.4f}"
                    ])

if __name__ == "__main__":
    generate_elasticmon()
    generate_tractor()
