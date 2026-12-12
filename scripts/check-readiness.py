"""Print VYOMA readiness. Usage: python scripts/check-readiness.py [--base URL]"""
import argparse
import json
import sys
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8000")
base = ap.parse_args().base.rstrip("/")
try:
    with urllib.request.urlopen(f"{base}/api/ready", timeout=5) as r:
        body = json.load(r)
except Exception as exc:
    sys.exit(f"Server unreachable at {base}: {exc}")
for name, c in body["components"].items():
    print(f"  {name:16} {c['status']}" + (f"  ({c['detail']})" if c.get("detail") else ""))
print("READY" if body["ready"] else "NOT READY")
sys.exit(0 if body["ready"] else 1)
