import os
from dotenv import load_dotenv

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://neo4j:7687")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j")

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
COHERE_API_KEY = os.getenv("COHERE_API_KEY")
EMBEDDING_MODEL = "models/DEk21_hcmute_embedding" # change to text-embedding-004 to use Google's. NOT RECOMMENDED.
QA_LLM_MODEL = "gemini-2.5-flash-lite" 

VECTOR_INDEX_NAME = os.getenv("VECTOR_INDEX_NAME", "vector_index")
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*")

''' ------------------- BO LUAT DAN SU (CIVIL CODE) -------------------
ENTITY_SCHEMA = {
    "CivilSubject": "Chủ thể quan hệ dân sự (Cá nhân, Pháp nhân; năng lực pháp luật, năng lực hành vi dân sự)",
    "CivilRelation": "Quan hệ pháp luật dân sự cụ thể (Quan hệ hợp đồng, Quan hệ bồi thường thiệt hại, Quan hệ thừa kế, Quan hệ sở hữu)",
    "CivilRight": "Quyền dân sự của chủ thể (Quyền sở hữu, Quyền yêu cầu thực hiện nghĩa vụ, Quyền đòi bồi thường)",
    "CivilObligation": "Nghĩa vụ dân sự của chủ thể (Nghĩa vụ trả tiền, Nghĩa vụ giao tài sản, Nghĩa vụ không thực hiện hành vi)",
    "LegalAct": "Hành vi pháp lý làm phát sinh, thay đổi hoặc chấm dứt quan hệ dân sự (Giao kết hợp đồng, Đơn phương chấm dứt, Thực hiện nghĩa vụ)",
    "LegalTransaction": "Giao dịch dân sự (Hợp đồng, Hành vi pháp lý đơn phương; mua bán, tặng cho, vay, thuê)",
    "TransactionCondition": "Điều kiện có hiệu lực của giao dịch dân sự (Chủ thể, Ý chí tự nguyện, Mục đích và nội dung, Hình thức)",
    "InvalidityGround": "Căn cứ làm giao dịch dân sự vô hiệu (Vi phạm điều cấm, Trái đạo đức xã hội, Giả tạo, Lừa dối, Đe dọa)",
    "Property": "Tài sản trong quan hệ dân sự (Vật, Tiền, Giấy tờ có giá, Quyền tài sản)",
    "Damage": "Thiệt hại phát sinh (Thiệt hại vật chất, Thiệt hại tinh thần)",
    "Liability": "Trách nhiệm dân sự phát sinh (Bồi thường thiệt hại, Phạt vi phạm, Buộc thực hiện đúng nghĩa vụ)",
    "ExemptionGround": "Căn cứ miễn hoặc giảm trách nhiệm dân sự (Sự kiện bất khả kháng, Lỗi của bên bị thiệt hại)",
    "TimeLimit": "Thời hạn, thời hiệu trong quan hệ dân sự (Thời hiệu khởi kiện, Thời hạn thực hiện nghĩa vụ)",
    "Article": "Điều luật cụ thể của BLDS 2015 quy định về quyền, nghĩa vụ hoặc chế định"
}

RELATION_SCHEMA = {
    "ESTABLISHES_RELATION": "Điều luật xác lập quan hệ dân sự nào (Article -> CivilRelation)",
    "HAS_SUBJECT": "Quan hệ dân sự có chủ thể nào tham gia (CivilRelation -> CivilSubject)",
    "CONFERS_RIGHT": "Quan hệ hoặc giao dịch làm phát sinh quyền dân sự nào (CivilRelation/LegalTransaction -> CivilRight)",
    "IMPOSES_OBLIGATION": "Quan hệ hoặc giao dịch làm phát sinh nghĩa vụ nào (CivilRelation/LegalTransaction -> CivilObligation)",
    "PERFORMED_BY": "Hành vi pháp lý do chủ thể nào thực hiện (LegalAct -> CivilSubject)",
    "CREATES_TRANSACTION": "Hành vi pháp lý tạo lập giao dịch dân sự (LegalAct -> LegalTransaction)",
    "REQUIRES_CONDITION": "Giao dịch yêu cầu điều kiện hiệu lực nào (LegalTransaction -> TransactionCondition)",
    "INVALIDATED_BY": "Giao dịch bị vô hiệu bởi căn cứ nào (LegalTransaction -> InvalidityGround)",
    "INVOLVES_PROPERTY": "Quan hệ hoặc giao dịch liên quan đến tài sản nào (CivilRelation/LegalTransaction -> Property)",
    "CAUSES_DAMAGE": "Hành vi hoặc vi phạm gây ra thiệt hại nào (LegalAct/CivilObligation -> Damage)",
    "INCURS_LIABILITY": "Vi phạm nghĩa vụ làm phát sinh trách nhiệm dân sự nào (CivilObligation/Damage -> Liability)",
    "EXEMPTED_BY": "Trách nhiệm dân sự được miễn hoặc giảm bởi căn cứ nào (Liability -> ExemptionGround)",
    "LIMITED_BY_TIME": "Quyền hoặc nghĩa vụ bị giới hạn bởi thời hạn/thời hiệu nào (CivilRight/CivilObligation -> TimeLimit)"
}
'''

