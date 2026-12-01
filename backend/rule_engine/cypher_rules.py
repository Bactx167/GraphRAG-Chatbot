"""
Cypher Rule Engine

Core rule engine that executes Cypher-based rules for deterministic query handling.
Supports both Criminal Code (BLHS) and Civil Code (BLDS) with extensible rule definitions.
"""

import re
import logging
from typing import List, Dict, Any, Optional, Callable, Match
from dataclasses import dataclass, field

from .rules.criminal_rules import get_criminal_rules
from .rules.civil_rules import get_civil_rules

logger = logging.getLogger("RuleEngine.CypherRules")


@dataclass
class CypherRule:
    """
    A rule that maps query patterns to Cypher queries.
    
    Attributes:
        name: Unique identifier for the rule
        domain: Legal domain ("CRIMINAL", "CIVIL", or "BOTH")
        description: Human-readable description in Vietnamese
        patterns: List of regex patterns to match against user queries
        cypher_template: Cypher query template with $parameter placeholders
        extract_params: Function to extract parameters from matched query
        priority: Higher priority rules are evaluated first (default: 10)
    """
    name: str
    domain: str
    description: str
    patterns: List[str]
    cypher_template: str
    extract_params: Callable[[str, Match], Dict[str, Any]]
    priority: int = 10
    
    # Compiled patterns (populated on first use)
    _compiled_patterns: List[re.Pattern] = field(default_factory=list, repr=False)
    
    def compile_patterns(self):
        """Compile regex patterns for efficient matching."""
        if not self._compiled_patterns:
            self._compiled_patterns = [
                re.compile(pattern, re.IGNORECASE | re.UNICODE)
                for pattern in self.patterns
            ]
    
    def match(self, query: str) -> Optional[Match]:
        """
        Try to match the query against this rule's patterns.
        
        Returns:
            The first Match object if any pattern matches, None otherwise
        """
        self.compile_patterns()
        for pattern in self._compiled_patterns:
            match = pattern.search(query)
            if match:
                return match
        return None


