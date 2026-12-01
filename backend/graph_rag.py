import logging
import json
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_neo4j import Neo4jGraph, Neo4jVector
from langchain_cohere import CohereRerank
from langchain_core.documents import Document

from config import (
    NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, NEO4J_DATABASE,
    GOOGLE_API_KEY, COHERE_API_KEY, EMBEDDING_MODEL, VECTOR_INDEX_NAME,
    QA_LLM_MODEL, LOCAL_MODEL_PATH, USE_LOCAL_EMBEDDING,
    RULE_ENGINE_ENABLED, RULE_ENGINE_CONFIDENCE_THRESHOLD, RULE_ENGINE_LLM_ENHANCEMENT
)
from local_embedding import VietnameseHuggingFaceEmbeddings

# Rule Engine imports
from rule_engine import DomainClassifier, RuleEngine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("Legal_RAG_Logger")

class GraphRAGService:
    _instance = None

    def __init__(self):
        self.llm = ChatGoogleGenerativeAI(
            model=QA_LLM_MODEL,
            google_api_key=GOOGLE_API_KEY,
            temperature=0.0,
        )
        if USE_LOCAL_EMBEDDING:
            logger.info("Initializing GraphRAG with Local Embedding...")
            self.embeddings = VietnameseHuggingFaceEmbeddings(
                model_name=LOCAL_MODEL_PATH,
                device="cpu"
            )
        else:
            self.embeddings = GoogleGenerativeAIEmbeddings(
                model=EMBEDDING_MODEL, google_api_key=GOOGLE_API_KEY
            )
        self.graph = Neo4jGraph(
            url=NEO4J_URI, username=NEO4J_USERNAME, password=NEO4J_PASSWORD, database=NEO4J_DATABASE
        )
        self.vector_store = None
        # Initialize Cohere Reranker
        self.reranker = None
        if COHERE_API_KEY:
            try:
                self.reranker = CohereRerank(
                    model="rerank-v3.5",
                    cohere_api_key=COHERE_API_KEY,
                    top_n=20  # Take top 20 after reranking
                )
                logger.info("Cohere Reranker initialized successfully.")
            except Exception as e:
                logger.warning(f"Cohere Reranker initialization failed: {e}")
        else:
            logger.warning("COHERE_API_KEY not found. Reranking will be skipped.")
        
        # Initialize Rule Engine components
        self.domain_classifier = None
        self.rule_engine = None
        if RULE_ENGINE_ENABLED:
            try:
                self.domain_classifier = DomainClassifier()
                self.rule_engine = RuleEngine(self.graph)
                stats = self.rule_engine.get_stats()
                logger.info(f"[RULE_ENGINE] Initialized with {stats['total_rules']} rules "
                           f"(Criminal: {stats['criminal_rules']}, Civil: {stats['civil_rules']}, "
                           f"Cross-domain: {stats['cross_domain_rules']})")
            except Exception as e:
                logger.warning(f"[RULE_ENGINE] Initialization failed: {e}. Falling back to vector search only.")
                self.domain_classifier = None
                self.rule_engine = None
        else:
            logger.info("[RULE_ENGINE] Disabled via configuration.")
        
        self._initialize_chains()

    def _initialize_chains(self):
        try:
            self.vector_store = Neo4jVector.from_existing_graph(
                embedding=self.embeddings,
                url=NEO4J_URI,
                username=NEO4J_USERNAME,
                password=NEO4J_PASSWORD,
                index_name=VECTOR_INDEX_NAME,
                node_label="ArticleChunk", 
                text_node_properties=["text"], 
                embedding_node_property="embedding",
                search_type="hybrid"
            )
            logger.info("Vector Store initialized successfully.")
        except Exception as e:
            logger.warning(f"Vector Store init deferred: {e}")

    def refresh(self):
        """Called by app.py after new data is ingested"""
        logger.info("Refreshing GraphRAG Service...")
        self._initialize_chains()

    def search(self, query_text: str, session_id: str = "default"):
        if not self.vector_store: self._initialize_chains()
        
        # ============ RULE ENGINE: Try rule-based lookup first ============
        if self.rule_engine and self.domain_classifier:
            try:
                # Step 0: Classify the query domain
                domain, confidence = self.domain_classifier.classify(query_text)
                logger.info(f"[RULE_ENGINE] Domain: {domain}, Confidence: {confidence:.2f}")
                
                # Step 1: Try rule engine if confidence meets threshold
                if confidence >= RULE_ENGINE_CONFIDENCE_THRESHOLD:
                    rule_result = self.rule_engine.execute(query_text, domain)
                    
                    if rule_result:
                        logger.info(f"[RULE_ENGINE] Rule matched: {rule_result['rule_name']}")
                        
                        # Build response from rule results
                        return self._build_rule_response(
                            query_text=query_text,
                            rule_result=rule_result,
                            domain=domain
                        )
                else:
                    logger.info(f"[RULE_ENGINE] Confidence {confidence:.2f} below threshold "
                               f"{RULE_ENGINE_CONFIDENCE_THRESHOLD}, skipping rules.")
            except Exception as e:
                logger.warning(f"[RULE_ENGINE] Error during rule execution: {e}. Falling back to vector search.")
        
        # ============ VECTOR SEARCH: Fallback to existing behavior ============
        
        try:
            # 1. Vector Search (Hybrid) - Retrieve broader set of chunks
            initial_k = 100
            docs = self.vector_store.similarity_search(query_text, k=initial_k)
            
            logger.info(f"Query: {query_text}")
            logger.info(f"Retrieved {len(docs)} chunks from vector search.")
            
            # 2. Rerank using Cohere (if available)
            if self.reranker and len(docs) > 0:
                try:
                    # Rerank the documents - top_n=20 is set in constructor
                    reranked_results = self.reranker.rerank(query=query_text, documents=docs)
                    
                    # CohereRerank returns a list - extract Document objects properly
                    reranked_docs = []
                    for result in reranked_results:
                        doc_to_add = None
                        
                        # Check if result is a dict (Cohere may return dict format with index/score)
                        if isinstance(result, dict):
                            # Cohere returns: {'index': int, 'relevance_score': float, 'document': Document}
                            # Use index to map back to original docs (most reliable)
                            if 'index' in result:
                                idx = result['index']
                                if 0 <= idx < len(docs):
                                    doc_to_add = docs[idx]  # Use original Document object
                                else:
                                    logger.warning(f"Invalid index {idx} from rerank result")
                            # Fallback: try to extract document field
                            elif 'document' in result:
                                doc_to_add = result['document']
                                # If document is a dict, convert it
                                if isinstance(doc_to_add, dict):
                                    page_content = (doc_to_add.get('page_content') or 
                                                  doc_to_add.get('text') or 
                                                  doc_to_add.get('content') or '')
                                    if not page_content:
                                        logger.warning(f"Empty page_content in rerank result dict")
                                    metadata = doc_to_add.get('metadata', {})
                                    doc_to_add = Document(page_content=page_content, metadata=metadata)
                            else:
                                # Dict without index or document - skip relevance_score, try to use as doc
                                if 'relevance_score' not in result or 'page_content' in result:
                                    page_content = (result.get('page_content') or 
                                                  result.get('text') or 
                                                  result.get('content') or '')
                                    if page_content:
                                        metadata = result.get('metadata', {})
                                        doc_to_add = Document(page_content=page_content, metadata=metadata)
                        elif hasattr(result, 'page_content'):
                            # Already a Document object
                            doc_to_add = result
                        
                        if doc_to_add and hasattr(doc_to_add, 'page_content') and doc_to_add.page_content:
                            reranked_docs.append(doc_to_add)
                        else:
                            logger.warning(f"Could not extract valid Document from rerank result: {type(result)}")
                    
                    # Ensure we don't exceed 20 (top_n should handle this, but be safe)
                    docs = reranked_docs[:20] if len(reranked_docs) > 20 else reranked_docs
                    logger.info(f"Reranked to top {len(docs)} chunks using Cohere (from {initial_k} initial chunks).")
                except Exception as e:
                    logger.warning(f"Reranking failed, using original results: {e}", exc_info=True)
                    # Fallback: take top 20 from original results
                    docs = docs[:20]
            else:
                # If no reranker, just take top 20
                docs = docs[:20]
                logger.info(f"Using top {len(docs)} chunks (reranking not available).")
            
            context_data = []
            citations = []

            for i, doc in enumerate(docs):
                content = doc.page_content
                src = doc.metadata.get("source", "Unknown")
                art_id = doc.metadata.get("article_id", "Unknown")
                chunk_id = doc.metadata.get("chunk_id")
                
                structured_info = ""
                try:
                    if chunk_id:
                        cypher = """
                        MATCH (c:ArticleChunk {id: $chunk_id})-[:MENTIONS]->(n)
                        OPTIONAL MATCH (n)-[r]->(target)
                        RETURN n.name, type(r), target.name
                        LIMIT 15
                        """
                        graph_res = self.graph.query(cypher, params={"chunk_id": chunk_id})
                        if graph_res:
                            rels = [f"- {row['n.name']} --[{row['type(r)']}]--> {row['target.name']}" 
                                    for row in graph_res if row['type(r)'] is not None]
                            if rels:
                                structured_info = "\n[CẤU TRÚC PHÁP LÝ TRÍCH XUẤT]:\n" + "\n".join(rels)
                except Exception as ex:
                    logger.warning(f"Graph lookup failed: {ex}")

                combined_context = f"Nguồn: {src} | {art_id}\nNội dung chi tiết:\n{content}\n{structured_info}"
                context_data.append(combined_context)
                
                citations.append({
                    "source": src, 
                    "article": art_id, 
                    "snippet": content[:400],
                    "logic": structured_info
                })

            full_context = "\n----------------\n".join(context_data)

            # 3. Prompt Gemini
            final_prompt = f"""
            Bạn là Trợ lý Pháp lý Việt Nam thông minh, có khả năng tư duy logic và tổng hợp thông tin xuất sắc.
            
            MỤC TIÊU: Giúp người dùng giải quyết vấn đề pháp lý hoặc trả lời, giải thích các vấn đề pháp lý bằng cách phân tích và xâu chuỗi thông tin từ dữ liệu được cung cấp.
            
            DỮ LIỆU THAM KHẢO (Bao gồm văn bản luật và cấu trúc logic):
            {full_context}
            
            CÂU HỎI NGƯỜI DÙNG: "{query_text}"
            
            HƯỚNG DẪN XỬ LÝ:
            1. **Phân tích tổng hợp**: 
               - Đừng chỉ tìm từ khóa chính xác. Hãy đọc hiểu ngữ cảnh.
               - Dữ liệu có thể bị chia nhỏ thành nhiều phần. Hãy xâu chuỗi chúng lại (Ví dụ: Phần 1 nói về hành vi, Phần 2 nói về mức phạt -> Hãy ghép lại để trả lời).
               - Sử dụng phần [CẤU TRÚC PHÁP LÝ TRÍCH XUẤT] (nếu có) để hiểu mối quan hệ nhân quả.

            2. **Tư duy suy luận (Reasoning)**:
               - Nếu người dùng hỏi "Làm thế nào?" hoặc tương tự, hãy tìm quy trình hoặc hồ sơ.
               - Nếu người dùng hỏi "Có bị phạt không?" hoặc tương tự, hãy tìm hành vi vi phạm và đối chiếu với chế tài.
               - Nếu thông tin không nói trực tiếp nhưng có thể suy luận logic từ các quy định (ví dụ: A cấm B, người dùng làm B -> Suy ra là vi phạm), hãy đưa ra nhận định đó.

            3. **Trình bày câu trả lời**:
               - Trả lời tự nhiên, rõ ràng, giống như một luật sư đang tư vấn.
               - **Về nguồn trích dẫn**: Không cần quá cứng nhắc về số hiệu Điều/Khoản nếu dữ liệu bị thiếu tiêu đề. Hãy dùng cụm từ như "Theo quy định được cung cấp...", "Dựa trên văn bản...", hoặc nhắc đến tên văn bản/số điều nếu thấy rõ.
            
            XỬ LÝ KHI THIẾU THÔNG TIN:
            - Nếu dữ liệu chỉ trả lời được một phần câu hỏi, hãy trả lời phần đó và nói rõ: "Dựa trên tài liệu hiện có, tôi chỉ tìm thấy thông tin về..., chưa có thông tin về..."
            - Tuyệt đối không tự bịa ra mức phạt hoặc quy định không có trong Dữ liệu tham khảo.

            HÃY TRẢ LỜI NGAY BÂY GIỜ (Bằng tiếng Việt):
            """

            response = self.llm.invoke(final_prompt)
            logger.info(f"Gemini Answer: {response.content}")
            
            return {
                "answer": response.content,
                "citations": citations,
                "source": "GraphRAG_Hierarchical"
            }

        except Exception as e:
            logger.error(f"Search failed: {e}", exc_info=True)
            return {"answer": "Lỗi hệ thống trong quá trình truy xuất.", "error": str(e)}
    
    def _build_rule_response(self, query_text: str, rule_result: dict, domain: str) -> dict:
        """
        Build a response from rule engine results.
        
        Optionally enhances the response using LLM for more natural language output.
        
        Args:
            query_text: Original user query
            rule_result: Dictionary from RuleEngine.execute()
            domain: Classified domain type
            
        Returns:
            Response dictionary with answer, citations, and source
        """
        formatted_result = rule_result.get("formatted", "")
        citations = rule_result.get("citations", [])
        rule_name = rule_result.get("rule_name", "unknown")
        rule_description = rule_result.get("rule_description", "")
        
        if RULE_ENGINE_LLM_ENHANCEMENT and formatted_result:
            # Use LLM to make the response more natural
            try:
                domain_context = {
                    "CRIMINAL": "Bộ luật Hình sự 2015",
                    "CIVIL": "Bộ luật Dân sự 2015",
                    "BOTH": "Bộ luật Hình sự và Dân sự",
                }.get(domain, "pháp luật Việt Nam")
                
                enhancement_prompt = f"""
                Bạn là Trợ lý Pháp lý Việt Nam. Người dùng đã hỏi một câu hỏi và hệ thống đã tra cứu được thông tin từ {domain_context}.
                
                CÂU HỎI CỦA NGƯỜI DÙNG: "{query_text}"
                
                THÔNG TIN TRA CỨU ĐƯỢC (từ cơ sở dữ liệu pháp luật):
                {formatted_result}
                
                NHIỆM VỤ:
                1. Diễn đạt lại thông tin trên một cách tự nhiên, dễ hiểu cho người dùng
                2. Giữ nguyên TẤT CẢ thông tin pháp lý quan trọng (tội danh, hình phạt, điều kiện, v.v.)
                3. Trả lời như một luật sư đang tư vấn cho khách hàng
                4. Nếu thông tin chưa đầy đủ, hãy nói rõ "Dựa trên dữ liệu tra cứu được..."
                5. KHÔNG tự bịa thêm thông tin không có trong phần TRA CỨU
                
                HÃY TRẢ LỜI NGAY (bằng tiếng Việt):
                """
                
                llm_response = self.llm.invoke(enhancement_prompt)
                answer = llm_response.content
                logger.info(f"[RULE_ENGINE] LLM enhanced response for rule: {rule_name}")
                
            except Exception as e:
                logger.warning(f"[RULE_ENGINE] LLM enhancement failed: {e}. Using raw result.")
                answer = f"**{rule_description}**\n\n{formatted_result}"
        else:
            # Use raw formatted result
            answer = f"**{rule_description}**\n\n{formatted_result}"
        
        logger.info(f"[RULE_ENGINE] Response built from rule: {rule_name}, domain: {domain}")
        
        return {
            "answer": answer,
            "citations": citations,
            "source": f"RULE_ENGINE:{rule_name}",
            "domain": domain
        }

    @classmethod
    def get_instance(cls):
        if cls._instance is None: cls._instance = cls()
        return cls._instance
    
class Agent:
    @staticmethod
    def get_rag(): return GraphRAGService.get_instance()