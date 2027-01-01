#!/bin/bash

# 🚀 ORAN 5G Digital Twin - خيارات إضافية

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="$PROJECT_DIR/docker-compose.yaml"

# Secrets come from .env only — no literal fallbacks in this script.
if [ -f "$PROJECT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    . "$PROJECT_DIR/.env"
    set +a
fi

INFLUXDB_ORG="${INFLUXDB_ORG:-oran_lab}"
INFLUXDB_BUCKET="${INFLUXDB_BUCKET:-five_g_metrics}"
GRAFANA_URL="http://localhost:${GRAFANA_PORT:-3001}"
MLFLOW_URL="http://localhost/mlflow"
FASTAPI_URL="http://localhost:${FASTAPI_PORT:-8000}"
INFLUXDB_URL="http://localhost:8086"

echo "╔════════════════════════════════════════════════════════════════╗"
echo "║  O-RAN 5G Digital Twin MLOps - خيارات إضافية                  ║"
echo "╚════════════════════════════════════════════════════════════════╝"
echo ""

while true; do
    echo "اختر من الخيارات:"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    echo "📊 خيارات المراقبة:"
    echo "  1) فتح Grafana (لوحة البيانات)"
    echo "  2) فتح MLflow (تتبع النماذج)"
    echo "  3) فتح FastAPI Docs"
    echo ""
    echo "🔍 خيارات الفحص:"
    echo "  4) عرض حالة جميع الخدمات"
    echo "  5) عرض سجلات MLOps Pipeline"
    echo "  6) عرض سجلات Data Pipeline"
    echo "  7) عرض سجلات Digital Twin"
    echo ""
    echo "⚙️  خيارات التحكم:"
    echo "  8) إيقاف جميع الخدمات"
    echo "  9) تشغيل جميع الخدمات"
    echo " 10) إعادة تشغيل خدمة معينة"
    echo " 11) حذف جميع البيانات والبدء من الصفر"
    echo ""
    echo "📈 خيارات الإحصائيات:"
    echo " 12) عدد السجلات في InfluxDB"
    echo " 13) عدد نسخ النموذج في MLflow"
    echo " 14) الاستخدام الكامل للموارد (docker stats)"
    echo ""
    echo "  0) خروج"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    
    read -p "اختيارك: " choice
    
    case $choice in
        1)
            echo "🌐 فتح Grafana..."
            echo "الرابط: ${GRAFANA_URL}"
            echo "المستخدم: ${GRAFANA_ADMIN_USER:-admin} — كلمة المرور في .env"
            sleep 1
            ;;
        2)
            echo "📊 فتح MLflow..."
            echo "الرابط: ${MLFLOW_URL}"
            sleep 1
            ;;
        3)
            echo "🔌 فتح FastAPI Docs..."
            echo "الرابط: ${FASTAPI_URL}/docs"
            sleep 1
            ;;
        4)
            echo "📊 حالة جميع الخدمات:"
            docker ps -a --filter "label=com.docker.compose.project=oran-5g-digitaltwin-mlops" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
            echo ""
            ;;
        5)
            echo "📝 آخر 50 سطر من سجلات MLOps Pipeline:"
            docker logs oran-mlops-pipeline --tail 50
            echo ""
            ;;
        6)
            echo "📝 آخر 50 سطر من سجلات Data Pipeline:"
            docker logs oran-data-pipeline --tail 50
            echo ""
            ;;
        7)
            echo "📝 آخر 50 سطر من سجلات Digital Twin:"
            docker logs oran-digital-twin --tail 50
            echo ""
            ;;
        8)
            echo "⏹️  إيقاف جميع الخدمات..."
            docker compose -f "$COMPOSE_FILE" down
            echo "تم إيقاف جميع الخدمات!"
            echo ""
            ;;
        9)
            echo "🚀 تشغيل جميع الخدمات..."
            docker compose -f "$COMPOSE_FILE" up -d
            sleep 5
            echo "تم تشغيل جميع الخدمات!"
            echo ""
            ;;
        10)
            echo "إعادة تشغيل خدمة معينة..."
            read -p "أدخل اسم الخدمة (mlflow/grafana/influxdb/kafka/mlops-pipeline/data-pipeline/digital-twin/fastapi-app/zookeeper): " service
            docker compose -f "$COMPOSE_FILE" restart "$service"
            echo "تم إعادة تشغيل $service"
            echo ""
            ;;
        11)
            echo "⚠️  تحذير: هذا سيحذف جميع البيانات!"
            read -p "هل أنت متأكد؟ (y/n): " confirm
            if [ "$confirm" = "y" ]; then
                docker compose -f "$COMPOSE_FILE" down -v
                echo "تم حذف جميع البيانات والـ volumes"
                sleep 2
                docker compose -f "$COMPOSE_FILE" up -d
                echo "تم البدء من جديد!"
            fi
            echo ""
            ;;
        12)
            echo "📊 عدد السجلات في InfluxDB:"
            if [ -z "$INFLUXDB_TOKEN" ]; then
                echo "❌ INFLUXDB_TOKEN غير موجود — أضفه إلى .env"
            else
                curl -s -H "Authorization: Token ${INFLUXDB_TOKEN}" "${INFLUXDB_URL}/api/v2/query?org=${INFLUXDB_ORG}" -X POST -H "Content-Type: application/vnd.flux" --data "from(bucket: \"${INFLUXDB_BUCKET}\") |> range(start: -30d) |> count() |> yield()" 2>&1 | grep "_value" | head -1
            fi
            echo ""
            ;;
        13)
            echo "📦 عدد نسخ النموذج في MLflow:"
            docker exec -e M="${MODEL_NAME:-oran_5g_anomaly_detector}" oran-mlflow python -c "import os; from mlflow import MlflowClient; print(len(MlflowClient('http://localhost:5000').search_model_versions('name=\'' + os.environ['M'] + '\'')))"
            echo ""
            ;;
        14)
            echo "💾 استخدام الموارد (docker stats):"
            docker stats --no-stream --filter "label=com.docker.compose.project=oran-5g-digitaltwin-mlops"
            echo ""
            ;;
        0)
            echo "وداعاً! 👋"
            exit 0
            ;;
        *)
            echo "❌ اختيار غير صحيح. حاول مرة أخرى."
            echo ""
            ;;
    esac
    
    read -p "اضغط Enter للمتابعة..."
    clear
done
