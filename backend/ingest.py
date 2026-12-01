import os
import logging
import sys
import hashlib
import time
import re
import json
import PyPDF2
import docx
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Tuple
import trafilatura
from langchain_community.graphs.graph_document import GraphDocument, Node, Relationship
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings, ChatGoogleGenerativeAI
from langchain_neo4j import Neo4jGraph, Neo4jVector
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config import (
    NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, NEO4J_DATABASE,
    GOOGLE_API_KEY, EMBEDDING_MODEL, VECTOR_INDEX_NAME,
    QA_LLM_MODEL, ENTITY_SCHEMA, RELATION_SCHEMA,
    LOCAL_MODEL_PATH, USE_LOCAL_EMBEDDING
)
from local_embedding import VietnameseHuggingFaceEmbeddings

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
CHUNK_OUTPUT_PATH = os.path.join(BACKEND_DIR, "output.json")
EXTRACTION_OUTPUT_PATH = os.path.join(BACKEND_DIR, "extracted.json")

graph = Neo4jGraph(
    url=NEO4J_URI, username=NEO4J_USERNAME, password=NEO4J_PASSWORD, database=NEO4J_DATABASE
)

if USE_LOCAL_EMBEDDING:
    logger.info(f"Loading Local Model from: {LOCAL_MODEL_PATH}")
    embeddings = VietnameseHuggingFaceEmbeddings(
        model_name=LOCAL_MODEL_PATH,
        device="cpu" # or "cuda" if Docker has GPU
    )
else:
    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL, google_api_key=GOOGLE_API_KEY
    )

def _slugify(text_value):
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text_value.lower()).strip("_")
    if not slug:
        slug = hashlib.md5(text_value.encode()).hexdigest()[:8]
    return slug

def _append_json_records(path, records):
    if not records:
        return
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                existing = json.load(f)
            if not isinstance(existing, list):
                existing = []
        else:
            existing = []
    except Exception as e:
        logger.warning(f"Failed reading existing JSON at {path}: {e}")
        existing = []

    existing.extend(records)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Failed writing JSON to {path}: {e}")

