"""Builds a real 1080p MP4 defense demo walkthrough video from live UI captures & verified JSON data.

Produces: docs/demo_walkthrough.mp4 (silent H.264 MP4 with crisp captions & data charts).
Honestly labeled: automated walkthrough using live UI captures & real evaluation outputs.
"""

import json
import subprocess
from pathlib import Path

import imageio_ffmpeg
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "evaluation" / "results"
OUT_MP4 = ROOT / "docs" / "demo_walkthrough.mp4"
FRAMES_DIR = ROOT / "docs" / "_video_frames"
FRAMES_DIR.mkdir(parents=True, exist_ok=True)

SHOTS = [
    Path(r"C:\Users\hamoshaosama\.gemini\antigravity\brain\b5b053e0-764d-4551-9459-8dfd881879bc\browser_evidence\fe9f2d69-dca2-43ec-8f75-a32eb63ad0e2\final_step_25.png"),
    Path(r"C:\Users\hamoshaosama\.gemini\antigravity\brain\b5b053e0-764d-4551-9459-8dfd881879bc\browser_evidence\fe9f2d69-dca2-43ec-8f75-a32eb63ad0e2\final_step_38.png"),
]

BG = "#FAF8F5"
TEAL = "#0F766E"
AMBER = "#B45309"
ROSE = "#9F1239"
INK = "#1C1917"
MUTED = "#57534E"
W, H = 1920, 1080


def load_font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def save_canvas(idx: int, draw_fn) -> Path:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    draw_fn(img, draw)
    out = FRAMES_DIR / f"slide_{idx:02d}.png"
    img.save(out)
    return out


def make_header(draw, title: str, subtitle: str):
    draw.rectangle([(0, 0), (W, 130)], fill=TEAL)
    draw.text((80, 28), title, font=load_font(44, bold=True), fill="#FFFFFF")
    draw.text((80, 84), subtitle, font=load_font(24), fill="#CCFBF1")


def make_footer(draw, idx: int, total: int, note: str = ""):
    draw.line([(60, H - 56), (W - 60, H - 56)], fill="#DDD5C7", width=2)
    draw.text((80, H - 44), note or "O-RAN 5G Security & Drift-Aware MLOps · Automated Walkthrough (Silent, Verified Outputs)", font=load_font(20), fill=MUTED)
    draw.text((W - 180, H - 44), f"{idx} / {total}", font=load_font(22, bold=True), fill=TEAL)


def chart_to_pil(fig) -> Image.Image:
    tmp = FRAMES_DIR / "_tmp_chart.png"
    fig.savefig(tmp, dpi=150, facecolor=BG, bbox_inches="tight")
    plt.close(fig)
    im = Image.open(tmp).convert("RGB")
    return im


def paste_fit(canvas: Image.Image, im: Image.Image, box: tuple[int, int, int, int]):
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    scale = min(bw / im.width, bh / im.height)
    nw, nh = int(im.width * scale), int(im.height * scale)
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = x0 + (bw - nw) // 2
    oy = y0 + (bh - nh) // 2
    canvas.paste(resized, (ox, oy))


