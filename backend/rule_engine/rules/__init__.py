"""
Domain-specific rule definitions for the Rule Engine.

- criminal_rules: Rules for Penal Code (BLHS) queries
- civil_rules: Rules for Civil Code (BLDS) queries
"""

from .criminal_rules import get_criminal_rules
from .civil_rules import get_civil_rules

__all__ = ["get_criminal_rules", "get_civil_rules"]