class GeminiGraphExtractor:
    def __init__(self):
        self.llm = ChatGoogleGenerativeAI(
            model=QA_LLM_MODEL,
            google_api_key=GOOGLE_API_KEY,
            temperature=0,
        )
        self.entity_schema = ENTITY_SCHEMA
        self.relation_schema = RELATION_SCHEMA
        # Process multiple chunks per API call (max ~30k chars = ~15-20 chunks)
        self.chunks_per_api_call = 15
        self.max_chars_per_call = 30000

    def _build_multi_chunk_prompt(self, chunk_data_list):
        """Build prompt for multiple chunks at once"""
        entity_lines = "\n".join([f"- {k}: {v}" for k, v in self.entity_schema.items()])
        relation_lines = "\n".join([f"- {k}: {v}" for k, v in self.relation_schema.items()])
        
        chunks_text = []
        for idx, (chunk_id, text) in enumerate(chunk_data_list, 1):
            chunks_text.append(f"=== CHUNK {idx} (ID: {chunk_id}) ===\n{text}\n")
        
        combined_text = "\n".join(chunks_text)
        
        return (
            "Extract legal entities and relationships from the following chunks. "
            "Process ALL chunks and return results for each chunk separately. "
            "Use ONLY the provided labels. Return JSON only.\n\n"
            "Allowed entity labels:\n"
            f"{entity_lines}\n\n"
            "Allowed relation labels (source -> target):\n"
            f"{relation_lines}\n\n"
            "Response JSON schema (one entry per chunk):\n"
            "[\n"
            "  {\n"
            '    "chunk_id": "<chunk_id>",\n'
            '    "entities": [ {"name": "<string>", "type": "<entity label>"} ],\n'
            '    "relations": [ {"source": "<entity name>", "target": "<entity name>", "type": "<relation label>"} ]\n'
            "  },\n"
            "  ...\n"
            "]\n"
            "Use empty lists if nothing found. Do not include explanations or markdown.\n\n"
            f"Chunks:\n{combined_text}"
        )

    def _parse_json(self, content):
        if not content:
            return []
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            cleaned = cleaned.replace("json", "", 1).strip()
        try:
            parsed = json.loads(cleaned)
            # Handle both single object and array responses
            if isinstance(parsed, dict):
                return [parsed]
            return parsed if isinstance(parsed, list) else []
        except Exception as e:
            logger.warning(f"Could not parse LLM JSON, returning empty. Raw: {cleaned[:200]}... Error: {e}")
            return []

    def _process_chunk_batch(self, documents: List[Document]) -> Tuple[List[GraphDocument], List[dict]]:
        """Process a batch of chunks in a single API call"""
        if not documents:
            return [], []
        
        # Prepare chunk data
        chunk_data_list = []
        doc_map = {}
        for doc in documents:
            text = doc.page_content
            if len(text) < 30:
                continue
            chunk_id = doc.metadata.get("chunk_id")
            chunk_data_list.append((chunk_id, text))
            doc_map[chunk_id] = doc
        
        if not chunk_data_list:
            return [], []
        
        # Build prompt and call API
        prompt = self._build_multi_chunk_prompt(chunk_data_list)
        try:
            response = self.llm.invoke(prompt)
            content = getattr(response, "content", str(response))
            results_list = self._parse_json(content)
        except Exception as e:
            logger.warning(f"Gemini extraction error on batch: {e}")
            results_list = []
        
        # Process results
        graph_docs = []
        extracted_records = []
        
        # Create a mapping from chunk_id to results
        results_by_chunk = {}
        for idx, result in enumerate(results_list):
            chunk_id = result.get("chunk_id")
            if chunk_id:
                results_by_chunk[chunk_id] = result
            elif idx < len(chunk_data_list):
                # Fallback: match by position if chunk_id missing
                chunk_id = chunk_data_list[idx][0]
                results_by_chunk[chunk_id] = result
        
        # Process each document
        for idx, (chunk_id, text) in enumerate(chunk_data_list):
            doc = doc_map[chunk_id]
            source = doc.metadata.get("source")
            article_id = doc.metadata.get("article_id")
            
            # Get results for this chunk (try by ID first, then by position)
            results = results_by_chunk.get(chunk_id)
            if not results and idx < len(results_list):
                results = results_list[idx]
            if not results:
                results = {"entities": [], "relations": []}
            
            nodes_dict = {}
            relationships = []
            
            chunk_node = Node(
                id=chunk_id,
                type="ArticleChunk",
                properties={"text": text, "article_id": article_id, "source": source}
            )
            nodes_dict["__chunk__"] = chunk_node
            
            entity_nodes = []
            for ent in results.get("entities", []):
                label = ent.get("type")
                name = (ent.get("name") or "").strip()
                if not name or label not in self.entity_schema:
                    continue
                
                node_id = f"{chunk_id}_{_slugify(name)}"
                node = Node(
                    id=node_id,
                    type=label,
                    properties={"name": name}
                )
                nodes_dict[name.lower()] = node
                entity_nodes.append({"id": node_id, "name": name, "type": label})
                
                relationships.append(Relationship(
                    source=chunk_node, target=node, type="MENTIONS"
                ))
            
            relation_records = []
            for rel in results.get("relations", []):
                rel_type = rel.get("type")
                src_name = (rel.get("source") or "").strip().lower()
                tgt_name = (rel.get("target") or "").strip().lower()
                if rel_type not in self.relation_schema or not src_name or not tgt_name:
                    continue
                
                src_node = nodes_dict.get(src_name)
                tgt_node = nodes_dict.get(tgt_name)
                if src_node and tgt_node:
                    relationships.append(Relationship(
                        source=src_node, target=tgt_node, type=rel_type
                    ))
                    relation_records.append({
                        "source": src_node.id,
                        "target": tgt_node.id,
                        "type": rel_type
                    })
            
            final_nodes = list(nodes_dict.values())
            if len(final_nodes) > 1:
                graph_docs.append(GraphDocument(
                    nodes=final_nodes, relationships=relationships, source=doc
                ))
            
            extracted_records.append({
                "chunk_id": chunk_id,
                "source": source,
                "article_id": article_id,
                "entities": entity_nodes,
                "relations": relation_records,
            })
        
        return graph_docs, extracted_records

    def extract_graph_documents_parallel(self, documents: List[Document], max_workers: int = 10) -> Tuple[List[GraphDocument], List[dict]]:
        """Process documents in parallel batches"""
        if not documents:
            return [], []
        
        # Group chunks into batches (respecting char limits)
        batches = []
        current_batch = []
        current_chars = 0
        
        for doc in documents:
            text = doc.page_content
            if len(text) < 30:
                continue
            
            text_len = len(text)
            # If adding this chunk would exceed limits, start new batch
            if (current_batch and 
                (len(current_batch) >= self.chunks_per_api_call or 
                 current_chars + text_len > self.max_chars_per_call)):
                batches.append(current_batch)
                current_batch = [doc]
                current_chars = text_len
            else:
                current_batch.append(doc)
                current_chars += text_len
        
        if current_batch:
            batches.append(current_batch)
        
        logger.info(f"Processing {len(documents)} chunks in {len(batches)} parallel batches...")
        
        # Process batches in parallel
        all_graph_docs = []
        all_extracted_records = []
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(self._process_chunk_batch, batch): i 
                      for i, batch in enumerate(batches)}
            
            completed = 0
            for future in as_completed(futures):
                batch_idx = futures[future]
                try:
                    graph_docs, extracted_records = future.result()
                    all_graph_docs.extend(graph_docs)
                    all_extracted_records.extend(extracted_records)
                    completed += 1
                    logger.info(f"Completed batch {completed}/{len(batches)} ({len(graph_docs)} graph docs)")
                except Exception as e:
                    logger.error(f"Error processing batch {batch_idx}: {e}")
        
        return all_graph_docs, all_extracted_records


