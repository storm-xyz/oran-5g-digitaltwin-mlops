# مصفوفة الإثبات

آخر تحديث: **2026-12-23** على Docker Desktop محليًا (Windows 11 Pro، WSL2).
**مُثبت** = يوجد تشغيل ونتيجة محفوظة. **جزئي** = جزء من المعيار فقط. **غير منفَّذ** = لا يوجد دليل.

| البند | الحالة | الدليل | ما لم يُثبت / يحتاج موارد خارجية |
|---|---|---|---|
| Dataset & Ground Truth | جزئي | [provenance.json](../evaluation/results/provenance.json)، [timestamp_validation.json](../evaluation/results/timestamp_validation.json) (1,959,516 صف، 0 أخطاء توقيت؛ **الساعتان `22:00` و`23:00` مفقودتان يوميًا** مما يفسّر 80,726 فجوة `3h–6h`؛ توزيع اللواحق `L=1,889,843`, `T=67,524`, `N=1,075` على 11 خلية، `GUL=879`, `PS01=98`, `SC01=97`) | لا يوجد Ground Truth؛ الـ Label قاعدة Threshold. البيانات **LTE ساعيّة** وليست 5G NR. فحص التوقيت داخلي (ذروة Throughput ليلًا عند `02:00` لقلة الازدحام، وأدنى قيمة `05:00`) ولا يوجد مصدر OSS/NTP خارجي للتحقق من المنطقة الزمنية |
| Scientific AI Evaluation | مُثبت (تفوّق ذو دلالة إحصائية في الإنذار المبكر +3h و+6h) | [REPORT.md](../evaluation/results/REPORT.md) (`T0`, `T1`, `T1b`, `T2` `+1h`, `T3` `+3h`, `T6` `+6h`، `temporal` و`unseen_cell`، إضافة `IsolationForest` غير الخاضع للإشراف، وCI عبر cell-bootstrap مقارنة بـ `baseline_rule_at_t`): في `+3h` مكسب F1 = **`+0.0243`** (`95% CI [+0.0148, +0.0341]`) وفي `+6h` مكسب F1 = **`+0.0327`** (`95% CI [+0.0196, +0.0471]`) | في `+1h` (`T2`) تقارب مع قاعدة الـ Persistence (`+0.0036`, CI يشمل الصفر)؛ وفي نفس الساعة بدون KPIs القاعدة (`T1`) الـ F1 حوالي `0.52` |
| Feature Consistency (31) | مُثبت | أُعيد تشغيلها محليًا في 2026-12-22: `tests/test_feature_contract.py` (3/3)، `tests/test_feature_contract_full.py` (2/2 — `replayed=False/True`, فرق `< 1e-6`)، `tests/test_train_serve_parity.py` (6/6)، `tests/test_restart_state.py` (6/6) | انهيار مفاجئ يفقد التاريخ غير المحفوظ، وأكثر من worker يحتاج Redis |
| Retrain → Gate → Register → Reload → Serving | مُثبت (خام + حيّ) | لوج خام من هذه الآلة: [live_auto_retrain_log.txt](../evaluation/results/live_auto_retrain_log.txt) (`LightGBM v1` ← Drift `0%→14.3%→28.6%→85.7%` ← `RETRAIN` ← `XGBoost v2` تفوّق على `v1` `0.9719 >= 0.9660` ← `PROMOTED` ← `reload` ← serving فعلي). وأيضًا [e2e_lifecycle.json](../evaluation/results/e2e_lifecycle.json) و[clean_deploy/e2e_lifecycle.json](../evaluation/results/clean_deploy/e2e_lifecycle.json) | — |
| Champion/Challenger & Rollback | مُثبت | [e2e_lifecycle.json](../evaluation/results/e2e_lifecycle.json)، [clean_deploy/e2e_lifecycle.json](../evaluation/results/clean_deploy/e2e_lifecycle.json)، `tests/test_promotion_gate.py` (4/4)، `tests/test_model_lifecycle.py` (5/5). تم إصلاح `fastapi_app/model_loader.py` بحيث يعيد `/api/models/history` حقل `aliases: ["champion"]` بدقة في MLflow 2.19 | الـ Rollback يسمح بالرجوع إلى إصدار رفضته البوابة بقرار المشغّل |
| Adaptive vs Periodic Retraining | جزئي / تم فحص الحساسية | [RETRAINING.md](../evaluation/results/RETRAINING.md) + [RETRAINING_SENSITIVITY.md](../evaluation/results/RETRAINING_SENSITIVITY.md) (فحص عتبات `0.05..0.30` على البيانات الطبيعية + **إزاحة اصطناعية مضبوطة** بعد block 2 أثبتت استجابة `drift@0.30` بـ **4 تدريبات** مقابل **6** للدوري و**1** للثابت) | على البيانات الطبيعية ذات 4 أيام فقط لا يوجد Drift حقيقي كبير (`static=0.7075`, `periodic=0.7058`)؛ إثبات فائدة طويلة الأمد يحتاج بيانات أسابيع/شهور |
| Self-Healing | جزئي (محاكاة) | [selfheal.json](../evaluation/results/selfheal.json): كشف 100/100، الإجراء الأول صحيح 97/100، صفر إنذارات كاذبة على 600 قراءة سليمة، مقارنة Before/During/After و`window_control` مقابل `window_loop`؛ `tests/test_rca.py` (2/2) | **أثر الإجراء على الشبكة مُفترَض** ولا يُثبت دون RAN حقيقي أو محاكي (مثل srsRAN/OAI/NS-3). الأعطال من نفس أنماط التدريب فالنتيجة متفائلة |
| Forecasting | جزئي | [FORECAST.md](../evaluation/results/FORECAST.md) (MAE وRMSE على مستوى الخلية لآفاق 1/2/3 **ساعات**؛ `mean6=19`, `persistence=11`) | البيانات **ساعيّة**؛ لذلك لا يمكن إثبات دقة 5/10/15 **دقيقة** على هذا الملف (يحتاج Telemetry بدقة دقائق) |
| Security | مُثبت للـ Routes وNginx والأسرار المحلية | [routes_audit.json](../evaluation/results/routes_audit.json) (51/51 نجاح: 22 GET routes ترجع `200 JSON`، كل الـ 10 POST routes ترفض الطلب بدون مفتاح أو بمفتاح خاطئ بـ `401`، رؤوس أمان Nginx متوفرة، `/.env` و`/.git/config` و`/credentials.sh` لا تسرّب أسرار). المنافذ على `127.0.0.1` فقط. `docker-compose.cloud.yaml` يفشل مغلقًا إذا غابت متغيرات `SITE_HOST`/`SITE_USER`/`SITE_PASSWORD_HASH`. **(2026-12-23):** تم تدوير `API_KEY` (القديم `401`، الجديد `200`)، و`GRAFANA_ADMIN_PASSWORD` (`200`)، و`INFLUXDB_PASSWORD`، و`INFLUXDB_TOKEN` (الجديد `200` وحُذف القديم)، وحُذف `.env.bak.pre-rotation` | القراءة محليًا بلا تسجيل دخول. مفتاح `GEMINI_API_KEY` خارجي ويجب تدويره يدويًا من Google AI Studio قبل أي مشاركة خارجية |
| Failure Recovery | مُثبت (خدمة واحدة كل مرة) | [recovery.json](../evaluation/results/recovery.json): إيقاف MLflow ثم InfluxDB ثم Kafka؛ `/predict` استمر، `/reload` رد `503`، والإدخال عاد بعد التشغيل | لم يُختبر فقد الـ volumes الكامل |
| Monitoring, Prometheus & Alerting | مُثبت مع حدود | واجهة React حية على `http://localhost` (11/11 حاويات `healthy`)، Grafana على `http://localhost:3001`، ومصدّر Prometheus مدمج على `GET /metrics` (`http://localhost:8000/metrics` وعبر Nginx `http://localhost/metrics` يرجع `200 OK`)، وموزّع تنبيهات غير حاجب لـ Telegram/Webhook مع Cooldown (`fastapi_app/services/alert_notifier.py` + `tests/test_observability_and_alerts.py`)، و[ws_load.json](../evaluation/results/ws_load.json) (50 عميل/60 ثانية، 0 فشل) | قيم PRB وSINR وRSRP وLatency مُصنَّعة. تنبيهات Telegram/Webhook تتطلب ضبط `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` أو `ALERT_WEBHOOK_URL` في `.env` |
| Deployment (نسخة نظيفة) | مُثبت محلياً | [clean_deploy](../evaluation/results/clean_deploy) + التشغيل الحالي الكامل على Windows/Docker Desktop (2026-12-22: 11/11 حاويات `healthy`، كل الروابط `200`) | لم يُختبر على جهاز ثالث خارجي |
| Cloud Deployment | مجهَّز ومتحقَّق من YAML ولم يُنشر | `docker-compose.cloud.yaml` + `deploy/azure/` اجتازا فحص `docker compose config --quiet` مع متغيرات الاختبار ويفشلان مغلقين بدونها | يتطلب اشتراك Azure/VM مدفوع لتنفيذ نشر سحابي فعلي حيّ |
| Documentation, Git & CI/CD | مُوحَّد ومُثبت | حُدّث `README.md` بربط معمارية O-RAN الرسمية، ومستودع Git (`main`) مع مسار GitHub Actions CI ([ci.yml](../.github/workflows/ci.yml))؛ [demo.json](../evaluation/results/demo.json) (24/24 نجاح في 2026-12-23) | — |

