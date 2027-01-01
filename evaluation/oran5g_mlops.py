"""CLI wrapper for 5G O-RAN Flow IDS MLOps lifecycle (gate, promote, status, rollback)."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))

from services.oran5g_mlops_service import (  # noqa: E402
    MODEL_NAME_5G,
    list_mlflow_status,
    register_and_promote,
    rollback_to_version,
)


def main():
    p = argparse.ArgumentParser(description="5G O-RAN Flow IDS MLOps lifecycle tool")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("promote", help="Register oran5g_model bundle in MLflow & run Champion/Challenger gate")
    sp.add_argument("--tracking-uri", default=None)
    sp.add_argument("--model-dir", default=str(ROOT / "oran5g_candidate"), help="candidate bundle")
    sp.add_argument("--serve-dir", default=str(ROOT / "fastapi_app" / "oran5g_model"), help="replaced only if the gate approves")
    sp.add_argument("--model-name", default=MODEL_NAME_5G)
    sp.add_argument("--min-delta", type=float, default=0.001)

    ss = sub.add_parser("status", help="Show registered versions & @champion")
    ss.add_argument("--tracking-uri", default=None)
    ss.add_argument("--model-name", default=MODEL_NAME_5G)

    sr = sub.add_parser("rollback", help="Rollback local bundle and @champion alias to a version")
    sr.add_argument("version")
    sr.add_argument("--tracking-uri", default=None)
    sr.add_argument("--model-dir", default=str(ROOT / "fastapi_app" / "oran5g_model"))
    sr.add_argument("--model-name", default=MODEL_NAME_5G)

    args = p.parse_args()
    if args.cmd == "promote":
        res = register_and_promote(Path(args.model_dir), args.tracking_uri, args.model_name, min_delta=args.min_delta,
                                   serve_dir=Path(args.serve_dir))
    elif args.cmd == "status":
        res = list_mlflow_status(args.tracking_uri, args.model_name)
    else:
        res = rollback_to_version(args.version, Path(args.model_dir), args.tracking_uri, args.model_name)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
