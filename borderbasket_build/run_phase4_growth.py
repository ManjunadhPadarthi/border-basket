"""
BorderBasket Phase 4 — Growth & Enterprise
============================================
Builds: Insurance Service, Traveler Loans, B2B Marketplace, AI Support,
        Analytics, Multi-Country Module, Admin Dashboard
Team:   ProductManager → Architect → ProjectManager → Engineer → QA
"""

import asyncio
from pathlib import Path

from metagpt.team import Team
from metagpt.roles import ProductManager, Architect, ProjectManager, Engineer
from metagpt.roles.qa_engineer import QaEngineer

REQUIREMENTS_FILE = Path(__file__).parent / "requirements" / "phase4_growth.md"


async def build_phase4():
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
    print("PHASE 4 — GROWTH BUILD COMPLETE")
    print("Output: ./workspace/")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(build_phase4())
