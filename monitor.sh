#!/bin/bash

# 🚀 ORAN 5G Digital Twin - أداة المراقبة الحية
# تتابع الأداء والبيانات والنموذج تلقائياً

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR" || exit 1

# Secrets come from .env only — no literal fallbacks in this script.
if [ -f "$PROJECT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    . "$PROJECT_DIR/.env"
    set +a
fi

if [ -z "${INFLUXDB_TOKEN:-}" ]; then
    echo "خطأ: INFLUXDB_TOKEN غير مضبوط. اضبطه في .env أو في البيئة." >&2
    echo "ERROR: INFLUXDB_TOKEN is not set. Define it in .env or the environment." >&2
    exit 1
fi

INFLUXDB_ORG="${INFLUXDB_ORG:-oran_lab}"
INFLUXDB_BUCKET="${INFLUXDB_BUCKET:-five_g_metrics}"

GRAFANA_URL="http://localhost:${GRAFANA_PORT:-3001}"
MLFLOW_URL="http://localhost/mlflow"
FASTAPI_URL="http://localhost:${FASTAPI_PORT:-8000}"
INFLUXDB_URL="http://localhost:8086"

# الألوان
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

clear

echo "╔════════════════════════════════════════════════════════════════════════════╗"
echo "║         🚀 ORAN 5G Digital Twin - أداة المراقبة الحية                    ║"
echo "╚════════════════════════════════════════════════════════════════════════════╝"
echo ""
echo "بدء المراقبة... اترك هذا يعمل لترى النتائج الحية"
echo ""

# متغيرات للتتبع
START_TIME=$(date +%s)
DATA_COUNT=0
LAST_METRICS=""
ERRORS_COUNT=0

while true; do
    clear
    
    CURRENT_TIME=$(date '+%Y-%m-%d %H:%M:%S')
    ELAPSED=$(($(date +%s) - START_TIME))
    MINUTES=$((ELAPSED / 60))
    SECONDS=$((ELAPSED % 60))
    
    echo "╔════════════════════════════════════════════════════════════════════════════╗"
    echo "║  📊 ORAN 5G Digital Twin - المراقبة الحية                               ║"
    echo "║  ⏱️  الوقت المنقضي: ${MINUTES}د ${SECONDS}ث                                         ║"
    echo "║  🕐 الساعة الحالية: $CURRENT_TIME                                   ║"
    echo "╚════════════════════════════════════════════════════════════════════════════╝"
    echo ""
    
    # 1️⃣ حالة الخدمات
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "🔍 حالة الخدمات (Services Status):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # عد الخدمات الفعالة
    RUNNING=$(docker compose -f docker-compose.yaml ps --status running -q 2>/dev/null | wc -l)
    TOTAL=11
    
    if [ "$RUNNING" -eq "$TOTAL" ]; then
        echo -e "${GREEN}✓${NC} جميع الخدمات تعمل ($RUNNING/$TOTAL)"
    else
        echo -e "${RED}✗${NC} بعض الخدمات لا تعمل ($RUNNING/$TOTAL)"
    fi
    
    docker compose -f docker-compose.yaml ps --format "table {{.Name}}\t{{.Status}}" 2>/dev/null | grep -E "digital-twin|data-pipeline|mlops-pipeline|grafana|mlflow|influxdb|fastapi|nginx|ui" || echo "  (غير متاح)"
    echo ""
    
    # 2️⃣ إحصائيات البيانات
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "📊 إحصائيات البيانات (Data Statistics):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # عدد السجلات
    RECORD_COUNT=$(curl -s -H "Authorization: Token ${INFLUXDB_TOKEN}" \
      "${INFLUXDB_URL}/api/v2/query?org=${INFLUXDB_ORG}" \
      -X POST \
      -H "Content-Type: application/vnd.flux" \
      --data "from(bucket: \"${INFLUXDB_BUCKET}\") |> range(start: -1h) |> count()" \
      2>&1 | grep "_value" | head -1 | grep -o '[0-9]*$' || echo "0")
    
    if [ -z "$RECORD_COUNT" ] || [ "$RECORD_COUNT" = "0" ]; then
        RECORD_COUNT=$(curl -s -H "Authorization: Token ${INFLUXDB_TOKEN}" \
          "${INFLUXDB_URL}/api/v2/query?org=${INFLUXDB_ORG}" \
          -X POST \
          -H "Content-Type: application/vnd.flux" \
          --data "from(bucket: \"${INFLUXDB_BUCKET}\") |> count()" \
          2>&1 | grep "_value" | head -1 | grep -o '[0-9]*$' || echo "0")
    fi
    
    echo -e "  📈 إجمالي السجلات: ${BLUE}$RECORD_COUNT${NC}"
    
    # معدل الرسائل
    CONSUMED=$(docker logs oran-data-pipeline 2>/dev/null | grep "Consumed" | tail -1 | grep -o 'Consumed [0-9]*' || echo "Consumed 0")
    echo -e "  🔄 رسائل Kafka: ${BLUE}$CONSUMED${NC}"
    echo ""
    
    # 3️⃣ معلومات التدريب
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "🤖 معلومات التدريب (Training Info):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # آخر metrics
    METRICS=$(docker logs oran-mlops-pipeline 2>/dev/null | grep "Metrics:" | tail -1)
    
    if [ -n "$METRICS" ]; then
        echo -e "  ${GREEN}✓${NC} آخر تدريب:"
        # استخراج القيم
        ACCURACY=$(echo "$METRICS" | grep -o "'accuracy': [0-9.]*" | grep -o '[0-9.]*$' || echo "N/A")
        PRECISION=$(echo "$METRICS" | grep -o "'precision': [0-9.]*" | grep -o '[0-9.]*$' || echo "N/A")
        RECALL=$(echo "$METRICS" | grep -o "'recall': [0-9.]*" | grep -o '[0-9.]*$' || echo "N/A")
        F1=$(echo "$METRICS" | grep -o "'f1_score': [0-9.]*" | grep -o '[0-9.]*$' || echo "N/A")
        
        echo "    • Accuracy:  $ACCURACY"
        echo "    • Precision: $PRECISION"
        echo "    • Recall:    $RECALL"
        echo "    • F1 Score:  $F1"
    else
        echo -e "  ${YELLOW}⏳${NC} في انتظار أول تدريب..."
    fi
    echo ""
    
    # 4️⃣ حالة النموذج
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "📦 حالة النموذج (Model Status):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # فحص FastAPI
    FASTAPI_HEALTH=$(curl -s "${FASTAPI_URL}/health" 2>/dev/null | grep -o '"status":"[^"]*"')
    
    if [ -n "$FASTAPI_HEALTH" ]; then
        if echo "$FASTAPI_HEALTH" | grep -q -E '"ok"|"healthy"'; then
            echo -e "  ${GREEN}✓${NC} FastAPI يعمل بسلاسة"
        else
            echo -e "  ${RED}✗${NC} FastAPI غير صحي"
        fi
    else
        echo -e "  ${YELLOW}⏳${NC} FastAPI قيد الانتظار..."
    fi
    echo ""
    
    # 5️⃣ استهلاك الموارد
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "💾 استهلاك الموارد (Resource Usage):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    docker stats --no-stream --filter "label=com.docker.compose.project=oran-5g-digitaltwin-mlops" 2>/dev/null | tail -5 | awk 'NR>1 {printf "  %-25s CPU: %-6s MEM: %-10s\n", $1, $3, $5}' || echo "  (في انتظار البيانات...)"
    echo ""
    
    # 6️⃣ معلومات مفيدة
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "🌐 الروابط المهمة (Important Links):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "  📈 Grafana:  ${GRAFANA_URL} (المستخدم: ${GRAFANA_ADMIN_USER:-admin} — كلمة المرور في .env)"
    echo "  🔍 MLflow:   ${MLFLOW_URL}"
    echo "  🔌 FastAPI:  ${FASTAPI_URL}/docs"
    echo "  📊 InfluxDB: ${INFLUXDB_URL}"
    echo ""
    
    # معايير الحكم
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "🎯 معايير الأداء (Performance Criteria):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # التحقق من معايير النجاح
    if [ "$RUNNING" -eq "$TOTAL" ]; then
        echo -e "  ${GREEN}✓${NC} جميع الخدمات تعمل"
    else
        echo -e "  ${RED}✗${NC} بعض الخدمات معطلة"
    fi
    
    if [ "$RECORD_COUNT" -gt 100 ]; then
        echo -e "  ${GREEN}✓${NC} البيانات تتدفق بسلاسة ($RECORD_COUNT سجل)"
    elif [ "$RECORD_COUNT" -gt 0 ]; then
        echo -e "  ${YELLOW}⏳${NC} البيانات تتدفق ببطء ($RECORD_COUNT سجل)"
    else
        echo -e "  ${RED}✗${NC} لا توجد بيانات بعد"
    fi
    
    if [ "$MINUTES" -ge 2 ] && [ "$RECORD_COUNT" -gt 50 ]; then
        echo -e "  ${GREEN}✓${NC} جاهز لرؤية البيانات الحية"
    fi
    
    if [ "$MINUTES" -ge 60 ]; then
        if echo "$METRICS" | grep -q "accuracy"; then
            echo -e "  ${GREEN}✓${NC} النموذج مُدرب وجاهز"
        fi
    fi
    
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "💡 نصيحة: اضغط Ctrl+C للخروج"
    echo "         التحديث التلقائي كل 5 ثوان..."
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    sleep 5
done