gemini_extractor = GeminiGraphExtractor()

def clean_text(text):
    if not text: return ""
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    text = re.sub(r'[ \t]+', ' ', text) 
    text = re.sub(r'\n\s+', '\n', text).strip()
    return text

def hierarchical_legal_splitter(text, source_filename):
    logger.info(f"Hierarchical Splitting for {source_filename}...")

    strict_chapter_pattern = (
        r"(Chương\s+[IVXLCDM]+\s*[\n\r]*[A-ZÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬ"
        r"ĐÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤ"
        r"ƯỨỪỬỮỰ\s]+?)(?=\s*Điều|$)"
    )

    strict_article_pattern = (
        r"(Điều\s+\d+[a-z]?\.\s*[A-ZÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬ"
        r"ĐÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤ"
        r"ƯỨỪỬỮỰ][^\n]+)"
    )

    loose_chapter_pattern = r"(Chương\s+[IVXLCDM]+[^\n]*)"
    loose_article_pattern = r"(Điều\s+\d+[^\n]*)"

    sections = re.split(
        f"({strict_chapter_pattern}|{strict_article_pattern})",
        text,
        flags=re.DOTALL
    )

    strict_article_matches = re.findall(strict_article_pattern, text)
    if len(strict_article_matches) < 2:
        logger.warning("Strict regex failed. Falling back to lenient regex.")
        sections = re.split(
            f"({loose_chapter_pattern}|{loose_article_pattern})",
            text,
            flags=re.DOTALL
        )

    current_chapter = None
    current_article = None
    buffer = ""
    documents = []

    def push_chunk():
        nonlocal documents
        if current_article and buffer.strip():
            article_num = re.findall(r"\d+", current_article)[0]
            article_id = f"Điều_{article_num}"

            raw_text = buffer.strip()
            title = f"{current_article} |".strip()

            # Split long text into sub-chunks
            sub_chunks = split_long_context(title, raw_text, max_length=1800)

            for sub in sub_chunks:
                documents.append(Document(
                    page_content=f"{sub['title']}\n{sub['context']}",
                    metadata={
                        "source": source_filename,
                        "article_id": article_id,
                        "chunk_id": f"{source_filename}_{article_id}_{len(documents)+1}"
                    }
                ))

    # Walk through sections exactly as before
    for section in sections:
        if not section or not section.strip():
            continue

        clean = section.strip()

        # Detect chapter
        if re.fullmatch(strict_chapter_pattern, clean) or \
           re.fullmatch(loose_chapter_pattern, clean):
            push_chunk()
            current_chapter = clean
            buffer = ""
            continue

        # Detect article
        if re.fullmatch(strict_article_pattern, clean) or \
           re.fullmatch(loose_article_pattern, clean):
            push_chunk()
            current_article = clean
            buffer = ""
            continue

        # Accumulate article body
        if current_article:
            buffer += " " + clean

    push_chunk()

    logger.info(f"Created {len(documents)} chunks from {source_filename}")
    return documents

def split_long_context(title, context, max_length=1800):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_length,
        chunk_overlap=250,
        separators=["\n\n", "\n", ". ", " ", ""]
    )

    sub_chunks = splitter.split_text(context)
    return [
        {"title": title, "context": sub.strip()}
        for sub in sub_chunks
    ]

def serialize_chunks(chunks):
    serialized = []
    for doc in chunks:
        serialized.append({
            "chunk_id": doc.metadata.get("chunk_id"),
            "article_id": doc.metadata.get("article_id"),
            "source": doc.metadata.get("source"),
            "text": doc.page_content,
        })
    return serialized

def process_url_trafilatura(url):
    """Fetch and extract text from URL using Trafilatura."""
    logger.info(f"Fetching URL: {url}")
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            logger.error(f"Failed to fetch URL: {url}")
            return None, url

        # Extract text content
        text_content = trafilatura.extract(downloaded, include_images=False, include_links=False)
        
        if not text_content:
            logger.error(f"No content extracted from {url}")
            return None, url

        return clean_text(text_content), url
        
    except Exception as e:
        logger.error(f"Error processing URL {url}: {e}")
        return None, url
        
