# ورقة اعتماد القرارات والحدود العلمية (مُقدَّمة إلى د. هيثم)

**المشروع:** O-RAN 5G Security & Drift-Aware MLOps Platform *(مع مسار LTE كبنية بث واختبار ضغط)*  
**التاريخ:** 2026-12-31 · **الحالة:** `14/14 Healthy` · **`256 passed`** · **`49/49 acceptance` (`v150`)** · **`oran_5g_flow_ids v4 @champion`** · **`5G-LENA v3.1` + `srsRAN/Open5GS ZMQ`**

تجمع هذه الورقة البنود التي تحتاج **موافقة أكاديمية** (بدلاً من كود إضافي) حتى تُحسَم رسمياً قبل المناقشة:

| البند | القرار / الصياغة المقترحة للمناقشة | الدليل المُثبت | موافقة د. هيثم |
|---|---|---|---|
| **#1 توحيد النطاق والبيانات (`Dataset & Ground Truth`)** | اعتماد **5G O-RAN (`NetsLab-5GORAN-IDD`)** كـ Core المشروع (`IEEE Data Descriptions 2025`, DOI: `10.1109/IEEEDATA.2025.3614167`)، مع **ترقية `oran_5g_flow_ids v4 @champion`** (`50` ميزة: `+service + 8` نسب، `LOAO AUC 0.9756`, `Macro F1 0.9222`, `Benign F1 0.8611`, `0` FP في آخر `150` تدفق Kafka حي!). وتوصيف **LTE** صراحةً كـ *infrastructure streaming & stress-test harness*. | [5G_MODEL_ARENA.md](../evaluation/results/5G_MODEL_ARENA.md), [5G_FEATURE_ABLATION.md](../evaluation/results/5G_FEATURE_ABLATION.md), [5G_ACADEMIC_RIGOR.md](../evaluation/results/5G_ACADEMIC_RIGOR.md) | ☐ موافق ☐ تعديل |
| **#6 إعادة التدريب التكيّفية (`Adaptive Retraining`)** | **`error_trigger` (`4` fits) = `0.8811`** على موجات هجمات 5G (مقابل `static 0.6102` و`periodic_2 0.7417`) **ومربوط حيّاً تلقائياً** كل `300s` في `retraining_trigger.py` (`POST /api/5g/mlops/error-trigger-check` + 3 مقاييس Prometheus + `oran5g_retrain_queue` المبوَّب). ويظل الـ Negative Result لراديو 5G وLTE موثّقاً بصدق. | [5G_FLOW_ADAPTIVE_RETRAINING.md](../evaluation/results/5G_FLOW_ADAPTIVE_RETRAINING.md), [5G_DRIFT_ADAPTATION.md](../evaluation/results/5G_DRIFT_ADAPTATION.md) | ☐ موافق ☐ تعديل |
| **#7 المعالجة الذاتية (`Self-Healing` + `5G NR gNB`)** | تحقق في **4 طبقات مستقلة**: (1) `ran_simulator.py` (`coverage_hole 43%→76.3%`)، (2) `ns-3.41` Mid-Sim & `v3` Closed-Loop (`7.25→68.33→7.42 ms`, `10.58 ms`)، (3) **`5G-LENA v3.1` (`n78 3.5 GHz / 20 MHz / μ=1`, `10` بذور):** `650 m +6 dB` خفّض الفقد `16.21%→8.16%` والتأخير `-59.3%`؛ `1,600 m: 46.7%`؛ `DDoS+TBF: 65.83→6.72 ms (-89.8%)`، (4) **`srsRAN Project gNB + Open5GS 5GC + srsUE (ZMQ)`:** `NGAP=True, RRC=True, PDU=10.45.0.2`, `ping 0.0% / 31.47 ms`, DL `iperf3 -R`: **`25.58→1.258 Mbps (-95.1%)`**. *(بدون عتاد RF/برج مشغّل تجاري).* | [5G_LENA_NR_VALIDATION.md](../evaluation/results/5G_LENA_NR_VALIDATION.md), [SRSRAN_OPEN5GS_ZMQ.md](../evaluation/results/SRSRAN_OPEN5GS_ZMQ.md), [NS3_MID_SIM_CLOSEDLOOP.md](../evaluation/results/NS3_MID_SIM_CLOSEDLOOP.md) | ☐ موافق ☐ تعديل |
| **#8 التوقع (`Forecasting` — `14/15` + `Per-UE`)** | اعتماد **الهدف المزدوج**: **الساعيّ (`h=1`)** متعدد الخلايا على LTE، و**`+5/+10/+15` دقيقة الحيّ (`v4`, صفر تسرّب للاختبار) + `Per-UE`** (`9` UEs) على راديو 5G (`GET /api/5g/forecast?minutes=5\|10\|15&ue_id=<id>`: **`14/15`** فوز مثبت، وتراجع صادق لـ `last_value` على `+15m ulBler` فقط). | [5G_MINUTES_V4.md](../evaluation/results/5G_MINUTES_V4.md), [FORECAST.md](../evaluation/results/FORECAST.md) | ☐ موافق ☐ تعديل |
| **#11 النشر السحابي (`Cloud Deployment`)** | إبقاء الوصف الدقيق **`Cloud-Ready Configuration, Not Cloud-Deployed`** (ملفات Azure/HTTPS جاهزة ومختبرة محلياً بدون اشتراك سحابي مفعّل) ما لم يُفعَّل اشتراك قبل المناقشة. | `docker-compose.cloud.yaml`, `deploy/azure/` | ☐ موافق ☐ تعديل |

## إجراءات يدوية متبقية على الفريق فقط
1. تم تفعيل مفتاح **Gemini API** الجديد (`gemini-3-flash-preview`؛ يُنصح بتدويره بعد ظهوره في محادثة الإعداد).
2. نسخ مجلد **`backups/`** (`20261230_225023`, استرجاع مختبَر في `23s`) إلى فلاشة أو جهاز آخر.
3. فيديو العرض الآلي الصامت جاهز في [demo_walkthrough.mp4](demo_walkthrough.mp4) (`1080p`, `53.4s`) — يبقى تسجيل التعليق الصوتي البشري عبر المتصفح وفق [DEMO_SCRIPT.md](DEMO_SCRIPT.md).
4. ربط المستودع المحلي بـ GitHub Private (اختياري لتفعيل `.github/workflows/ci.yml` تلقائياً).