## ملخص نتائج التحقق المُعاد تشغيله في 2026-12-23

- **Unit, Parity, Security & Observability Tests (`pytest tests -v`):** `52/52 PASS, 0 FAIL` (شاملة `test_observability_and_alerts.py` لـ `/metrics` و`alert_notifier.py` بالإضافة لجميع اختبارات العقود والتطابق والأمان).
- **Live Route & Security Audit (`routes_audit.py`):** `51/51 PASS, 0 FAIL` (`22` GET `200 OK`، `10×2` POST auth `401`، Nginx headers + secret leak checks، زمن `/api/copilot/suggestions` = `646.2 ms`، ومسار Prometheus `/metrics` = `200 OK` مباشرة وعبر Nginx).
- **Live End-to-End MLOps Lifecycle (`e2e_lifecycle.py`):** `12/12 PASS, 0 FAIL` (تدريب وترقية `v15` ← `reload` ← خدمة فعلية ← `rollback` إلى `v14` ← استعادة `v15` ← رفض نموذج أضعف، مع `430` طلب `/predict` متوازي و`0` فشل).
- **Live Full Closed-Loop Demo (`demo.py`):** `24/24 PASS, 0 FAIL` (حقن الـ 5 أعطال ← كشف ← RCA ← WebSocket ← استعادة، وتدريب خلفية على CSV دون المساس بالـ `@champion`).
- **Multi-Horizon Scientific Evaluation (`evaluate.py --max-cells 2000`):** تفوّق إحصائي دال لـ XGBoost على قاعدة الـ Persistence في أفق **3 ساعات** (`+0.0243` F1، فترة ثقة 95% `[+0.0148, +0.0341]`) وأفق **6 ساعات** (`+0.0327` F1، فترة ثقة 95% `[+0.0196, +0.0471]`)، إضافة إلى تقييم `IsolationForest` غير الخاضع للإشراف على الميزات الخالية من التسريب (`T1`/`T1b`).
- **Live Auto-Retrain Log (`live_auto_retrain_log.txt`):** `LightGBM v1` ← Drift `85.71% (6/7)` ← `XGBoost v2` (`0.9719 >= 0.9660`) ← `PROMOTED v2 → 'champion'` ← hot reload ناجح.
- **Timestamp Validation (`timestamp_validation.json`):** `1,959,516` صف، `0` تواريخ غير قابلة للقراءة، `98/106` ساعة موجودة (الساعتان `22:00` و`23:00` غائبتان في الأيام الأربعة).
- **Retraining Sensitivity (`RETRAINING_SENSITIVITY.md`):** مسح عتبات `0.05..0.30` + اختبار إزاحة اصطناعية مضبوطة (`drift@0.30` أطلق 4 تدريبات مقابل 6 للدوري و1 للثابت).

