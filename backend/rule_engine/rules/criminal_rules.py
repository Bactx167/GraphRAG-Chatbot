"""
Criminal Code (BLHS) Rules

Cypher-based rules for handling queries related to the Vietnamese Penal Code.
These rules leverage the existing graph schema with entities like:
- CriminalAct, CriminalSubject, MensRea, Consequence
- Penalty, Circumstance, ExemptionGround
- Article (legal articles)
"""

import re
import logging
from typing import List, Dict, Any, Optional, Callable, Match

logger = logging.getLogger("RuleEngine.CriminalRules")


def get_criminal_rules() -> List[Dict[str, Any]]:
    """
    Returns a list of rule definitions for Criminal Code queries.
    
    Each rule is a dictionary with:
    - name: Unique identifier for the rule
    - domain: "CRIMINAL"
    - description: Human-readable description
    - patterns: List of regex patterns to match
    - cypher_template: Cypher query with $parameters
    - extract_params: Function to extract parameters from matched query
    - priority: Higher priority rules are tried first (default: 10)
    """
    
    rules = [
        # ============================================================
        # Rule 1: Penalty/Punishment Lookup
        # Handles: "Mức phạt tội X là gì?", "Hình phạt cho tội X?"
        # ============================================================
        {
            "name": "criminal_penalty_lookup",
            "domain": "CRIMINAL",
            "description": "Tra cứu mức hình phạt cho tội phạm cụ thể",
            "patterns": [
                r"(mức\s*phạt|hình\s*phạt|bị\s*phạt|xử\s*phạt|phạt\s*bao\s*nhiêu).*(tội|hành\s*vi)\s*(.+)",
                r"(tội|hành\s*vi)\s+(.+?)\s*(bị\s*phạt|có\s*mức\s*phạt|phạt\s*thế\s*nào|xử\s*lý)",
                r"phạm\s*tội\s+(.+?)\s*(thì|sẽ|bị)\s*(phạt|xử)",
            ],
            "cypher_template": """
                MATCH (act:CriminalAct)
                WHERE toLower(act.name) CONTAINS toLower($crime_keyword)
                   OR toLower(act.id) CONTAINS toLower($crime_keyword)
                OPTIONAL MATCH (act)-[:INCURS_PENALTY]->(penalty:Penalty)
                OPTIONAL MATCH (act)<-[:DEFINES_CRIME]-(article:Article)
                OPTIONAL MATCH (act)-[:AGGRAVATED_BY]->(aggravating:Circumstance)
                OPTIONAL MATCH (act)-[:MITIGATED_BY]->(mitigating:Circumstance)
                OPTIONAL MATCH (act)-[:REQUIRES_THRESHOLD]->(threshold:QuantitativeCriteria)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(act)
                RETURN DISTINCT
                    act.name AS crime_name,
                    act.id AS crime_id,
                    collect(DISTINCT penalty.name) AS penalties,
                    collect(DISTINCT article.name) AS articles,
                    collect(DISTINCT aggravating.name) AS aggravating_factors,
                    collect(DISTINCT mitigating.name) AS mitigating_factors,
                    collect(DISTINCT threshold.name) AS thresholds,
                    collect(DISTINCT chunk.text)[0..2] AS sample_text
                LIMIT 5
            """,
            "extract_params": _extract_crime_keyword,
            "priority": 20,
        },
        
        # ============================================================
        # Rule 2: Crime Elements/Composition
        # Handles: "Cấu thành tội X", "Yếu tố tội X", "Dấu hiệu tội X"
        # ============================================================
        {
            "name": "criminal_elements",
            "domain": "CRIMINAL",
            "description": "Tra cứu các yếu tố cấu thành tội phạm",
            "patterns": [
                r"(cấu\s*thành|yếu\s*tố|dấu\s*hiệu|điều\s*kiện).*(tội|phạm\s*tội)\s+(.+)",
                r"(tội|hành\s*vi)\s+(.+?)\s*(gồm\s*những|có\s*những|cần\s*những)\s*(yếu\s*tố|dấu\s*hiệu)",
                r"thế\s*nào\s*(là|được\s*coi\s*là)\s*tội\s+(.+)",
            ],
            "cypher_template": """
                MATCH (act:CriminalAct)
                WHERE toLower(act.name) CONTAINS toLower($crime_keyword)
                   OR toLower(act.id) CONTAINS toLower($crime_keyword)
                OPTIONAL MATCH (act)-[:REQUIRES_MENS_REA]->(mens:MensRea)
                OPTIONAL MATCH (act)-[:TARGETS]->(target:AffectedObject)
                OPTIONAL MATCH (act)-[:REQUIRES_THRESHOLD]->(threshold:QuantitativeCriteria)
                OPTIONAL MATCH (act)-[:CAUSES_CONSEQUENCE]->(consequence:Consequence)
                OPTIONAL MATCH (act)<-[:DEFINES_CRIME]-(article:Article)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(act)
                RETURN DISTINCT
                    act.name AS crime_name,
                    act.id AS crime_id,
                    collect(DISTINCT mens.name) AS mental_elements,
                    collect(DISTINCT target.name) AS targets,
                    collect(DISTINCT threshold.name) AS thresholds,
                    collect(DISTINCT consequence.name) AS consequences,
                    collect(DISTINCT article.name) AS articles,
                    collect(DISTINCT chunk.text)[0..2] AS sample_text
                LIMIT 3
            """,
            "extract_params": _extract_crime_keyword,
            "priority": 18,
        },
        
        # ============================================================
        # Rule 3: Exemption/Exclusion Grounds
        # Handles: "Miễn trách nhiệm hình sự khi nào?", "Loại trừ TNHS"
        # ============================================================
        {
            "name": "criminal_exemption",
            "domain": "CRIMINAL",
            "description": "Tra cứu căn cứ miễn hoặc loại trừ trách nhiệm hình sự",
            "patterns": [
                r"(miễn|loại\s*trừ|không\s*chịu).*(trách\s*nhiệm\s*hình\s*sự|TNHS)",
                r"(phòng\s*vệ\s*chính\s*đáng|tình\s*thế\s*cấp\s*thiết|sự\s*kiện\s*bất\s*ngờ)",
                r"khi\s*nào\s*(không\s*phải|được\s*miễn).*(chịu|trách\s*nhiệm)",
            ],
            "cypher_template": """
                MATCH (exemption:ExemptionGround)
                OPTIONAL MATCH (act:CriminalAct)-[:EXCLUDED_BY]->(exemption)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(exemption)
                RETURN DISTINCT
                    exemption.name AS exemption_ground,
                    exemption.id AS exemption_id,
                    collect(DISTINCT act.name) AS applicable_crimes,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 15,
        },
        
        # ============================================================
        # Rule 4: Aggravating Circumstances
        # Handles: "Tình tiết tăng nặng", "Tăng nặng TNHS"
        # ============================================================
        {
            "name": "criminal_aggravating",
            "domain": "CRIMINAL",
            "description": "Tra cứu tình tiết tăng nặng trách nhiệm hình sự",
            "patterns": [
                r"(tình\s*tiết|yếu\s*tố)\s*(tăng\s*nặng)",
                r"tăng\s*nặng\s*(trách\s*nhiệm|hình\s*phạt|TNHS)",
                r"(định\s*khung|khung\s*hình\s*phạt)\s*(tăng|nặng)",
            ],
            "cypher_template": """
                MATCH (circumstance:Circumstance)
                WHERE toLower(circumstance.name) CONTAINS 'tăng' 
                   OR toLower(circumstance.id) CONTAINS 'aggravat'
                OPTIONAL MATCH (act:CriminalAct)-[:AGGRAVATED_BY]->(circumstance)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(circumstance)
                RETURN DISTINCT
                    circumstance.name AS circumstance_name,
                    collect(DISTINCT act.name) AS applicable_crimes,
                    collect(DISTINCT chunk.text)[0..1] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 12,
        },
        
        # ============================================================
        # Rule 5: Mitigating Circumstances
        # Handles: "Tình tiết giảm nhẹ", "Giảm nhẹ TNHS"
        # ============================================================
        {
            "name": "criminal_mitigating",
            "domain": "CRIMINAL",
            "description": "Tra cứu tình tiết giảm nhẹ trách nhiệm hình sự",
            "patterns": [
                r"(tình\s*tiết|yếu\s*tố)\s*(giảm\s*nhẹ)",
                r"giảm\s*nhẹ\s*(trách\s*nhiệm|hình\s*phạt|TNHS)",
                r"(được\s*giảm|xin\s*giảm)\s*(án|hình\s*phạt)",
            ],
            "cypher_template": """
                MATCH (circumstance:Circumstance)
                WHERE toLower(circumstance.name) CONTAINS 'giảm'
                   OR toLower(circumstance.id) CONTAINS 'mitigat'
                OPTIONAL MATCH (penalty:Penalty)-[:MITIGATED_BY]->(circumstance)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(circumstance)
                RETURN DISTINCT
                    circumstance.name AS circumstance_name,
                    collect(DISTINCT penalty.name) AS applicable_penalties,
                    collect(DISTINCT chunk.text)[0..1] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 12,
        },
        
        # ============================================================
        # Rule 6: Crime Stage Lookup
        # Handles: "Phạm tội chưa đạt", "Chuẩn bị phạm tội"
        # ============================================================
        {
            "name": "criminal_stages",
            "domain": "CRIMINAL",
            "description": "Tra cứu các giai đoạn thực hiện tội phạm",
            "patterns": [
                r"(phạm\s*tội\s*chưa\s*đạt|chuẩn\s*bị\s*phạm\s*tội|tội\s*phạm\s*hoàn\s*thành)",
                r"(giai\s*đoạn).*(phạm\s*tội|thực\s*hiện\s*tội)",
                r"(chưa\s*hoàn\s*thành|dừng\s*lại|tự\s*nguyện\s*không)",
            ],
            "cypher_template": """
                MATCH (stage:CrimeStage)
                OPTIONAL MATCH (act:CriminalAct)-[:COMMITTED_AT_STAGE]->(stage)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(stage)
                RETURN DISTINCT
                    stage.name AS stage_name,
                    stage.id AS stage_id,
                    collect(DISTINCT act.name)[0..5] AS example_crimes,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 5
            """,
            "extract_params": lambda q, m: {},
            "priority": 10,
        },
        
        # ============================================================
        # Rule 7: Accomplice Roles
        # Handles: "Đồng phạm", "Người xúi giục", "Người giúp sức"
        # ============================================================
        {
            "name": "criminal_accomplice",
            "domain": "CRIMINAL",
            "description": "Tra cứu vai trò trong đồng phạm",
            "patterns": [
                r"(đồng\s*phạm|người\s*xúi\s*giục|người\s*giúp\s*sức|người\s*tổ\s*chức|người\s*thực\s*hành)",
                r"(vai\s*trò).*(đồng\s*phạm|phạm\s*tội\s*có\s*tổ\s*chức)",
                r"(nhiều\s*người|nhóm)\s*(phạm\s*tội|thực\s*hiện\s*tội)",
            ],
            "cypher_template": """
                MATCH (role:AccompliceRole)
                OPTIONAL MATCH (subject:CriminalSubject)-[:HAS_ACCOMPLICE_ROLE]->(role)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(role)
                RETURN DISTINCT
                    role.name AS role_name,
                    role.id AS role_id,
                    collect(DISTINCT subject.name) AS subjects,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 5
            """,
            "extract_params": lambda q, m: {},
            "priority": 10,
        },
    ]
    
    logger.info(f"Loaded {len(rules)} criminal rules")
    return rules


def _extract_crime_keyword(query: str, match: Match) -> Dict[str, str]:
    """
    Extract the crime keyword from a matched query.
    
    Handles multiple pattern formats and cleans the extracted keyword.
    """
    groups = match.groups()
    keyword = ""
    
    # Try to find the most specific group (usually the last non-empty one)
    for group in reversed(groups):
        if group and len(group.strip()) > 2:
            keyword = group.strip()
            # Clean up common suffixes
            keyword = re.sub(r"\s*(là\s*gì|thế\s*nào|bao\s*nhiêu|như\s*thế\s*nào)\s*[?？]*$", "", keyword, flags=re.IGNORECASE)
            keyword = re.sub(r"^\s*(tội|hành\s*vi)\s*", "", keyword, flags=re.IGNORECASE)
            break
    
    # If still empty, try to extract from the full query
    if not keyword or len(keyword) < 2:
        # Look for "tội + noun" pattern
        crime_match = re.search(r"tội\s+([^\s?]+(?:\s+[^\s?]+)?)", query, re.IGNORECASE)
        if crime_match:
            keyword = crime_match.group(1).strip()
    
    logger.debug(f"Extracted crime keyword: '{keyword}' from query: '{query[:50]}...'")
    return {"crime_keyword": keyword}
