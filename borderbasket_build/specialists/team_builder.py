"""
BorderBasket Team Builder
=========================
Assembles MetaGPT teams with different role compositions for different phases.
Supports three team configurations:

1. BACKEND_TEAM — For microservice phases (Phases 1-9)
   TeamLeader + Architect + Engineer2 + SystemsArchitect + DataAnalyst

2. FRONTEND_TEAM — For the Next.js frontend phase (Phase 10)
   TeamLeader + InteractionEngineer + VisualSystemArchitect + Engineer2

3. FULL_TEAM — For comprehensive phases that need everything
   All 5 specialists + core MetaGPT roles

4. DESIGN_TEAM — For design system and copy generation
   TeamLeader + VisualSystemArchitect + ConversionCopyArchitect + FigmaPromptTranslator
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "MetaGPT"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from metagpt.roles import (
    Architect,
    DataAnalyst,
    Engineer2,
    ProductManager,
    TeamLeader,
)
from metagpt.team import Team

from borderbasket_build.specialists.systems_architect import SystemsArchitect
from borderbasket_build.specialists.visual_system_architect import VisualSystemArchitect
from borderbasket_build.specialists.conversion_copy_architect import ConversionCopyArchitect
from borderbasket_build.specialists.interaction_engineer import InteractionEngineer
from borderbasket_build.specialists.figma_prompt_translator import FigmaPromptTranslator


def build_backend_team(context=None) -> Team:
    """Team optimized for backend microservice development."""
    team = Team(context=context) if context else Team()
    team.hire([
        TeamLeader(),
        SystemsArchitect(),       # Nova — technical blueprints
        Architect(),              # Bob — system design
        Engineer2(),              # Alex — implementation
        DataAnalyst(),            # David — data analysis
    ])
    return team


def build_frontend_team(context=None) -> Team:
    """Team optimized for frontend/UI development."""
    team = Team(context=context) if context else Team()
    team.hire([
        TeamLeader(),
        VisualSystemArchitect(),  # Luna — design system
        InteractionEngineer(),    # Kai — interaction logic
        Engineer2(),              # Alex — implementation
        DataAnalyst(),            # David — data analysis
    ])
    return team


def build_design_team(context=None) -> Team:
    """Team for design system, copy, and Figma prompt generation."""
    team = Team(context=context) if context else Team()
    team.hire([
        TeamLeader(),
        VisualSystemArchitect(),     # Luna — design system
        ConversionCopyArchitect(),   # Aria — website copy
        InteractionEngineer(),       # Kai — interaction specs
        FigmaPromptTranslator(),     # Sage — Figma prompts
    ])
    return team


def build_full_team(context=None) -> Team:
    """Complete team with all specialists for comprehensive phases."""
    team = Team(context=context) if context else Team()
    team.hire([
        TeamLeader(),
        ProductManager(),            # Alice — PRDs
        SystemsArchitect(),          # Nova — technical blueprints
        Architect(),                 # Bob — system design
        VisualSystemArchitect(),     # Luna — design system
        ConversionCopyArchitect(),   # Aria — website copy
        InteractionEngineer(),       # Kai — interaction specs
        Engineer2(),                 # Alex — implementation
        FigmaPromptTranslator(),     # Sage — Figma prompts
        DataAnalyst(),               # David — data analysis
    ])
    return team


TEAM_BUILDERS = {
    "backend": build_backend_team,
    "frontend": build_frontend_team,
    "design": build_design_team,
    "full": build_full_team,
}

PHASE_TEAM_MAP = {
    1:  "backend",    # Shared Foundation
    2:  "backend",    # User Service
    3:  "backend",    # Trip Service
    4:  "backend",    # Request Service
    5:  "backend",    # Escrow Service
    6:  "backend",    # Handoff Service
    7:  "backend",    # Notification Service
    8:  "backend",    # Rating Service
    9:  "backend",    # API Gateway
    10: "frontend",   # Next.js Frontend
    11: "design",     # Design System + Copy + Figma (optional bonus phase)
}


def get_team_for_phase(phase_num: int, context=None) -> Team:
    """Get the appropriate team composition for a given phase number."""
    team_type = PHASE_TEAM_MAP.get(phase_num, "backend")
    builder = TEAM_BUILDERS[team_type]
    return builder(context)


def print_team_roster(team: Team):
    """Print the team roster with names and roles."""
    print("\n  Team Roster:")
    print("  " + "-" * 50)
    for role in team.env.roles.values():
        print(f"    {role.name:12s} | {role.profile}")
    print("  " + "-" * 50)
