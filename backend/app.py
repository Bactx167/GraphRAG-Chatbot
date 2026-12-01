import logging
import uuid
import re
import os
import time
import threading
from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from graph_rag import Agent
from ingest import run_ingest_pipeline, graph 
from config import ALLOWED_ORIGINS, NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD

UPLOAD_FOLDER = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data', 'documents'))
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

logger = logging.getLogger("GraphRAG_Logger")
logger.setLevel(logging.INFO)

c_handler = logging.StreamHandler()
c_format = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
c_handler.setFormatter(c_format)
logger.addHandler(c_handler)

log_dir = "/app/logs"
if not os.path.exists(log_dir):
    os.makedirs(log_dir, exist_ok=True)

f_handler = logging.FileHandler(os.path.join(log_dir, 'pipeline_trace.log'), encoding='utf-8')
f_format = logging.Formatter('%(asctime)s\n%(message)s\n----------------------------------------')
f_handler.setFormatter(f_format)
logger.addHandler(f_handler)

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

cors_origins = ALLOWED_ORIGINS.split(",") if ALLOWED_ORIGINS != "*" else "*"
CORS(app, resources={r"/*": {"origins": cors_origins}})

rag_service = None
try:
    rag_service = Agent.get_rag()
    logger.info("GraphRAG Service initialized.")
except Exception as e:
    logger.critical(f"Failed init: {e}")

processing_state = {
    "is_processing": False,
    "status": "Ready",
    "error": None
}

@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({"status": "healthy"}), 200

# API 1: Upload File
@app.route("/api/upload", methods=["POST"])
def upload_file():
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
    
    if file:
        filename = secure_filename(file.filename)
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(save_path)
        return jsonify({"message": "File uploaded successfully", "filename": filename, "path": save_path}), 200

# API 2: Trigger Processing 
@app.route("/api/process", methods=["POST"])
def process_data():
    if processing_state["is_processing"]:
        return jsonify({"error": "Already processing data"}), 409
    
    data = request.get_json()
    mode = data.get("mode") 
    value = data.get("value") 

    if not mode or not value:
        return jsonify({"error": "Missing mode or value"}), 400

    source_path = value
    if mode == 'file':
        source_path = os.path.join(app.config['UPLOAD_FOLDER'], value)
        if not os.path.exists(source_path):
             return jsonify({"error": f"File {value} not found on server"}), 404

    def worker(m, s):
        global processing_state
        global rag_service 
        
        processing_state["is_processing"] = True
        processing_state["status"] = "Processing..."
        processing_state["error"] = None
        
        try:
            logger.info(f"Starting ingestion: {m} - {s}")
            success, msg = run_ingest_pipeline(m, s)
            
            if success:
                logger.info("Ingestion successful. Refreshing GraphRAG Service...")
                try:
                    if rag_service:
                        rag_service.refresh()
                    else:
                        rag_service = Agent.get_rag()
                except Exception as e:
                    logger.error(f"Failed to refresh RAG service: {e}")
            
            processing_state["status"] = "Completed" if success else "Failed"
            if not success:
                processing_state["error"] = msg
            logger.info(f"Ingestion finished: {success} - {msg}")
            
        except Exception as e:
            logger.error(f"Worker crashed: {e}")
            processing_state["status"] = "Failed"
            processing_state["error"] = str(e)
        finally:
            processing_state["is_processing"] = False

    thread = threading.Thread(target=worker, args=(mode, source_path))
    thread.start()

    return jsonify({"message": "Processing started", "status": "processing"}), 202

# API 3: Check Status
@app.route("/api/status", methods=["GET"])
def get_status():
    return jsonify(processing_state)

# API 4: List Uploaded Files
@app.route("/api/files", methods=["GET"])
def list_uploaded_files():
    try:
        query = """
        MATCH (d:Document) 
        WHERE d.source IS NOT NULL AND d.source <> "" 
        RETURN DISTINCT d.source AS filename 
        ORDER BY filename
        """
        result = graph.query(query)
        files = [row['filename'] for row in result]
        return jsonify({"files": files})
    except Exception as e:
        logger.error(f"Error listing files from DB: {e}")
        return jsonify({"error": str(e)}), 500

