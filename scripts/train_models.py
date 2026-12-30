"""Train a new model version and add it to the register: python scripts/train_models.py --source nsrdb --model hybrid_xgboost [--activate]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import lab, zoo
from app.db import Job, Plant, session
from sqlalchemy import select


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", choices=["ground", "nasa", "nsrdb"], default="nsrdb")
    ap.add_argument("--model", choices=[m for m in zoo.NAMES if m != "physics"], default="hybrid_xgboost")
    ap.add_argument("--plant", type=int, help="plant number; default is the verified plant")
    ap.add_argument("--activate", action="store_true")
    a = ap.parse_args()
    with session() as s:
        pid = a.plant or s.scalar(select(Plant.id).order_by(Plant.id))
    if pid is None:
        print("The database is empty. Run scripts/prepare_offline_demo.py first.")
        return 1
    jid = lab.submit_training(pid, a.model, a.source, activate=a.activate, wait=True)
    with session() as s:
        j = s.get(Job, jid)
        print(j.status, j.error or "", *j.log, j.result or "", sep="\n")
        return 0 if j.status == "succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
