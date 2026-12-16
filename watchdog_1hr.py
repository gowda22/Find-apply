#!/usr/bin/env python3
"""Backward-compatible entry point for the portable health checker."""
from health_checker import run_health_check


if __name__ == '__main__':
    import json
    print(json.dumps(run_health_check(fix=True), indent=2, ensure_ascii=False))
