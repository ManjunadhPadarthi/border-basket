"""
BorderBasket Phase 3 — Scale: Delivery Agent Layer & Fraud Prevention
=====================================================================
Builds: Delivery Agent Service (onboarding, OTP, quality inspection, 4 rejection options),
        Chargeback Prevention (6-layer system), Fraud Detection Service
Team:   ProductManager → Architect → ProjectManager → Engineer → QA
"""

import asyncio
from pathlib import Path

from metagpt.team import Team
from metagpt.roles import ProductManager, Architect, ProjectManager, Engineer
from metagpt.roles.qa_engineer import QaEngineer

REQUIREMENTS_FILE = Path(__file__).parent / "requirements" / "phase3_scale.md"


async def build_phase3():
    requirement = REQUIREMENTS_FILE.read_text()

    team = Team(use_mgx=False)
    team.hire([
        ProductManager(),
        Architect(),
        ProjectManager(),
        Engineer(),
        QaEngineer(),
    ])

    team.invest(investment=10.0)
    await team.run(n_round=10, idea=requirement)

    print("\n" + "=" * 60)
    print("PHASE 3 — SCALE BUILD COMPLETE")
    print("Output: ./workspace/")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(build_phase3())
