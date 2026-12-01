"""
Civil Code (BLDS) Rules

Cypher-based rules for handling queries related to the Vietnamese Civil Code.
These rules leverage the existing graph schema with entities like:
- CivilSubject, CivilRelation, CivilRight, CivilObligation
- LegalTransaction, TransactionCondition, InvalidityGround
- Property, Damage, Liability, ExemptionGround
- Article (legal articles)
"""

import re
import logging
from typing import List, Dict, Any, Optional, Callable, Match

logger = logging.getLogger("RuleEngine.CivilRules")


def get_civil_rules() -> List[Dict[str, Any]]:
    """
    Returns a list of rule definitions for Civil Code queries.
    
    Each rule is a dictionary with:
    - name: Unique identifier for the rule
    - domain: "CIVIL"
    - description: Human-readable description
    - patterns: List of regex patterns to match
    - cypher_template: Cypher query with $parameters
    - extract_params: Function to extract parameters from matched query
    - priority: Higher priority rules are tried first (default: 10)
    """
    
    rules = [
        # ============================================================
        # Rule 1: Contract/Transaction Validity Conditions
        # Handles: "Điều kiện hiệu lực hợp đồng", "Hợp đồng có hiệu lực khi nào"
        # ============================================================
        {
            "name": "civil_contract_validity",
            "domain": "CIVIL",
            "description": "Tra cứu điều kiện có hiệu lực của giao dịch dân sự/hợp đồng",
            "patterns": [
                r"(điều\s*kiện|khi\s*nào).*(hiệu\s*lực|có\s*giá\s*trị).*(hợp\s*đồng|giao\s*dịch)",
                r"(hợp\s*đồng|giao\s*dịch).*(có\s*hiệu\s*lực|hợp\s*lệ|hợp\s*pháp)\s*(khi|nếu|với)",
                r"(hợp\s*đồng|giao\s*dịch)\s*(dân\s*sự)?\s*(cần|phải)\s*(có|đáp\s*ứng)",
            ],
            "cypher_template": """
                MATCH (condition:TransactionCondition)
                OPTIONAL MATCH (tx:LegalTransaction)-[:REQUIRES_CONDITION]->(condition)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(condition)
                RETURN DISTINCT
                    condition.name AS condition_name,
                    condition.id AS condition_id,
                    collect(DISTINCT tx.name) AS applicable_transactions,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 20,
        },
        
        # ============================================================
        # Rule 2: Transaction Invalidity Grounds
        # Handles: "Hợp đồng vô hiệu khi nào", "Giao dịch bị vô hiệu"
        # ============================================================
        {
            "name": "civil_invalidity_grounds",
            "domain": "CIVIL",
            "description": "Tra cứu căn cứ làm giao dịch dân sự vô hiệu",
            "patterns": [
                r"(vô\s*hiệu|không\s*có\s*hiệu\s*lực|bị\s*hủy).*(hợp\s*đồng|giao\s*dịch)",
                r"(hợp\s*đồng|giao\s*dịch).*(vô\s*hiệu|không\s*có\s*giá\s*trị)",
                r"khi\s*nào\s*(hợp\s*đồng|giao\s*dịch)\s*(bị\s*vô\s*hiệu|không\s*có\s*hiệu\s*lực)",
                r"(trường\s*hợp|căn\s*cứ).*(vô\s*hiệu)",
            ],
            "cypher_template": """
                MATCH (ground:InvalidityGround)
                OPTIONAL MATCH (tx:LegalTransaction)-[:INVALIDATED_BY]->(ground)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(ground)
                RETURN DISTINCT
                    ground.name AS invalidity_ground,
                    ground.id AS ground_id,
                    collect(DISTINCT tx.name) AS affected_transactions,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 18,
        },
        
        # ============================================================
        # Rule 3: Civil Liability / Compensation
        # Handles: "Trách nhiệm bồi thường", "Bồi thường thiệt hại"
        # ============================================================
        {
            "name": "civil_liability_compensation",
            "domain": "CIVIL",
            "description": "Tra cứu trách nhiệm bồi thường thiệt hại trong dân sự",
            "patterns": [
                r"(bồi\s*thường|trách\s*nhiệm\s*dân\s*sự|thiệt\s*hại)",
                r"(phải\s*bồi\s*thường|đền\s*bù)\s*(thiệt\s*hại|tổn\s*thất)",
                r"(ai\s*chịu|người\s*nào)\s*(trách\s*nhiệm|bồi\s*thường)",
                r"(mức|cách\s*tính)\s*(bồi\s*thường|thiệt\s*hại)",
            ],
            "cypher_template": """
                MATCH (liability:Liability)
                OPTIONAL MATCH (damage:Damage)-[:INCURS_LIABILITY]->(liability)
                OPTIONAL MATCH (liability)-[:EXEMPTED_BY]->(exemption:ExemptionGround)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(liability)
                RETURN DISTINCT
                    liability.name AS liability_type,
                    liability.id AS liability_id,
                    collect(DISTINCT damage.name) AS damage_types,
                    collect(DISTINCT exemption.name) AS exemption_grounds,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 18,
        },
        
        # ============================================================
        # Rule 4: Property Rights
        # Handles: "Quyền sở hữu", "Tài sản", "Quyền tài sản"
        # ============================================================
        {
            "name": "civil_property_rights",
            "domain": "CIVIL",
            "description": "Tra cứu quyền sở hữu và các quyền liên quan đến tài sản",
            "patterns": [
                r"(quyền\s*sở\s*hữu|quyền\s*tài\s*sản)",
                r"(tài\s*sản).*(thuộc\s*về|của\s*ai|quyền)",
                r"(chiếm\s*hữu|sử\s*dụng|định\s*đoạt)\s*(tài\s*sản)?",
                r"(các\s*loại|phân\s*loại)\s*(tài\s*sản)",
            ],
            "cypher_template": """
                MATCH (property:Property)
                OPTIONAL MATCH (relation:CivilRelation)-[:INVOLVES_PROPERTY]->(property)
                OPTIONAL MATCH (right:CivilRight)-[:INVOLVES_PROPERTY]->(property)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(property)
                RETURN DISTINCT
                    property.name AS property_type,
                    property.id AS property_id,
                    collect(DISTINCT relation.name) AS related_relations,
                    collect(DISTINCT right.name) AS related_rights,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 15,
        },
        
        # ============================================================
        # Rule 5: Inheritance / Succession
        # Handles: "Thừa kế", "Di chúc", "Di sản"
        # ============================================================
        {
            "name": "civil_inheritance",
            "domain": "CIVIL",
            "description": "Tra cứu quy định về thừa kế",
            "patterns": [
                r"(thừa\s*kế|di\s*chúc|di\s*sản|người\s*thừa\s*kế)",
                r"(chia\s*thừa\s*kế|phân\s*chia\s*di\s*sản)",
                r"(hàng\s*thừa\s*kế|thứ\s*tự\s*thừa\s*kế)",
                r"(ai\s*được|quyền)\s*(thừa\s*kế|hưởng\s*di\s*sản)",
            ],
            "cypher_template": """
                MATCH (n)
                WHERE toLower(n.name) CONTAINS 'thừa kế' 
                   OR toLower(n.name) CONTAINS 'di chúc'
                   OR toLower(n.name) CONTAINS 'di sản'
                   OR toLower(n.id) CONTAINS 'inherit'
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(n)
                RETURN DISTINCT
                    labels(n)[0] AS entity_type,
                    n.name AS entity_name,
                    n.id AS entity_id,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 15,
        },
        
        # ============================================================
        # Rule 6: Specific Contract Types
        # Handles: "Hợp đồng mua bán", "Hợp đồng thuê", "Hợp đồng vay"
        # ============================================================
        {
            "name": "civil_contract_types",
            "domain": "CIVIL",
            "description": "Tra cứu các loại hợp đồng cụ thể",
            "patterns": [
                r"(hợp\s*đồng)\s+(mua\s*bán|thuê|vay|tặng\s*cho|ủy\s*quyền|dịch\s*vụ|lao\s*động)",
                r"(quy\s*định|điều\s*kiện).*(hợp\s*đồng)\s+(mua\s*bán|thuê|vay)",
            ],
            "cypher_template": """
                MATCH (tx:LegalTransaction)
                WHERE toLower(tx.name) CONTAINS toLower($contract_type)
                   OR toLower(tx.id) CONTAINS toLower($contract_type)
                OPTIONAL MATCH (tx)-[:REQUIRES_CONDITION]->(condition:TransactionCondition)
                OPTIONAL MATCH (tx)-[:CONFERS_RIGHT]->(right:CivilRight)
                OPTIONAL MATCH (tx)-[:IMPOSES_OBLIGATION]->(obligation:CivilObligation)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(tx)
                RETURN DISTINCT
                    tx.name AS transaction_name,
                    tx.id AS transaction_id,
                    collect(DISTINCT condition.name) AS conditions,
                    collect(DISTINCT right.name) AS rights,
                    collect(DISTINCT obligation.name) AS obligations,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 5
            """,
            "extract_params": _extract_contract_type,
            "priority": 15,
        },
        
        # ============================================================
        # Rule 7: Civil Obligations
        # Handles: "Nghĩa vụ dân sự", "Nghĩa vụ trả tiền", "Thực hiện nghĩa vụ"
        # ============================================================
        {
            "name": "civil_obligations",
            "domain": "CIVIL",
            "description": "Tra cứu nghĩa vụ dân sự",
            "patterns": [
                r"(nghĩa\s*vụ)\s*(dân\s*sự|trả\s*tiền|giao\s*tài\s*sản|thực\s*hiện)?",
                r"(thực\s*hiện|vi\s*phạm|chấm\s*dứt)\s*(nghĩa\s*vụ)",
                r"(bên\s*có\s*nghĩa\s*vụ|người\s*có\s*nghĩa\s*vụ)",
            ],
            "cypher_template": """
                MATCH (obligation:CivilObligation)
                OPTIONAL MATCH (relation:CivilRelation)-[:IMPOSES_OBLIGATION]->(obligation)
                OPTIONAL MATCH (obligation)-[:INCURS_LIABILITY]->(liability:Liability)
                OPTIONAL MATCH (obligation)-[:LIMITED_BY_TIME]->(timeLimit:TimeLimit)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(obligation)
                RETURN DISTINCT
                    obligation.name AS obligation_name,
                    obligation.id AS obligation_id,
                    collect(DISTINCT relation.name) AS source_relations,
                    collect(DISTINCT liability.name) AS potential_liabilities,
                    collect(DISTINCT timeLimit.name) AS time_limits,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 12,
        },
        
        # ============================================================
        # Rule 8: Civil Rights
        # Handles: "Quyền dân sự", "Quyền yêu cầu", "Bảo vệ quyền"
        # ============================================================
        {
            "name": "civil_rights",
            "domain": "CIVIL",
            "description": "Tra cứu quyền dân sự",
            "patterns": [
                r"(quyền\s*dân\s*sự|quyền\s*yêu\s*cầu|quyền\s*đòi)",
                r"(bảo\s*vệ|thực\s*hiện|hạn\s*chế)\s*(quyền)",
                r"(các\s*quyền|quyền\s*của)\s*(cá\s*nhân|pháp\s*nhân)",
            ],
            "cypher_template": """
                MATCH (right:CivilRight)
                OPTIONAL MATCH (relation:CivilRelation)-[:CONFERS_RIGHT]->(right)
                OPTIONAL MATCH (right)-[:LIMITED_BY_TIME]->(timeLimit:TimeLimit)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(right)
                RETURN DISTINCT
                    right.name AS right_name,
                    right.id AS right_id,
                    collect(DISTINCT relation.name) AS source_relations,
                    collect(DISTINCT timeLimit.name) AS time_limits,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 12,
        },
        
        # ============================================================
        # Rule 9: Exemption from Civil Liability
        # Handles: "Miễn trách nhiệm dân sự", "Bất khả kháng"
        # ============================================================
        {
            "name": "civil_exemption",
            "domain": "CIVIL",
            "description": "Tra cứu căn cứ miễn trách nhiệm dân sự",
            "patterns": [
                r"(miễn|giảm).*(trách\s*nhiệm\s*dân\s*sự|bồi\s*thường)",
                r"(bất\s*khả\s*kháng|sự\s*kiện\s*bất\s*ngờ|lỗi\s*của\s*bên)",
                r"(không\s*phải|được\s*miễn)\s*(bồi\s*thường|trách\s*nhiệm)",
            ],
            "cypher_template": """
                MATCH (exemption:ExemptionGround)
                OPTIONAL MATCH (liability:Liability)-[:EXEMPTED_BY]->(exemption)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(exemption)
                RETURN DISTINCT
                    exemption.name AS exemption_ground,
                    exemption.id AS exemption_id,
                    collect(DISTINCT liability.name) AS applicable_liabilities,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 12,
        },
        
        # ============================================================
        # Rule 10: Time Limits / Statute of Limitations
        # Handles: "Thời hiệu khởi kiện", "Thời hạn", "Hết thời hiệu"
        # ============================================================
        {
            "name": "civil_time_limits",
            "domain": "CIVIL",
            "description": "Tra cứu thời hạn, thời hiệu trong dân sự",
            "patterns": [
                r"(thời\s*hiệu|thời\s*hạn)\s*(khởi\s*kiện|yêu\s*cầu|thực\s*hiện)?",
                r"(hết\s*thời\s*hiệu|quá\s*hạn|hết\s*hạn)",
                r"(bao\s*lâu|mấy\s*năm)\s*(được|để)\s*(khởi\s*kiện|yêu\s*cầu)",
            ],
            "cypher_template": """
                MATCH (timeLimit:TimeLimit)
                OPTIONAL MATCH (right:CivilRight)-[:LIMITED_BY_TIME]->(timeLimit)
                OPTIONAL MATCH (obligation:CivilObligation)-[:LIMITED_BY_TIME]->(timeLimit)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(timeLimit)
                RETURN DISTINCT
                    timeLimit.name AS time_limit_name,
                    timeLimit.id AS time_limit_id,
                    collect(DISTINCT right.name) AS affected_rights,
                    collect(DISTINCT obligation.name) AS affected_obligations,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            "extract_params": lambda q, m: {},
            "priority": 10,
        },
    ]
    
    logger.info(f"Loaded {len(rules)} civil rules")
    return rules


def _extract_contract_type(query: str, match: Match) -> Dict[str, str]:
    """
    Extract the contract type from a matched query.
    """
    groups = match.groups()
    contract_type = ""
    
    # Common contract types to look for
    contract_types = [
        "mua bán", "thuê", "vay", "tặng cho", "ủy quyền", 
        "dịch vụ", "lao động", "hợp tác", "góp vốn"
    ]
    
    # Try to find contract type in groups
    for group in groups:
        if group:
            group_lower = group.lower().strip()
            for ct in contract_types:
                if ct in group_lower:
                    contract_type = ct
                    break
        if contract_type:
            break
    
    # Fallback: search in full query
    if not contract_type:
        query_lower = query.lower()
        for ct in contract_types:
            if ct in query_lower:
                contract_type = ct
                break
    
    logger.debug(f"Extracted contract type: '{contract_type}' from query: '{query[:50]}...'")
    return {"contract_type": contract_type if contract_type else "hợp đồng"}
