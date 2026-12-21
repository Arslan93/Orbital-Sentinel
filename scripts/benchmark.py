#!/usr/bin/env python3
"""Repeatable HTTP snapshot latency and object-count check."""
import argparse
import json
import statistics
import time
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8000")
parser.add_argument("--samples", type=int, default=30)
parser.add_argument("--objects", type=int, default=10)
args = parser.parse_args()
latencies = []
for _ in range(args.samples):
    start = time.perf_counter()
    with urllib.request.urlopen(f"{args.url}/api/scenario", timeout=10) as response:
        snapshot = json.load(response)
    latencies.append((time.perf_counter() - start) * 1000)
    assert len(snapshot["scenario"]["objects"]) == args.objects
ordered = sorted(latencies)
print(json.dumps({"objects": args.objects, "requests": len(ordered),
                  "mean_ms": round(statistics.mean(ordered), 2),
                  "p50_ms": round(statistics.median(ordered), 2),
                  "p95_ms": round(ordered[int(.95 * (len(ordered) - 1))], 2),
                  "max_ms": round(max(ordered), 2)}))
