"""
BorderBasket Specialist Roles
=============================
Five advanced MetaGPT-compatible specialist agents, each extending RoleZero
for full tool access, dynamic reasoning, and react-mode capabilities.

These roles augment the default MetaGPT team (TeamLeader, ProductManager,
Architect, Engineer2, DataAnalyst) with domain-specific expertise.
"""

from borderbasket_build.specialists.systems_architect import SystemsArchitect
from borderbasket_build.specialists.visual_system_architect import VisualSystemArchitect
from borderbasket_build.specialists.conversion_copy_architect import ConversionCopyArchitect
from borderbasket_build.specialists.interaction_engineer import InteractionEngineer
from borderbasket_build.specialists.figma_prompt_translator import FigmaPromptTranslator

__all__ = [
    "SystemsArchitect",
    "VisualSystemArchitect",
    "ConversionCopyArchitect",
    "InteractionEngineer",
    "FigmaPromptTranslator",
]