# API 5: Reset Database
@app.route("/api/reset_db", methods=["POST"])
def reset_database():
    try:
        graph.query("MATCH (n) DETACH DELETE n")
        
        folder = app.config['UPLOAD_FOLDER']
        if os.path.exists(folder):
            for filename in os.listdir(folder):
                file_path = os.path.join(folder, filename)
                try:
                    if os.path.isfile(file_path) or os.path.islink(file_path):
                        os.unlink(file_path)
                except Exception as e:
                    logger.warning(f"Failed to delete {file_path}: {e}")

        global rag_service
        rag_service = Agent.get_rag() 

        logger.info("Local session reset. Neo4j data preserved.")
        return jsonify({"message": "Chat history cleared (Database preserved)"})
        
    except Exception as e:
        logger.error(f"Error resetting DB: {e}")
        return jsonify({"error": str(e)}), 500

# API 6: Chat Endpoint 
@app.route("/ask", methods=["POST"])
def ask_question():
    if processing_state["is_processing"]:
         return jsonify({"error": "System is processing new data. Please wait."}), 503

    if not rag_service:
        return jsonify({"error": "RAG Service not initialized"}), 500

    try:
        data = request.get_json()
        question_text = str(data.get("question", "")).strip()
        if not question_text:
            return jsonify({"error": "Empty question"}), 400

        session_id = data.get("session_id") or str(uuid.uuid4())
        
        logger.info(f"Question: {question_text}")
        response = rag_service.search(query_text=question_text, session_id=session_id)
        
        answer = response.get("answer", "No answer found.")
        citations = response.get("citations", [])
        source_mode = response.get("source", "UNKNOWN")

        log_msg = [f"=== SESSION: {session_id} ==="]
        log_msg.append(f"MODE: {source_mode}")
        log_msg.append(f"QUESTION: {question_text}")
        snippets_preview = [item.get("snippet", "")[:100] + "..." for item in citations[:20]] # if log feels too verbose, change to 5 citations only
        log_msg.append(f"CONTEXT SNIPPETS: {snippets_preview}") 

        log_msg.append(f"ANSWER: {answer}")
        logger.info("\n".join(log_msg))

        return jsonify({
            "response": answer, 
            "session_id": session_id,
            "mode": source_mode,
            "context": [item["snippet"] for item in citations]
        })

    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return jsonify({"error": "Internal Error", "details": str(e)}), 500