class RuleEngine:
    """
    Main rule engine that manages and executes Cypher-based rules.
    
    The engine:
    1. Loads rules for both Criminal and Civil codes
    2. Matches user queries against rule patterns
    3. Executes Cypher queries and formats results
    4. Falls back gracefully when no rules match
    """
    
    def __init__(self, graph):
        """
        Initialize the rule engine.
        
        Args:
            graph: Neo4jGraph instance for executing Cypher queries
        """
        self.graph = graph
        self.rules: List[CypherRule] = []
        self._load_rules()
        
    def _load_rules(self):
        """Load all rules from criminal and civil rule modules."""
        # Load criminal rules
        criminal_defs = get_criminal_rules()
        for rule_def in criminal_defs:
            self.rules.append(CypherRule(
                name=rule_def["name"],
                domain=rule_def["domain"],
                description=rule_def["description"],
                patterns=rule_def["patterns"],
                cypher_template=rule_def["cypher_template"],
                extract_params=rule_def["extract_params"],
                priority=rule_def.get("priority", 10)
            ))
        
        # Load civil rules
        civil_defs = get_civil_rules()
        for rule_def in civil_defs:
            self.rules.append(CypherRule(
                name=rule_def["name"],
                domain=rule_def["domain"],
                description=rule_def["description"],
                patterns=rule_def["patterns"],
                cypher_template=rule_def["cypher_template"],
                extract_params=rule_def["extract_params"],
                priority=rule_def.get("priority", 10)
            ))
        
        # Add cross-domain rules
        self._add_cross_domain_rules()
        
        # Sort by priority (highest first)
        self.rules.sort(key=lambda r: r.priority, reverse=True)
        
        logger.info(f"[RULE_ENGINE] Loaded {len(self.rules)} rules "
                   f"(Criminal: {len(criminal_defs)}, Civil: {len(civil_defs)}, Cross-domain: {len(self.rules) - len(criminal_defs) - len(civil_defs)})")
    
    def _add_cross_domain_rules(self):
        """Add rules that work across both legal domains."""
        
        # Article lookup rule (works for both BLHS and BLDS)
        self.rules.append(CypherRule(
            name="article_lookup",
            domain="BOTH",
            description="Tra cứu trực tiếp một điều luật cụ thể",
            patterns=[
                r"[Đđ]iều\s*(\d+)\s*(quy\s*định|nói|là)?",
                r"(nội\s*dung|quy\s*định).*(của)?\s*[Đđ]iều\s*(\d+)",
                r"(xem|tra|tìm)\s*[Đđ]iều\s*(\d+)",
            ],
            cypher_template="""
                MATCH (article:Article)
                WHERE article.name CONTAINS $article_num 
                   OR article.id CONTAINS $article_num
                   OR article.name =~ ('.*[Đđ]iều\\\\s*' + $article_num + '.*')
                OPTIONAL MATCH (article)-[r]->(related)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(article)
                RETURN DISTINCT
                    article.name AS article_name,
                    article.id AS article_id,
                    type(r) AS relationship_type,
                    labels(related)[0] AS related_type,
                    related.name AS related_entity,
                    collect(DISTINCT chunk.text)[0..3] AS content
                LIMIT 20
            """,
            extract_params=self._extract_article_number,
            priority=25  # High priority for direct lookups
        ))
        
        # General entity search (fallback for both domains)
        self.rules.append(CypherRule(
            name="entity_search",
            domain="BOTH",
            description="Tìm kiếm thực thể pháp lý theo tên",
            patterns=[
                r"(thế\s*nào\s*là|định\s*nghĩa|khái\s*niệm)\s+(.+?)\s*[?？]?$",
                r"(.+?)\s*(là\s*gì|được\s*hiểu\s*như\s*thế\s*nào)",
            ],
            cypher_template="""
                MATCH (n)
                WHERE toLower(n.name) CONTAINS toLower($keyword)
                   OR toLower(n.id) CONTAINS toLower($keyword)
                OPTIONAL MATCH (n)-[r]->(related)
                OPTIONAL MATCH (chunk:ArticleChunk)-[:MENTIONS]->(n)
                RETURN DISTINCT
                    labels(n)[0] AS entity_type,
                    n.name AS entity_name,
                    n.id AS entity_id,
                    type(r) AS relationship_type,
                    related.name AS related_entity,
                    collect(DISTINCT chunk.text)[0..2] AS legal_text
                LIMIT 10
            """,
            extract_params=self._extract_keyword,
            priority=5  # Low priority - use as fallback
        ))
    
    @staticmethod
    def _extract_article_number(query: str, match: Match) -> Dict[str, str]:
        """Extract article number from query."""
        # Try to find the article number from match groups
        for group in match.groups():
            if group and group.isdigit():
                return {"article_num": group}
        
        # Fallback: search for any number after "Điều"
        num_match = re.search(r"[Đđ]iều\s*(\d+)", query)
        if num_match:
            return {"article_num": num_match.group(1)}
        
        return {"article_num": ""}
    
    @staticmethod
    def _extract_keyword(query: str, match: Match) -> Dict[str, str]:
        """Extract keyword from query for entity search."""
        groups = match.groups()
        keyword = ""
        
        for group in groups:
            if group and len(group.strip()) > 2:
                keyword = group.strip()
                # Clean common question patterns
                keyword = re.sub(r"(là\s*gì|thế\s*nào|như\s*thế\s*nào)\s*[?？]*$", "", keyword, flags=re.IGNORECASE)
                keyword = keyword.strip()
                if keyword:
                    break
        
        return {"keyword": keyword}
    
    def execute(self, query: str, domain: str) -> Optional[Dict[str, Any]]:
        """
        Try to match query against rules and execute if matched.
        
        Args:
            query: The user's query string
            domain: The classified domain ("CRIMINAL", "CIVIL", "BOTH", or "UNKNOWN")
            
        Returns:
            Dictionary with rule results if matched, None otherwise (fallback to vector search)
        """
        logger.info(f"[RULE_ENGINE] Attempting rule match for domain: {domain}")
        
        for rule in self.rules:
            # Check domain compatibility
            if rule.domain != "BOTH" and rule.domain != domain and domain != "BOTH":
                continue
            
            # Try to match the query
            match = rule.match(query)
            if match:
                logger.info(f"[RULE_ENGINE] Pattern matched: {rule.name} (priority: {rule.priority})")
                
                try:
                    # Extract parameters
                    params = rule.extract_params(query, match)
                    logger.debug(f"[RULE_ENGINE] Extracted params: {params}")
                    
                    # Execute Cypher query
                    results = self.graph.query(rule.cypher_template, params=params)
                    
                    if results and len(results) > 0:
                        # Format the results
                        formatted = self._format_results(rule, results)
                        citations = self._extract_citations(results)
                        
                        logger.info(f"[RULE_ENGINE] Rule executed successfully: {rule.name}, "
                                   f"returned {len(results)} results")
                        
                        return {
                            "rule_name": rule.name,
                            "rule_description": rule.description,
                            "domain": rule.domain,
                            "results": results,
                            "formatted": formatted,
                            "citations": citations,
                            "source": f"RULE_ENGINE:{rule.name}"
                        }
                    else:
                        logger.debug(f"[RULE_ENGINE] Rule {rule.name} matched but returned no results")
                        
                except Exception as e:
                    logger.warning(f"[RULE_ENGINE] Rule {rule.name} execution failed: {e}")
                    continue
        
        logger.info(f"[RULE_ENGINE] No rule matched, falling back to vector search")
        return None
    
    def _format_results(self, rule: CypherRule, results: List[Dict]) -> str:
        """
        Format Cypher query results into readable text.
        
        Args:
            rule: The matched rule
            results: List of result dictionaries from Cypher query
            
        Returns:
            Formatted string representation of results
        """
        lines = []
        lines.append(f"**{rule.description}**\n")
        
        for i, result in enumerate(results, 1):
            item_lines = []
            
            # Format based on common result patterns
            for key, value in result.items():
                if value is None or value == [] or value == "":
                    continue
                
                # Format the key for display
                display_key = self._format_key(key)
                
                # Format the value
                if isinstance(value, list):
                    # Filter out None values and format list
                    filtered = [v for v in value if v is not None and v != ""]
                    if filtered:
                        if len(filtered) == 1:
                            item_lines.append(f"  - {display_key}: {filtered[0]}")
                        else:
                            item_lines.append(f"  - {display_key}:")
                            for v in filtered[:5]:  # Limit to 5 items
                                item_lines.append(f"    • {v}")
                else:
                    item_lines.append(f"  - {display_key}: {value}")
            
            if item_lines:
                lines.append(f"\n**Kết quả {i}:**")
                lines.extend(item_lines)
        
        return "\n".join(lines)
    
    def _format_key(self, key: str) -> str:
        """Convert snake_case key to Vietnamese display name."""
        key_mapping = {
            # Criminal
            "crime_name": "Tội danh",
            "crime_id": "Mã tội",
            "penalties": "Hình phạt",
            "articles": "Điều luật",
            "aggravating_factors": "Tình tiết tăng nặng",
            "mitigating_factors": "Tình tiết giảm nhẹ",
            "mental_elements": "Yếu tố lỗi",
            "targets": "Đối tượng tác động",
            "thresholds": "Định lượng",
            "consequences": "Hậu quả",
            "exemption_ground": "Căn cứ miễn trừ",
            "applicable_crimes": "Tội phạm áp dụng",
            "circumstance_name": "Tình tiết",
            "stage_name": "Giai đoạn phạm tội",
            "role_name": "Vai trò đồng phạm",
            
            # Civil
            "condition_name": "Điều kiện",
            "applicable_transactions": "Giao dịch áp dụng",
            "invalidity_ground": "Căn cứ vô hiệu",
            "affected_transactions": "Giao dịch bị ảnh hưởng",
            "liability_type": "Loại trách nhiệm",
            "damage_types": "Loại thiệt hại",
            "exemption_grounds": "Căn cứ miễn trừ",
            "property_type": "Loại tài sản",
            "related_relations": "Quan hệ liên quan",
            "related_rights": "Quyền liên quan",
            "transaction_name": "Loại giao dịch",
            "conditions": "Điều kiện",
            "rights": "Quyền",
            "obligations": "Nghĩa vụ",
            "obligation_name": "Nghĩa vụ",
            "right_name": "Quyền",
            "time_limit_name": "Thời hạn/Thời hiệu",
            "affected_rights": "Quyền bị ảnh hưởng",
            "affected_obligations": "Nghĩa vụ bị ảnh hưởng",
            
            # Common
            "article_name": "Điều luật",
            "article_id": "Mã điều",
            "entity_type": "Loại thực thể",
            "entity_name": "Tên",
            "entity_id": "Mã",
            "relationship_type": "Quan hệ",
            "related_type": "Loại liên quan",
            "related_entity": "Thực thể liên quan",
            "legal_text": "Nội dung pháp lý",
            "sample_text": "Văn bản tham khảo",
            "content": "Nội dung",
        }
        return key_mapping.get(key, key.replace("_", " ").title())
    
    def _extract_citations(self, results: List[Dict]) -> List[Dict[str, str]]:
        """
        Extract citation information from results.
        
        Args:
            results: List of result dictionaries from Cypher query
            
        Returns:
            List of citation dictionaries with source, article, and snippet
        """
        citations = []
        seen = set()
        
        for result in results:
            # Try to find article reference
            article = result.get("article_name") or result.get("articles") or ""
            if isinstance(article, list):
                article = ", ".join(filter(None, article[:3]))
            
            # Try to find legal text
            text = result.get("legal_text") or result.get("sample_text") or result.get("content") or ""
            if isinstance(text, list):
                text = " ".join(filter(None, text[:2]))
            
            # Create unique key
            key = f"{article}:{text[:100]}"
            if key not in seen and (article or text):
                seen.add(key)
                citations.append({
                    "source": "RULE_ENGINE",
                    "article": article if article else "N/A",
                    "snippet": text[:400] if text else "",
                    "logic": f"Rule-based lookup"
                })
        
        return citations[:10]  # Limit citations
    
    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about loaded rules."""
        criminal_count = sum(1 for r in self.rules if r.domain == "CRIMINAL")
        civil_count = sum(1 for r in self.rules if r.domain == "CIVIL")
        both_count = sum(1 for r in self.rules if r.domain == "BOTH")
        
        return {
            "total_rules": len(self.rules),
            "criminal_rules": criminal_count,
            "civil_rules": civil_count,
            "cross_domain_rules": both_count,
            "rule_names": [r.name for r in self.rules]
        }
