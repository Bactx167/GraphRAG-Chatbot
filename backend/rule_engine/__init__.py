"""
Rule Engine Module for GraphRAG Legal Chatbot

This module provides rule-based query handling for Vietnamese legal codes,
supporting both the Penal Code (BLHS) and Civil Code (BLDS).

Main components:
- DomainClassifier: Classifies queries into CRIMINAL, CIVIL, BOTH, or UNKNOWN
- RuleEngine: Executes Cypher-based rules for deterministic query handling
"""

from .domain_classifier import DomainClassifier, DomainType
from .cypher_rules import RuleEngine, CypherRule

__all__ = [
    "DomainClassifier",
    "DomainType", 
    "RuleEngine",
    "CypherRule"
]
