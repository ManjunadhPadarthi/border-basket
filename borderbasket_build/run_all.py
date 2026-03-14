"""
BorderBasket — Full Build Orchestrator
=======================================
Runs all 4 phases sequentially. Each phase produces output in ./workspace/.

Usage:
    python run_all.py                  # Run all phases
    python run_all.py --phase 1        # Run only Phase 1 (MVP)
    python run_all.py --phase 2        # Run only Phase 2 (Trust)
    python run_all.py --phase 3        # Run only Phase 3 (Scale)
    python run_all.py --phase 4        # Run only Phase 4 (Growth)
    python run_all.py --phase 1 2      # Run Phase 1 and 2
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

from run_phase1_mvp import build_phase1
from run_phase2_trust import build_phase2
from run_phase3_scale import build_phase3
from run_phase4_growth import build_phase4

PHASES = {
    1: ("MVP — Core Platform", build_phase1),
    2: ("Trust & Verification Layer", build_phase2),
    3: ("Scale — Delivery Agent & Fraud Prevention", build_phase3),
    4: ("Growth & Enterprise", build_phase4),
}


async def run_phases(phase_numbers: list[int]):
    print("=" * 70)
    print("  BORDERBASKET — AI SOFTWARE COMPANY BUILD SYSTEM")
    print("  Powered by MetaGPT + Claude Opus 4.6")
    print("=" * 70)

    total_start = time.time()

    for num in phase_numbers:
        name, builder = PHASES[num]
        print(f"\n{'='*70}")
        print(f"  STARTING PHASE {num}: {name}")
        print(f"{'='*70}\n")

        phase_start = time.time()
        await builder()
        elapsed = time.time() - phase_start

        print(f"\n  Phase {num} completed in {elapsed/60:.1f} minutes")

    total_elapsed = time.time() - total_start
    print(f"\n{'='*70}")
    print(f"  ALL PHASES COMPLETE — Total time: {total_elapsed/60:.1f} minutes")
    print(f"  Output directory: ./workspace/")
    print(f"{'='*70}")


def main():
    parser = argparse.ArgumentParser(description="BorderBasket Build System")
    parser.add_argument(
        "--phase", nargs="+", type=int, choices=[1, 2, 3, 4],
        help="Which phase(s) to run. Omit to run all."
    )
    args = parser.parse_args()

    phases = args.phase if args.phase else [1, 2, 3, 4]
    asyncio.run(run_phases(phases))


if __name__ == "__main__":
    main()