def process_file_local(filepath):
    filename = os.path.basename(filepath)
    ext = os.path.splitext(filename)[1].lower()
    text = ""
    try:
        if ext == ".pdf":
            with open(filepath, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages:
                    extracted = page.extract_text()
                    if extracted: text += extracted + "\n"
        elif ext in [".docx", ".doc"]:
            doc = docx.Document(filepath)
            text = "\n".join([p.text for p in doc.paragraphs])
        elif ext == ".txt":
            with open(filepath, "r", encoding="utf-8") as f:
                text = f.read()
        return clean_text(text), filename
    except Exception as e:
        logger.error(f"Error reading file {filename}: {e}")
        return None, filename

def ingest_document_optimized(text, filename):
    if not text: return False, "Empty text"
    
    doc_id = hashlib.md5(filename.encode()).hexdigest()
    
    try:
        # 1. Metadata Node
        graph.query(
            "MERGE (d:Document {id: $doc_id}) SET d.source = $source, d.name = $name",
            params={"doc_id": doc_id, "source": filename, "name": filename}
        )

        # 2. Hierarchical Splitting
        chunks = hierarchical_legal_splitter(text, filename)
        if not chunks:
            msg = "Ingest Failed: No chunks created. Check file format or regex."
            logger.error(msg)
            return False, msg

        _append_json_records(CHUNK_OUTPUT_PATH, serialize_chunks(chunks))

        # 3. Vector Indexing
        logger.info("Indexing vectors...")
        Neo4jVector.from_documents(
            chunks, embeddings, url=NEO4J_URI, username=NEO4J_USERNAME, password=NEO4J_PASSWORD,
            index_name=VECTOR_INDEX_NAME, node_label="ArticleChunk", 
            text_node_property="text", embedding_node_property="embedding"
        )

        # 4. Graph Construction (Gemini) - Optimized with parallel processing
        logger.info(f"Extracting graph data with Gemini from {len(chunks)} chunks...")
        start_time = time.time()
        
        # Process all chunks in parallel batches
        all_graph_docs, all_extracted_records = gemini_extractor.extract_graph_documents_parallel(
            chunks, max_workers=20  # Process up to 20 batches concurrently
        )
        
        # Write all graph documents to Neo4j at once (more efficient)
        if all_graph_docs:
            logger.info(f"Writing {len(all_graph_docs)} graph documents to Neo4j...")
            graph.add_graph_documents(all_graph_docs, baseEntityLabel=True, include_source=True)
        
        elapsed = time.time() - start_time
        logger.info(f"Graph extraction completed in {elapsed:.1f}s ({len(chunks)/elapsed:.1f} chunks/sec)")

        # Persist extracted entities/relations to JSON (write once at the end)
        _append_json_records(EXTRACTION_OUTPUT_PATH, all_extracted_records)

        # 5. Link Chunk -> Document source
        graph.query("""
            MATCH (c:ArticleChunk), (d:Document {id: $doc_id})
            WHERE c.source = d.source
            MERGE (c)-[:PART_OF]->(d)
        """, params={"doc_id": doc_id})

        # 6. Aggregate SAME_ARTICLE (Optional)
        logger.info("Linking related chunks...")
        graph.query("""
            MATCH (d:Document {id: $doc_id})<-[:PART_OF]-(c1:ArticleChunk)
            MATCH (d)<-[:PART_OF]-(c2:ArticleChunk)
            WHERE c1.article_id = c2.article_id AND elementId(c1) < elementId(c2)
            MERGE (c1)-[:SAME_ARTICLE]-(c2)
        """, params={"doc_id": doc_id})

        return True, f"Ingested {len(chunks)} chunks."

    except Exception as e:
        logger.error(f"Ingest Error: {e}", exc_info=True)
        return False, str(e)

def run_ingest_pipeline(mode, source):
    try:
        if mode == 'url':
            text, url = process_url_trafilatura(source)
            if text:
                return ingest_document_optimized(text, url)
            else:
                return False, f"Could not extract text from URL: {source}"
        elif mode == 'file':
            text, filename = process_file_local(source)
            if text: 
                return ingest_document_optimized(text, filename)
        elif mode == 'folder':
            if os.path.isdir(source):
                results = []
                for f in os.listdir(source):
                    f_path = os.path.join(source, f)
                    if os.path.isfile(f_path) and not f.startswith('.'):
                        t, fn = process_file_local(f_path)
                        if t:
                            res, msg = ingest_document_optimized(t, fn)
                            results.append(f"{fn}: {msg}")
                return True, "\n".join(results)
        return False, "Processing failed."
    except Exception as e:
        return False, str(e)

if __name__ == "__main__":
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg.startswith("http"):
            run_ingest_pipeline('url', arg)
        elif os.path.isfile(arg):
            run_ingest_pipeline('file', arg)
        elif os.path.isdir(arg):
             run_ingest_pipeline('folder', arg)
        else:
            print("Invalid argument.")
    else:
        print("ERROR: No argument provided.")