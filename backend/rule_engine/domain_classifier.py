"""
Domain Classifier for Vietnamese Legal Queries

Classifies user queries into legal domains (CRIMINAL, CIVIL, BOTH, or UNKNOWN)
based on keyword pattern matching. Uses indicators derived from the ENTITY_SCHEMA
definitions for both Penal Code (BLHS) and Civil Code (BLDS).
"""

import re
import logging
from typing import Literal, Tuple, Dict, List, Any

logger = logging.getLogger("RuleEngine.DomainClassifier")

# Type alias for domain classification
DomainType = Literal["CRIMINAL", "CIVIL", "BOTH", "UNKNOWN"]


class DomainClassifier:
    """
    Classifies user queries into legal domains based on keyword patterns.
    
    Supports:
    - CRIMINAL: Queries related to Penal Code (Bộ luật Hình sự - BLHS)
    - CIVIL: Queries related to Civil Code (Bộ luật Dân sự - BLDS)
    - BOTH: Queries that span both domains
    - UNKNOWN: Queries that cannot be classified
    """
    
    # Criminal Code (BLHS) indicators - from CriminalSubject, CriminalAct, Penalty, etc.
    CRIMINAL_INDICATORS = [
        # Core criminal terms
        r"tội\s*(phạm)?",           # crime
        r"hình\s*sự",               # criminal (law)
        r"phạt\s*tù",               # imprisonment
        r"tử\s*hình",               # death penalty
        r"chung\s*thân",            # life imprisonment
        r"án\s*tù",                 # prison sentence
        
        # Mental elements (MensRea)
        r"cố\s*ý",                  # intentional
        r"vô\s*ý",                  # negligent
        
        # Specific crimes
        r"giết\s*người",            # murder
        r"trộm\s*cắp",              # theft
        r"cướp\s*(tài\s*sản)?",     # robbery
        r"lừa\s*đảo",               # fraud
        r"tham\s*nhũng",            # corruption
        r"hối\s*lộ",                # bribery
        r"ma\s*túy",                # drugs
        r"hiếp\s*dâm",              # rape
        r"cưỡng\s*đoạt",            # extortion
        
        # Criminal procedure terms
        r"bị\s*cáo",                # defendant
        r"bị\s*can",                # accused
        r"khởi\s*tố",               # prosecution
        r"truy\s*tố",               # indictment
        r"kết\s*án",                # conviction
        
        # Accomplices and stages
        r"đồng\s*phạm",             # accomplice
        r"xúi\s*giục",              # incitement
        r"phạm\s*tội\s*chưa\s*đạt", # attempted crime
        
        # Direct code reference
        r"BLHS",                    # Penal Code abbreviation
        r"bộ\s*luật\s*hình\s*sự",   # Penal Code full name
        r"luật\s*hình\s*sự",        # criminal law
    ]
    
    # Civil Code (BLDS) indicators - from CivilSubject, CivilRelation, LegalTransaction, etc.
    CIVIL_INDICATORS = [
        # Core civil terms
        r"dân\s*sự",                # civil (law)
        r"hợp\s*đồng",              # contract
        r"giao\s*dịch",             # transaction
        
        # Civil relations
        r"thừa\s*kế",               # inheritance
        r"di\s*chúc",               # will/testament
        r"sở\s*hữu",                # ownership
        r"tài\s*sản",               # property (civil context)
        r"quyền\s*dân\s*sự",        # civil rights
        
        # Obligations and rights
        r"nghĩa\s*vụ",              # obligation
        r"bồi\s*thường",            # compensation
        r"thiệt\s*hại",             # damage (civil)
        
        # Transactions
        r"mua\s*bán",               # sale/purchase
        r"cho\s*thuê",              # lease/rental
        r"vay\s*(mượn)?",           # loan/borrow
        r"tặng\s*cho",              # gift/donation
        r"thế\s*chấp",              # mortgage
        r"cầm\s*cố",                # pledge
        
        # Contract validity
        r"vô\s*hiệu",               # void/invalid
        r"hiệu\s*lực",              # validity/effect
        r"hủy\s*(bỏ)?",             # cancel/annul
        
        # Family law (part of civil)
        r"li\s*hôn",                # divorce
        r"hôn\s*nhân",              # marriage
        r"nuôi\s*con",              # child custody
        
        # Subjects
        r"pháp\s*nhân",             # legal entity
        r"cá\s*nhân",               # individual (civil context)
        
        # Direct code reference
        r"BLDS",                    # Civil Code abbreviation
        r"bộ\s*luật\s*dân\s*sự",    # Civil Code full name
        r"luật\s*dân\s*sự",         # civil law
    ]
    
    def __init__(self):
        """Initialize the domain classifier with compiled regex patterns."""
        # Compile patterns for efficiency
        self._criminal_patterns = [
            re.compile(pattern, re.IGNORECASE | re.UNICODE) 
            for pattern in self.CRIMINAL_INDICATORS
        ]
        self._civil_patterns = [
            re.compile(pattern, re.IGNORECASE | re.UNICODE) 
            for pattern in self.CIVIL_INDICATORS
        ]
        logger.info(f"DomainClassifier initialized with {len(self._criminal_patterns)} criminal "
                   f"and {len(self._civil_patterns)} civil patterns")
    
    def classify(self, query: str) -> Tuple[DomainType, float]:
        """
        Classify a query into a legal domain.
        
        Args:
            query: The user's query string
            
        Returns:
            Tuple of (domain_type, confidence_score)
            - domain_type: CRIMINAL, CIVIL, BOTH, or UNKNOWN
            - confidence_score: 0.0 to 1.0 indicating classification certainty
        """
        if not query or not query.strip():
            logger.debug("Empty query, returning UNKNOWN")
            return ("UNKNOWN", 0.0)
        
        query_normalized = query.lower().strip()
        
        # Count matches for each domain
        criminal_matches = []
        civil_matches = []
        
        for i, pattern in enumerate(self._criminal_patterns):
            if pattern.search(query_normalized):
                criminal_matches.append(self.CRIMINAL_INDICATORS[i])
        
        for i, pattern in enumerate(self._civil_patterns):
            if pattern.search(query_normalized):
                civil_matches.append(self.CIVIL_INDICATORS[i])
        
        criminal_score = len(criminal_matches)
        civil_score = len(civil_matches)
        total_score = criminal_score + civil_score
        
        logger.debug(f"Query: '{query[:50]}...' | Criminal matches: {criminal_matches} | Civil matches: {civil_matches}")
        
        if total_score == 0:
            return ("UNKNOWN", 0.0)
        
        # Calculate domain and confidence
        if criminal_score > 0 and civil_score > 0:
            # Query spans both domains
            # Confidence is higher when scores are more balanced
            balance = min(criminal_score, civil_score) / max(criminal_score, civil_score)
            confidence = 0.5 + (balance * 0.3)  # 0.5 to 0.8 range
            domain = "BOTH"
        elif criminal_score > civil_score:
            # Primarily criminal
            confidence = min(0.95, criminal_score / (criminal_score + 2))  # Cap at 0.95
            domain = "CRIMINAL"
        elif civil_score > criminal_score:
            # Primarily civil
            confidence = min(0.95, civil_score / (civil_score + 2))  # Cap at 0.95
            domain = "CIVIL"
        else:
            domain = "UNKNOWN"
            confidence = 0.0
        
        logger.info(f"[CLASSIFY] Query: '{query[:60]}...' -> Domain: {domain}, Confidence: {confidence:.2f}")
        return (domain, confidence)
    
    def extract_entities(self, query: str) -> Dict[str, Any]:
        """
        Extract potential legal entities from the query for Cypher matching.
        
        Args:
            query: The user's query string
            
        Returns:
            Dictionary containing extracted entities:
            - articles: List of article numbers mentioned (e.g., "123", "456")
            - values: List of numeric values with units
            - keywords: Key legal terms found
        """
        entities: Dict[str, Any] = {
            "articles": [],
            "values": [],
            "keywords": []
        }
        
        # Extract article references (Điều 123, điều 456, etc.)
        article_pattern = r"[Đđ]iều\s*(\d+)"
        article_matches = re.findall(article_pattern, query)
        entities["articles"] = list(set(article_matches))  # Deduplicate
        
        # Extract numeric values with units
        value_pattern = r"(\d+(?:[.,]\d+)?)\s*(triệu|tỷ|nghìn|năm|tháng|ngày|%|phần\s*trăm)"
        value_matches = re.findall(value_pattern, query, re.IGNORECASE)
        entities["values"] = [{"amount": m[0], "unit": m[1]} for m in value_matches]
        
        # Extract penalty-related keywords
        penalty_pattern = r"(phạt\s*tiền|phạt\s*tù|tử\s*hình|chung\s*thân|cải\s*tạo)"
        penalty_matches = re.findall(penalty_pattern, query, re.IGNORECASE)
        entities["keywords"].extend(penalty_matches)
        
        # Extract crime type keywords
        crime_pattern = r"(tội\s+\w+(?:\s+\w+)?)"
        crime_matches = re.findall(crime_pattern, query, re.IGNORECASE)
        entities["keywords"].extend(crime_matches)
        
        logger.debug(f"Extracted entities: {entities}")
        return entities
    
    def get_domain_context(self, domain: DomainType) -> Dict[str, str]:
        """
        Get context information for a specific domain.
        
        Args:
            domain: The classified domain type
            
        Returns:
            Dictionary with domain-specific context for prompts
        """
        contexts = {
            "CRIMINAL": {
                "code_name": "Bộ luật Hình sự 2015 (sửa đổi 2017)",
                "code_abbrev": "BLHS",
                "focus": "tội phạm, hình phạt, trách nhiệm hình sự",
                "entity_types": "CriminalAct, Penalty, MensRea, Consequence"
            },
            "CIVIL": {
                "code_name": "Bộ luật Dân sự 2015",
                "code_abbrev": "BLDS", 
                "focus": "hợp đồng, giao dịch dân sự, quyền và nghĩa vụ",
                "entity_types": "LegalTransaction, CivilRight, CivilObligation"
            },
            "BOTH": {
                "code_name": "BLHS và BLDS",
                "code_abbrev": "BLHS/BLDS",
                "focus": "cả hình sự và dân sự",
                "entity_types": "Multiple domains"
            },
            "UNKNOWN": {
                "code_name": "Không xác định",
                "code_abbrev": "N/A",
                "focus": "chung",
                "entity_types": "General"
            }
        }
        return contexts.get(domain, contexts["UNKNOWN"])