ENTITY_SCHEMA = {
    "CriminalSubject": "Chủ thể chịu trách nhiệm hình sự (Cá nhân, Pháp nhân thương mại; độ tuổi, năng lực TNHS, chức vụ)",
    "CriminalAct": "Hành vi khách quan nguy hiểm cho xã hội được luật hình sự quy định",
    "MensRea": "Yếu tố lỗi của người phạm tội (Cố ý trực tiếp, Cố ý gián tiếp, Vô ý do cẩu thả, Vô ý do quá tự tin)",
    "Consequence": "Hậu quả nguy hại cho xã hội do hành vi gây ra (Chết người, Thiệt hại tài sản, Tổn hại sức khỏe, Xâm phạm trật tự quản lý)",
    "AffectedObject": "Khách thể hoặc đối tượng tác động của tội phạm (Tính mạng, Sức khỏe, Tài sản, Trật tự công cộng, Nhà nước, Người dưới 16 tuổi)",
    "QuantitativeCriteria": "Yếu tố định lượng làm căn cứ cấu thành tội phạm hoặc định khung hình phạt (Giá trị tài sản, Tỷ lệ thương tích, Số lượng, Khối lượng)",
    "Circumstance": "Tình tiết định tội, định khung, tăng nặng hoặc giảm nhẹ TNHS (Có tổ chức, Tái phạm, Phạm tội lần đầu, Lợi dụng chức vụ)",
    "CrimeStage": "Giai đoạn thực hiện tội phạm (Chuẩn bị phạm tội, Phạm tội chưa đạt, Tội phạm hoàn thành)",
    "AccompliceRole": "Vai trò trong đồng phạm (Người tổ chức, Người thực hành, Người xúi giục, Người giúp sức)",
    "ExemptionGround": "Căn cứ loại trừ TNHS hoặc miễn TNHS (Phòng vệ chính đáng, Tình thế cấp thiết, Sự kiện bất ngờ, Không có năng lực TNHS)",
    "Penalty": "Hình phạt chính và bổ sung (Phạt tiền, Phạt tù, Tù chung thân, Tử hình, Cấm đảm nhiệm chức vụ)",
    "JudicialMeasure": "Biện pháp tư pháp không phải hình phạt (Tịch thu vật chứng, Buộc bồi thường, Buộc khôi phục tình trạng ban đầu)",
    "Article": "Điều luật cụ thể của BLHS 2015 quy định về tội danh hoặc chế tài"
}

RELATION_SCHEMA = {
    "DEFINES_CRIME": "Điều luật quy định hành vi nào cấu thành tội phạm (Article -> CriminalAct)",
    "REQUIRES_MENS_REA": "Hành vi yêu cầu dạng lỗi nào để cấu thành tội phạm (CriminalAct -> MensRea)",
    "CAUSES_CONSEQUENCE": "Hành vi gây ra hậu quả gì (CriminalAct -> Consequence)",
    "TARGETS": "Hành vi xâm phạm đến đối tượng/khách thể nào (CriminalAct -> AffectedObject)",
    "REQUIRES_THRESHOLD": "Hành vi hoặc tình tiết yêu cầu yếu tố định lượng nào (CriminalAct/Circumstance -> QuantitativeCriteria)",
    "AGGRAVATED_BY": "Tội phạm bị tăng nặng bởi tình tiết nào (CriminalAct -> Circumstance)",
    "MITIGATED_BY": "TNHS hoặc hình phạt được giảm nhẹ bởi tình tiết nào (Penalty -> Circumstance)",
    "COMMITTED_AT_STAGE": "Tội phạm được thực hiện ở giai đoạn nào (CriminalAct -> CrimeStage)",
    "HAS_ACCOMPLICE_ROLE": "Chủ thể tham gia với vai trò gì trong đồng phạm (CriminalSubject -> AccompliceRole)",
    "EXCLUDED_BY": "TNHS bị loại trừ hoặc miễn bởi căn cứ nào (CriminalAct -> ExemptionGround)",
    "INCURS_PENALTY": "Hành vi hoặc hậu quả dẫn đến hình phạt nào (CriminalAct/Consequence -> Penalty)",
    "APPLIES_JUDICIAL_MEASURE": "Áp dụng biện pháp tư pháp nào (CriminalAct/Penalty -> JudicialMeasure)"
}


LOCAL_MODEL_PATH = "/app/models/DEk21_hcmute_embedding"

# True to use Local Embedding, False to use Google Embedding
USE_LOCAL_EMBEDDING = True


# ================== RULE ENGINE CONFIGURATION ==================
# Enable/disable the rule engine (set to False to use only vector search)
RULE_ENGINE_ENABLED = True

# Minimum domain classification confidence to attempt rule matching (0.0 to 1.0)
# Lower values = more aggressive rule matching, higher values = more conservative
RULE_ENGINE_CONFIDENCE_THRESHOLD = 0.3

# Whether to use LLM to enhance/rephrase rule-based responses
# True = More natural responses but slower, False = Raw rule output (faster)
RULE_ENGINE_LLM_ENHANCEMENT = True

# Logging level for rule engine (DEBUG, INFO, WARNING, ERROR)
RULE_ENGINE_LOG_LEVEL = "INFO"