# API 7: Graph Visualization Endpoint
@app.route("/api/graph_viz", methods=["POST"])
def get_graph_visualization():
    try:
        data = request.get_json(silent=True) or {}
        user_query = data.get("query")

        DEFAULT_QUERY = """
        MATCH (n)-[r]->(m)
        RETURN
            elementId(n) AS source_id, labels(n) AS source_labels, properties(n) AS source_props,
            elementId(m) AS target_id, labels(m) AS target_labels, properties(m) AS target_props,
            type(r) AS rel_type, elementId(r) AS rel_id,
            elementId(startNode(r)) AS start_id, elementId(endNode(r)) AS end_id
        LIMIT 300
        """

        if not user_query or not user_query.strip():
            logger.info("Using DEFAULT Query")
            query_to_run = DEFAULT_QUERY
        else:
            logger.info(f"Using CUSTOM Query: {user_query}")
            query_to_run = user_query

        start_time = time.time()
        results = graph.query(query_to_run)
        logger.info(f"DB Query Time: {time.time() - start_time:.2f}s")

        # Convert results to raw data for table display
        raw_data = []
        for row in results:
            row_dict = {}
            if hasattr(row, 'keys'):
                for key in row.keys():
                    val = row.get(key)
                    # Convert complex objects to string
                    if hasattr(val, '__dict__'):
                        row_dict[key] = str(val)
                    elif isinstance(val, (list, dict)):
                        row_dict[key] = str(val)
                    else:
                        row_dict[key] = val
            elif isinstance(row, dict):
                for key, val in row.items():
                    if hasattr(val, '__dict__'):
                        row_dict[key] = str(val)
                    elif isinstance(val, (list, dict)):
                        row_dict[key] = str(val)
                    else:
                        row_dict[key] = val
            else:
                row_dict['result'] = str(row)
            raw_data.append(row_dict)

        nodes = {}
        links = []
        nodes_needing_labels = set()
        
        IGNORE_LABELS = ['Resource', 'OfflineResource', 'TwinnedResource', '__Entity__', 'Base', 'Chunk', 'Document']

        def ensure_node_registered(node_obj, fallback_id=None, fallback_props=None, fallback_labels=None):
            nid = None
            labels = fallback_labels or []
            props = fallback_props or {}

            if isinstance(node_obj, dict):
                nid = node_obj.get('id') or node_obj.get('elementId')
                
                if not labels and 'labels' in node_obj:
                    labels = node_obj.get('labels', [])
                
                if not props:
                    props = {k: v for k, v in node_obj.items() if k not in ['id', 'elementId', 'labels']}
            
            elif hasattr(node_obj, 'labels'):
                nid = getattr(node_obj, 'element_id', None) or getattr(node_obj, 'id', None)
                labels = list(node_obj.labels)
                try: 
                    props = dict(node_obj)
                except: 
                    pass

            if nid is None: 
                nid = fallback_id
            if nid is None: 
                return None
            nid = str(nid)

            if not labels:
                nodes_needing_labels.add(nid)

            label = "Unknown"
            if labels:
                candidates = [l for l in labels if l not in IGNORE_LABELS]
                label = candidates[0] if candidates else labels[0]

            try:
                safe_props = dict(props)
                if 'embedding' in safe_props: 
                    del safe_props['embedding']
                if 'text_embedding' in safe_props: 
                    del safe_props['text_embedding']
            except:
                safe_props = {"_raw": str(props)}

            name = safe_props.get("name") or safe_props.get("title") or safe_props.get("fileName") or safe_props.get("chunk_id") or safe_props.get("id") or safe_props.get("article_id") or nid
            if len(str(name)) > 50: 
                name = str(name)[:50] + "..."

            if nid in nodes:
                current = nodes[nid]
                if current['group'] == "Unknown" and label != "Unknown":
                    current['group'] = label
                    current['name'] = str(name)
                    nodes_needing_labels.discard(nid) 
                return nid

            nodes[nid] = {
                "id": nid, 
                "name": str(name), 
                "group": str(label), 
                "details": safe_props
            }
            return nid

        def add_link(sid, tid, rtype, rid=None):
            if sid and tid:
                links.append({
                    "source": str(sid), 
                    "target": str(tid), 
                    "type": str(rtype), 
                    "id": str(rid) if rid else None
                })

        for row_idx, row in enumerate(results):
            
            keys = row.keys() if hasattr(row, 'keys') else []
            if 'id' in keys and 'labels' in keys and 'props' in keys:
                ensure_node_registered(None, row['id'], row['props'], row['labels'])
                continue
            
            if row.get('source_id') and row.get('target_id'):
                s_id = str(row['source_id'])
                t_id = str(row['target_id'])
                ensure_node_registered(None, s_id, row.get('source_props'), row.get('source_labels'))
                ensure_node_registered(None, t_id, row.get('target_props'), row.get('target_labels'))
                add_link(s_id, t_id, row.get('rel_type'), row.get('rel_id'))
                continue

            values = list(row.values()) if hasattr(row, 'values') else (list(row.values()) if isinstance(row, dict) else [row])
            
            collected_nodes = []
            collected_rels = []

            for val_idx, val in enumerate(values):
                if val is None: 
                    continue
                
                if isinstance(val, tuple) and len(val) == 3:
                    start_node, rel_type, end_node = val
                    if isinstance(rel_type, str) and isinstance(start_node, dict) and isinstance(end_node, dict):
                        collected_rels.append({
                            'start': start_node,
                            'end': end_node,
                            'type': rel_type
                        })
                        collected_nodes.append(start_node)
                        collected_nodes.append(end_node)
                        continue
                
                if isinstance(val, dict):
                    has_id = 'id' in val or 'elementId' in val
                    if has_id:
                        collected_nodes.append(val)
                        continue
                
                if hasattr(val, 'labels'):
                    collected_nodes.append(val)
                    continue
                
                if hasattr(val, 'start_node') and hasattr(val, 'end_node'):
                    collected_rels.append({
                        'start': val.start_node,
                        'end': val.end_node,
                        'type': getattr(val, 'type', 'RELATED')
                    })
                    continue

            node_id_map = {}
            for node in collected_nodes:
                if isinstance(node, dict):
                    raw_id = node.get('id') or node.get('elementId')
                else:
                    raw_id = getattr(node, 'element_id', None) or getattr(node, 'id', None)
                
                if raw_id:
                    nid = ensure_node_registered(node)
                    if nid:
                        node_id_map[str(raw_id)] = nid

            for rel in collected_rels:
                s_obj = rel['start']
                e_obj = rel['end']
                r_type = rel['type']
                
                if isinstance(s_obj, dict):
                    s_id = s_obj.get('id') or s_obj.get('elementId')
                elif hasattr(s_obj, 'element_id'):
                    s_id = s_obj.element_id
                elif hasattr(s_obj, 'id'):
                    s_id = s_obj.id
                else:
                    s_id = None

                if isinstance(e_obj, dict):
                    t_id = e_obj.get('id') or e_obj.get('elementId')
                elif hasattr(e_obj, 'element_id'):
                    t_id = e_obj.element_id
                elif hasattr(e_obj, 'id'):
                    t_id = e_obj.id
                else:
                    t_id = None

                sid = ensure_node_registered(s_obj, s_id)
                tid = ensure_node_registered(e_obj, t_id)
                
                if sid and tid:
                    add_link(sid, tid, r_type, None)

        if nodes_needing_labels:
            try:
                logger.info(f"Fetching labels for {len(nodes_needing_labels)} Unknown nodes...")
                
                batch_query = """
                UNWIND $node_ids AS nid
                MATCH (n {id: nid})
                RETURN n.id AS node_id, labels(n) AS labels
                """
                
                label_results = graph.query(batch_query, params={"node_ids": list(nodes_needing_labels)})
                
                logger.info(f"Query returned {len(label_results)} results")
                
                updated_count = 0
                for row in label_results:
                    node_id = str(row.get('node_id'))
                    labels = row.get('labels', [])
                    
                    if not labels or node_id not in nodes:
                        continue
                    
                    candidates = [l for l in labels if l not in IGNORE_LABELS]
                    label = candidates[0] if candidates else labels[0]
                    
                    nodes[node_id]['group'] = label
                    updated_count += 1
                        
                logger.info(f"Updated labels for {updated_count} nodes")
                
            except Exception as e:
                logger.warning(f"Could not fetch labels: {e}", exc_info=True)

        logger.info(f"Graph Viz Result: Found {len(nodes)} nodes and {len(links)} links, {len(raw_data)} raw rows")
        
        return jsonify({
            "nodes": list(nodes.values()), 
            "links": links,
            "raw_data": raw_data,
            "has_graph": len(nodes) > 0
        })

    except Exception as e:
        logger.error(f"Graph Viz Error: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500

# API 8: Delete File API
@app.route("/api/files/<path:filename>", methods=["DELETE"])
def delete_file_api(filename):
    try:
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        if os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted local file: {file_path}")
        else:
            logger.warning(f"File not found locally: {file_path}")

        query = """
        MATCH (d:Document {source: $filename})
        OPTIONAL MATCH (d)<-[:PART_OF]-(child)
        DETACH DELETE d, child
        """
        graph.query(query, params={"filename": filename})
        
        global rag_service
        if rag_service: rag_service.refresh()

        return jsonify({"message": f"Deleted {filename} successfully"}), 200

    except Exception as e:
        logger.error(f"Error deleting file {filename}: {e}")
        return jsonify({"error": str(e)}), 500

def check_db_connection():
    try:
        logger.info(f"Testing connection to: {NEO4J_URI}")
        count = graph.query("MATCH (n) RETURN count(n) AS c")[0]['c']
        logger.info(f"CONNECTED! Total Nodes in DB: {count}")
    except Exception as e:
        logger.error(f"Connection Failed: {e}")

with app.app_context():
    check_db_connection()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)