## ملاحظات مهمة للعرض

- دقة `99%–100%` الظاهرة في الواجهة وMLflow هي مطابقة قاعدة الـ Label على بيانات جزء منها مُصنَّع. **لا تعرضها كدليل على تفوّق الـ AI.** الرقم العلمي الصادق موجود في `REPORT.md`.
- أزرار `Inject Chaos` و`Remediate` محاكاة داخل الـ API.
- الـ Copilot يعود تلقائيًا إلى محرك القواعد (`source="rules"`) عند نفاد حصة Gemini أو بطئه.

## أعطال كشفها التشغيل الحيّ وأُصلحت

1. بعد أول ترقية بـ hot reload، كانت خدمة التدريب تعجز عن تقييم الـ champion (`Permission denied`)، فيُرفض كل نموذج لاحق.
2. فشل تحميل الـ champion كان يسمح بخدمة أحدث إصدار ولو رفضته البوابة.
3. الـ Rollback كان يعلن النجاح وإن فشل تحديث الـ alias.
4. على Windows، نسخة `git clone` جديدة كانت تنتج حاويات لا تقلع (CRLF في سكربتات الدخول).
5. كان Kafka يقع مرة عند الإقلاع (ZooKeeper غير جاهز، أو تسجيله القديم ما زال موجوداً) فلا يبدأ خط البيانات.
6. ازدحام الخلية كان يُشخَّص كعطل تأخير، وميزات الوقت في بيانات الـ Replay كانت من ساعة الجهاز لا ساعة القياس.
7. كل إعادة تشغيل لخدمة التدريب كانت تدرّب وترقّي نموذجاً جديداً.
8. نسبة الشذوذ في الواجهة كانت تظهر 100%، والخريطة كانت تعرض مواقع وترددات ثابتة غير حقيقية.
9. *(2026-12-22)* كان `/api/models/history` يعرض `aliases: []` للـ champion بسبب سلوك `search_model_versions()` في MLflow 2.19 — أُصلح بقراءة `get_registered_model().aliases` في `fastapi_app/model_loader.py`.
