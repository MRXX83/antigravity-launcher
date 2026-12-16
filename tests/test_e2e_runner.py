#!/usr/bin/env python3
"""
Antigravity Launcher - Standalone E2E Test Suite Runner
Discovers and executes Tiers 1-4 opaque-box and contract test suites.

Usage:
    python tests/test_e2e_runner.py [--tier 1|2|3|4] [--all] [--verbose] [--failfast]
"""

import os
import sys
import time
import argparse
import unittest
from typing import List, Dict, Any

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


TIER_MODULE_MAP = {
    1: ("Tier 1: Feature Coverage", "tests.test_tier1_features"),
    2: ("Tier 2: Boundary & Corner Cases", "tests.test_tier2_boundaries"),
    3: ("Tier 3: Cross-Feature Combinations", "tests.test_tier3_combinations"),
    4: ("Tier 4: Real-World Scenarios", "tests.test_tier4_realworld"),
}


class ColoredText:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

    @classmethod
    def pass_badge(cls, text="PASS"):
        return f"{cls.GREEN}[{text}]{cls.RESET}"

    @classmethod
    def fail_badge(cls, text="FAIL"):
        return f"{cls.RED}[{text}]{cls.RESET}"

    @classmethod
    def err_badge(cls, text="ERROR"):
        return f"{cls.RED}[{text}]{cls.RESET}"

    @classmethod
    def header(cls, text):
        return f"{cls.BOLD}{cls.BLUE}=== {text} ==={cls.RESET}"


def build_suite(selected_tiers: List[int]) -> unittest.TestSuite:
    loader = unittest.defaultTestLoader
    master_suite = unittest.TestSuite()
    for tier in sorted(selected_tiers):
        if tier in TIER_MODULE_MAP:
            desc, mod_name = TIER_MODULE_MAP[tier]
            try:
                mod_suite = loader.loadTestsFromName(mod_name)
                master_suite.addTest(mod_suite)
            except Exception as e:
                print(f"{ColoredText.err_badge()} Failed to load {mod_name}: {e}")
    return master_suite


def run_e2e_tests(selected_tiers: List[int], verbosity: int = 2, failfast: bool = False) -> bool:
    print("\n" + "=" * 70)
    print(" ANTIGRAVITY LAUNCHER - E2E TEST SUITE RUNNER")
    print(f" Working Directory : {PROJECT_ROOT}")
    print(f" Target Tiers      : {', '.join(str(t) for t in sorted(selected_tiers))}")
    print("=" * 70 + "\n")

    suite = build_suite(selected_tiers)
    runner = unittest.TextTestRunner(verbosity=verbosity, failfast=failfast)

    t0 = time.time()
    result = runner.run(suite)
    duration = time.time() - t0

    print("\n" + "-" * 70)
    print(" EXECUTION SUMMARY")
    print("-" * 70)
    print(f" Tests Run   : {result.testsRun}")
    print(f" Passes      : {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f" Failures    : {len(result.failures)}")
    print(f" Errors      : {len(result.errors)}")
    print(f" Duration    : {duration:.2f} seconds")
    print("-" * 70)

    if result.wasSuccessful():
        print(f"\n{ColoredText.pass_badge('ALL PASSED')} All selected E2E tests succeeded!\n")
        return True
    else:
        print(f"\n{ColoredText.fail_badge('FAILURES DETECTED')} Some tests did not pass.\n")
        return False


def main():
    parser = argparse.ArgumentParser(description="Antigravity Launcher E2E Test Suite Runner")
    parser.add_argument("--tier", type=int, choices=[1, 2, 3, 4], help="Run a specific tier (1, 2, 3, or 4)")
    parser.add_argument("--all", action="store_true", default=False, help="Run all tiers (default if --tier not set)")
    parser.add_argument("-v", "--verbose", action="store_true", default=True, help="Verbose test reporting")
    parser.add_argument("-f", "--failfast", action="store_true", default=False, help="Stop on first failure")

    args = parser.parse_args()

    selected_tiers = [args.tier] if args.tier else [1, 2, 3, 4]
    verbosity = 2 if args.verbose else 1

    success = run_e2e_tests(selected_tiers, verbosity=verbosity, failfast=args.failfast)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