def main():
    total = 8
    slides = []

    mid = json.loads((RES / "ns3_mid_sim_closedloop.json").read_text(encoding="utf-8"))
    adp = json.loads((RES / "5g_flow_adaptive_retraining.json").read_text(encoding="utf-8"))
    abl = json.loads((RES / "5g_feature_ablation.json").read_text(encoding="utf-8"))
    rig = json.loads((RES / "5g_academic_rigor.json").read_text(encoding="utf-8"))
    m4 = json.loads((RES / "5g_minutes_v4.json").read_text(encoding="utf-8"))

    # Slide 1: Title Card
    def s1(img, draw):
        draw.rectangle([(0, 0), (W, H)], fill="#0F4C46")
        draw.rectangle([(80, 140), (1840, 150)], fill="#5EEAD4")
        draw.text((120, 220), "O-RAN 5G Digital Twin & Drift-Aware MLOps", font=load_font(66, bold=True), fill="#FFFFFF")
        draw.text((120, 320), "Defense Backup Walkthrough  ·  v4 @champion, 5G-LENA v3.1 & srsRAN/Open5GS ZMQ", font=load_font(31), fill="#99F6E4")
        stats = [("14 / 14", "Healthy Containers"), ("256", "Automated Tests"), ("14 / 15", "5G +5/10/15m Wins"), ("-95.1%", "srsRAN DL Shaping")]
        for i, (num, lbl) in enumerate(stats):
            x = 120 + i * 425
            draw.rounded_rectangle([(x, 470), (x + 380, 650)], radius=18, fill="#115E59", outline="#5EEAD4", width=2)
            draw.text((x + 36, 505), num, font=load_font(54, bold=True), fill="#FFFFFF")
            draw.text((x + 36, 585), lbl, font=load_font(26), fill="#CCFBF1")
        draw.text((120, 760), "Dual-Track Architecture: Real 5G O-RAN IDS (NetsLab-5GORAN-IDD) + LTE Streaming/Closed-Loop Harness", font=load_font(26), fill="#E7E2D8")
        draw.text((120, 820), "Honest Disclosure: Automated silent video built from live UI screenshots and JSON evaluation outputs (no voiceover).", font=load_font(22), fill="#99F6E4")
    slides.append((save_canvas(1, s1), 5.0))

    # Slide 2: Live 5G O-RAN Lab screenshot
    def s2(img, draw):
        make_header(draw, "1. Live Dashboard — 5G O-RAN Lab (CORE)", "Real NetsLab-5GORAN-IDD (45,244 1s RF/MAC rows + 1,723,817 Zeek flows) · v4 @champion · Gemini live")
        if SHOTS[0].exists():
            paste_fit(img, Image.open(SHOTS[0]).convert("RGB"), (60, 150, 1860, 1000))
        make_footer(draw, 2, total)
    slides.append((save_canvas(2, s2), 6.0))

    # Slide 3: Live ns-3.41 & Academic Rigor UI screenshot
    def s3(img, draw):
        make_header(draw, "2. Live UI — Stochastic ns-3.41 & Academic Rigor", "10-seed On/Off + 2 UEs + σ=3.5 dB shadowing + live oran-fastapi v3 closed-loop coupling")
        if SHOTS[1].exists():
            paste_fit(img, Image.open(SHOTS[1]).convert("RGB"), (60, 150, 1860, 1000))
        make_footer(draw, 3, total)
    slides.append((save_canvas(3, s3), 6.0))

    # Slide 4: TRUE Mid-Simulation Closed-Loop ns-3.41 Time-Series Chart!
    def s4(img, draw):
        make_header(draw, "3. True Mid-Simulation Closed-Loop ns-3.41 Recovery", "Attacker steered from 50 Mbps link to 1.5 Mbps TbfQueueDisc scrubber at t = 5.0 s (10 seeds)")
        mb = [b for b in mid["mitigated_bins"] if b["t_start"] >= 0.5]
        ub = [b for b in mid["unmitigated_bins"] if b["t_start"] >= 0.5]
        xs = [0.5 * (b["t_start"] + b["t_end"]) for b in mb]
        fig, ax = plt.subplots(figsize=(11.5, 5.2))
        ax.plot(xs, [b["delay_mean_ms"] for b in ub], "-o", color=ROSE, lw=2.8, label="Unmitigated Control (no defense)")
        ax.plot(xs, [b["delay_mean_ms"] for b in mb], "-s", color=TEAL, lw=3.0, label="Closed-Loop xApp (TBF steering @ t=5.0s)")
        ax.axvspan(2.5, 5.0, color="#FEE2E2", alpha=0.45, label="DDoS Flood Active (24 Mbps)")
        ax.axvline(5.0, color=AMBER, ls="--", lw=2.5, label="Mitigation Trigger (t=5.0s)")
        ax.set_xlabel("Simulation Time (s)", fontsize=13, color=INK)
        ax.set_ylabel("Benign Mean Packet Delay (ms)", fontsize=13, color=INK)
        ax.set_title("Per-0.5s Benign Latency Recovery Across 10 Stochastic Seeds", fontsize=15, fontweight="bold", color=INK)
        ax.grid(alpha=0.25)
        ax.legend(fontsize=11, loc="upper left")
        paste_fit(img, chart_to_pil(fig), (70, 155, 1850, 955))
        s = mid["summary"]
        draw.text((80, 960), f"ns-3.41: {s['baseline_1_0_to_2_5s_delay_ms']} → {s['attack_3_0_to_5_0s_delay_ms']} → {s['post_trigger_mitigated_5_5_to_8_0s_delay_ms']} ms   |   5G-LENA n78 DDoS: 65.83 → 6.72 ms (-89.8%)   |   srsRAN/Open5GS ZMQ: 25.58 → 1.258 Mbps (-95.1%, PDU 10.45.0.2)", font=load_font(19, bold=True), fill=TEAL)
        make_footer(draw, 4, total, "Note: ns-3.41 / 5G-LENA v3.1 (simulation) & srsRAN+Open5GS ZMQ (virtual RF) — NOT commercial tower hardware.")
    slides.append((save_canvas(4, s4), 6.5))

    # Slide 5: 5G Flow Adaptive Retraining Under Evolving Attack Waves!
    def s5(img, draw):
        make_header(draw, "4. Adaptive Retraining on 5G Flow Attack Waves", "Causal evolution: Probe → BruteForce → Web → DoS → DDoS → Mixed (where mean5 cannot classify)")
        pols = ["static", "periodic_2", "ks_drift", "error_trigger", "periodic_1"]
        labels = [f"{p}\n({adp['summary'][p]['total_fits']} fits)" for p in pols]
        vals = [adp["summary"][p]["mean_macro_f1"] for p in pols]
        colors = ["#A8A29E", "#D97706", "#0284C7", TEAL, "#115E59"]
        fig, ax = plt.subplots(figsize=(11.2, 5.1))
        bars = ax.bar(labels, vals, color=colors, width=0.58)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.015, f"{v:.4f}", ha="center", fontsize=13, fontweight="bold", color=INK)
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Mean Macro F1 (Unseen Phases)", fontsize=13, color=INK)
        ax.set_title("error_trigger (4 fits) Captures 98.5% of Full Retraining With 33% Fewer Fits", fontsize=15, fontweight="bold", color=INK)
        ax.grid(axis="y", alpha=0.25)
        paste_fit(img, chart_to_pil(fig), (80, 160, 1840, 960))
        make_footer(draw, 5, total)
    slides.append((save_canvas(5, s5), 6.0))

    # Slide 6: Feature Ablation (service + ratios) & 1.72M Curve
    def s6(img, draw):
        make_header(draw, "5. Non-Leaky Feature Ablation & 1.72M Scaling Curve", "Adding Zeek `service` + ratios cuts FPR from 6.93% → 4.45% with ZERO IPs/ports/UIDs")
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.9))
        ar = abl["results"]
        ax1.bar([r["variant"].split("_", 1)[1] for r in ar], [r["bin_macro_f1"] for r in ar], color=["#94A3B8", TEAL, "#059669", "#D97706"])
        for i, r in enumerate(ar):
            ax1.text(i, r["bin_macro_f1"] + 0.005, f"{r['bin_macro_f1']:.4f}\nFPR {r['bin_fpr']*100:.1f}%", ha="center", fontsize=9.5, fontweight="bold")
        ax1.set_ylim(0.84, 0.96)
        ax1.set_title("LightGBM Feature Ablation (250k)", fontweight="bold")
        ax1.tick_params(axis="x", rotation=18, labelsize=9)
        ax1.grid(axis="y", alpha=0.25)

        cv = rig["full_1_72m_learning_curve"]["curve"]
        ax2.plot([c["train_rows"] / 1000 for c in cv], [c["LightGBM"]["macro_f1"] for c in cv], "-o", color=TEAL, lw=2.6, label="LightGBM")
        ax2.plot([c["train_rows"] / 1000 for c in cv], [c["XGBoost"]["macro_f1"] for c in cv], "-s", color=AMBER, lw=2.6, label="XGBoost")
        ax2.set_xlabel("Training Rows (thousands)")
        ax2.set_ylabel("Macro F1 (345k Fixed Test)")
        ax2.set_title("Full 1.72M Scaling Curve (29.5% collisions)", fontweight="bold")
        ax2.grid(alpha=0.25)
        ax2.legend()
        paste_fit(img, chart_to_pil(fig), (60, 155, 1860, 965))
        make_footer(draw, 6, total)
    slides.append((save_canvas(6, s6), 6.0))

    # Slide 7: 5G +5/+10/+15m Forecast v4 (14/15 Wins!) + XAI Faithfulness
    def s7(img, draw):
        make_header(draw, "6. 5G +5/+10/+15m Forecast v4 (14/15 Wins + Per-UE) & XAI", "Unbiased val-only selection (<=2025-06-25, median_300s kept); only +15m ulBler falls back to last_value")
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.9))
        r15 = [r for r in m4["results"] if r["minutes"] == 15]
        gains = [(r["last_value_mae"] - r["static_mae"]) / r["last_value_mae"] * 100 for r in r15]
        cols = [TEAL if r["static_beats"] else "#94A3B8" for r in r15]
        ax1.bar([f"{r['kpi']}\n{r['static_val_choice'].replace('_', chr(10))}" for r in r15], gains, color=cols)
        for i, g in enumerate(gains):
            ax1.text(i, g + 0.55, f"{g:+.1f}%", ha="center", fontsize=10, fontweight="bold")
        ax1.set_ylim(0, max(gains) + 4.2)
        ax1.tick_params(axis="x", labelsize=9)
        ax1.set_ylabel("MAE Reduction vs last_value (%)")
        ax1.set_title("+15 min Real 5G Radio Gain (v4, 14/15)", fontweight="bold")
        ax1.grid(axis="y", alpha=0.25)

        xm = rig["xai_faithfulness"]["methods"]
        names = list(xm.keys())
        y = np.arange(len(names))
        ax2.barh(y - 0.18, [xm[n]["deletion_auc"] for n in names], 0.35, color=ROSE, label="Deletion AUC (lower better)")
        ax2.barh(y + 0.18, [xm[n]["insertion_auc"] for n in names], 0.35, color=TEAL, label="Insertion AUC (higher better)")
        ax2.set_yticks(y)
        ax2.set_yticklabels(names, fontsize=9)
        ax2.set_xlim(0.75, 1.0)
        ax2.set_title("XAI Faithfulness (n=300)", fontweight="bold")
        ax2.legend(fontsize=8.5, loc="lower left")
        ax2.grid(axis="x", alpha=0.25)
        paste_fit(img, chart_to_pil(fig), (60, 155, 1860, 965))
        make_footer(draw, 7, total)
    slides.append((save_canvas(7, s7), 6.0))

    # Slide 8: Honest Closing Summary
    def s8(img, draw):
        draw.rectangle([(0, 0), (W, H)], fill="#0F4C46")
        draw.text((120, 130), "Summary & Honest Boundaries", font=load_font(56, bold=True), fill="#FFFFFF")
        left_items = [
            "PROVEN ENGINEERING & RIGOR:",
            "• 14/14 Docker services healthy + 256 pytest passing",
            "• oran_5g_flow_ids v4 @champion (AUC 0.9933, LOAO 0.9756)",
            "• Live auto-drift-check + error-trigger-check (every 300s)",
            "• 5G Forecast v4 + Per-UE (9 UEs): 14/15 proven wins",
            "• 5G-LENA v3.1 (n78, 10 seeds): DDoS+TBF 65.8→6.7 ms (-89.8%)",
            "• srsRAN+Open5GS+srsUE (ZMQ): PDU 10.45.0.2, -95.1% DL",
            "• Gemini Copilot live (gemini-3-flash-preview, rules fallback)",
            "• 49/49 acceptance, 1,000 rows/s, 10-min outage, 23s restore",
        ]
        right_items = [
            "HONEST REMAINING BOUNDARIES:",
            "• 5G labels = cyber attacks (no commercial trouble tickets)",
            "• Software 5G NR / ZeroMQ virtual RF (no physical tower SDR)",
            "• 5G radio drift & LTE 4-day retraining: negative results",
            "• Cloud-Ready configuration (no active Azure subscription)",
            "• Single host (copy backups/ off-machine for DR)",
            "• Voiceover demo & Dr. Haitham sign-off pending",
        ]
        for i, line in enumerate(left_items):
            draw.text((120, 260 + i * 62), line, font=load_font(28 if i == 0 else 24, bold=(i == 0)), fill="#5EEAD4" if i == 0 else "#FFFFFF")
        for i, line in enumerate(right_items):
            draw.text((1040, 260 + i * 62), line, font=load_font(28 if i == 0 else 24, bold=(i == 0)), fill="#FDE68A" if i == 0 else "#FEF3C7")
        draw.text((120, 920), "Thank you — Full reproducible evidence in docs/EVIDENCE.md, docs/SIGN_OFF_SHEET.md, evaluation/results/", font=load_font(24), fill="#CCFBF1")
    slides.append((save_canvas(8, s8), 6.0))

    # Concatenate into H.264 MP4 using imageio-ffmpeg!
    concat_file = FRAMES_DIR / "concat.txt"
    lines = []
    for p, dur in slides:
        lines.append(f"file '{p.as_posix()}'")
        lines.append(f"duration {dur}")
    lines.append(f"file '{slides[-1][0].as_posix()}'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-vf", "fps=24,format=yuv420p", "-c:v", "libx264", "-crf", "23", "-preset", "fast",
        str(OUT_MP4),
    ]
    subprocess.run(cmd, check=True)
    # Clean temporary frame files
    for f in FRAMES_DIR.glob("*"):
        f.unlink(missing_ok=True)
    FRAMES_DIR.rmdir()
    print(f"Wrote {OUT_MP4} ({OUT_MP4.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
