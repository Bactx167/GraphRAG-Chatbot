const chatBox = document.getElementById('chat-box');
const userInput = document.getElementById('user-input');
const sendBtn = document.getElementById('send-btn');
const modal = document.getElementById('dataModal');
const statusIndicator = document.getElementById('status-indicator');
const processBtn = document.getElementById('process-btn');
const fileListEl = document.getElementById('file-list');

const sidebarPanel = document.getElementById('sidebar-panel');
const toggleIcon = document.getElementById('toggle-icon');

const graphModal = document.getElementById('graphModal');
const graphHeader = document.getElementById('graphModalHeader');
const graphContent = graphModal ? graphModal.querySelector('.modal-content') : null;

let currentMode = 'file';
let isProcessing = false;
let isSidebarCollapsed = false;
let statusInterval = null; 

let sessionId = localStorage.getItem('graphrag_session_id');
if (!sessionId) {
    sessionId = 'sess_' + Date.now() + '_' + Math.floor(Math.random() * 1000);
    localStorage.setItem('graphrag_session_id', sessionId);
}

document.addEventListener('DOMContentLoaded', () => {
    loadFileList();
    checkStatus();

    if (statusInterval) clearInterval(statusInterval);
    statusInterval = setInterval(checkStatus, 2000);

    setupDragAndDrop();

    if (graphContent && graphHeader) {
        dragElement(graphContent, graphHeader);
    }
});

function showToast(message, opts = {}) {
    const { timeout = 3500, level = 'info' } = opts;
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.style.position = 'fixed';
        container.style.right = '16px';
        container.style.top = '16px';
        container.style.zIndex = 9999;
        document.body.appendChild(container);
    }

    const t = document.createElement('div');
    t.className = 'toast-item';
    t.style.marginBottom = '8px';
    t.style.padding = '10px 14px';
    t.style.borderRadius = '8px';
    t.style.boxShadow = '0 4px 10px rgba(0,0,0,0.08)';
    t.style.maxWidth = '320px';
    t.style.fontSize = '0.95rem';
    t.style.lineHeight = '1.2';
    t.style.background = level === 'error' ? '#FDECEA' : level === 'warn' ? '#FFF7E6' : '#EDF8FF';
    t.style.color = level === 'error' ? '#9B1C1C' : level === 'warn' ? '#8A6A00' : '#0B4D8A';

    t.innerHTML = message;
    container.appendChild(t);

    setTimeout(() => {
        t.style.transition = 'opacity 300ms ease, transform 300ms ease';
        t.style.opacity = '0';
        t.style.transform = 'translateX(20px)';
        setTimeout(() => t.remove(), 320);
    }, timeout);
}

function formatText(text) {
    if (!text) return "";
    return text.replace(/\*\*(.*?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>');
}

function toggleSidebar() {
    isSidebarCollapsed = !isSidebarCollapsed;
    if (isSidebarCollapsed) {
        sidebarPanel.classList.add('collapsed');
        toggleIcon.innerHTML = '<polyline points="13 17 18 12 13 7"></polyline><polyline points="6 17 11 12 6 7"></polyline>';
    } else {
        sidebarPanel.classList.remove('collapsed');
        toggleIcon.innerHTML = '<polyline points="15 18 9 12 15 6"></polyline>';
    }
}

function openModal() { if(modal) modal.style.display = 'flex'; }
function closeModal() { if(modal) modal.style.display = 'none'; }

function switchTab(mode, ev) {
    currentMode = mode;
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    if (ev && ev.target) ev.target.classList.add('active');
    
    if (mode === 'file') {
        document.getElementById('file-section').style.display = 'block';
        document.getElementById('url-section').style.display = 'none';
    } else {
        document.getElementById('file-section').style.display = 'none';
        document.getElementById('url-section').style.display = 'block';
    }
}

async function startProcessing() {
    let payload = {};
    processBtn.disabled = true;
    processBtn.innerText = "Đang tải lên...";

    try {
        if (currentMode === 'file') {
            const fileInput = document.getElementById('file-input');
            if (fileInput.files.length === 0) {
                showToast('Vui lòng chọn file PDF/Doc trước!', { level: 'warn' });
                processBtn.disabled = false;
                processBtn.innerText = "Xử lý ngay";
                return;
            }
            const formData = new FormData();
            formData.append('file', fileInput.files[0]);
            const uploadRes = await fetch('/api/upload', { method: 'POST', body: formData });
            if (!uploadRes.ok) throw new Error("Upload thất bại.");
            const uploadData = await uploadRes.json();
            payload = { mode: 'file', value: uploadData.filename };
        } else {
            const urlInput = document.getElementById('url-input').value;
            if (!urlInput) {
                showToast('Vui lòng nhập URL!', { level: 'warn' });
                processBtn.disabled = false;
                processBtn.innerText = "Xử lý ngay";
                return;
            }
            payload = { mode: 'url', value: urlInput };
        }

        processBtn.innerText = "Đang kích hoạt...";
        const procRes = await fetch('/api/process', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const procData = await procRes.json();
        if (!procRes.ok) throw new Error(procData.error || "Lỗi khi kích hoạt.");

        showToast('Đã bắt đầu xử lý dữ liệu. Chat sẽ tạm khóa.');
        closeModal();
        checkStatus();
        loadFileList();

    } catch (e) {
        showToast('Lỗi: ' + e.message, { level: 'error', timeout: 6000 });
    } finally {
        processBtn.disabled = false;
        processBtn.innerText = "Xử lý ngay";
    }
}

async function checkStatus() {
    try {
        const res = await fetch('/api/status');
        const data = await res.json();
        
        if (data.is_processing) {
            isProcessing = true;
            statusIndicator.innerText = "● Processing...";
            statusIndicator.style.color = "#E67C00";
            statusIndicator.style.background = "#FFF3E0";
            userInput.disabled = true;
            sendBtn.disabled = true;
            userInput.placeholder = "Hệ thống đang index dữ liệu...";
        } else {
            if (isProcessing === true) {
                 loadFileList(); 
                 showToast("Xử lý hoàn tất! Bạn có thể chat ngay.", {level: 'success'});
            }

            isProcessing = false;
            statusIndicator.innerText = "● Ready";
            statusIndicator.style.color = "#004E9A";
            statusIndicator.style.background = "#EBF2FA";
            userInput.disabled = false;
            sendBtn.disabled = false;
            userInput.placeholder = "Gửi tin nhắn cho GraphRAG...";
        }
    } catch (e) {
        console.warn("Check status error", e);
    }
}

async function loadFileList(retryCount = 0) {
    try {
        const res = await fetch(`/api/files?t=${Date.now()}`);
        
        if (!res.ok) {
            if (retryCount < 5) { 
                fileListEl.innerHTML = `<li class="loading-text">⏳ Đang tải (${retryCount+1}/5)...</li>`;
                setTimeout(() => loadFileList(retryCount + 1), 2000); 
            } else {
                fileListEl.innerHTML = '<li style="color:red">❌ Không thể kết nối Database.</li>';
            }
            return;
        }

        const data = await res.json();
        fileListEl.innerHTML = '';
        
        if (data.files && data.files.length > 0) {
            data.files.forEach(file => {
                const li = document.createElement('li');
                
                const nameSpan = document.createElement('span');
                nameSpan.innerHTML = `📄 ${file}`;
                nameSpan.style.flex = "1";
                nameSpan.style.overflow = "hidden";
                nameSpan.style.textOverflow = "ellipsis";
                nameSpan.style.whiteSpace = "nowrap";
                nameSpan.title = file;

                const delBtn = document.createElement('button');
                delBtn.className = 'delete-file-btn';
                delBtn.innerHTML = '🗑️'; 
                delBtn.title = 'Xóa file này';
                delBtn.onclick = (e) => {
                    e.stopPropagation();
                    deleteFile(file);
                };

                li.appendChild(nameSpan);
                li.appendChild(delBtn);
                fileListEl.appendChild(li);
            });
        } else {
            fileListEl.innerHTML = '<li style="color:#999; font-style:italic;">Chưa có tài liệu.</li>';
        }
    } catch (e) {
        console.warn("Lỗi load file:", e);
    }
}

async function deleteFile(filename) {
    if (!confirm(`Bạn có chắc muốn xóa file "${filename}" và toàn bộ dữ liệu liên quan?`)) return;

    try {
        const encodedName = encodeURIComponent(filename);
        const res = await fetch(`/api/files/${encodedName}`, { method: 'DELETE' });
        
        if (res.ok) {
            showToast(`Đã xóa file: ${filename}`, { level: 'success' });
            loadFileList(); 
        } else {
            const err = await res.json();
            throw new Error(err.error || "Lỗi xóa file");
        }
    } catch (e) {
        showToast(`Xóa thất bại: ${e.message}`, { level: 'error' });
    }
}

async function clearSession() {
    if(!confirm("Bạn có chắc muốn xóa toàn bộ dữ liệu?")) return;
    try {
        await fetch('/api/reset_db', { method: 'POST' });
        localStorage.removeItem('graphrag_session_id');
        showToast('Dữ liệu đã được xóa. Reload trang...');
        setTimeout(() => location.reload(), 800);
    } catch (e) {
        showToast('Lỗi kết nối khi reset.', { level: 'error' });
    }
}

userInput.addEventListener('keypress', function (e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});
userInput.addEventListener('input', function() {
    this.style.height = 'auto';
    this.style.height = (this.scrollHeight) + 'px';
    if(this.value === '') this.style.height = 'auto';
});

async function sendMessage() {
    if (isProcessing) return;
    const text = userInput.value.trim();
    if (!text) return;

    addMessage(text, 'user');
    userInput.value = '';
    userInput.disabled = true;
    sendBtn.disabled = true;
    userInput.style.height = 'auto';

    const loadingId = addMessage('<span class="typing-dots">Đang suy nghĩ</span>', 'bot', true);

    try {
        const response = await fetch('/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question: text, session_id: sessionId })
        });
        if (!response.ok) throw new Error(`Server Error (${response.status})`);
        const data = await response.json();
        
        if (data.session_id) {
            sessionId = data.session_id;
            localStorage.setItem('graphrag_session_id', sessionId);
        }
        removeMessage(loadingId);
        addMessage(data.response, 'bot', false, data.context); 
    } catch (error) {
        removeMessage(loadingId);
        addMessage('Lỗi: ' + error.message, 'bot');
    } finally {
        userInput.disabled = false;
        sendBtn.disabled = false;
        userInput.focus();
    }
}

function removeMessage(id) {
    const el = document.getElementById(id);
    if (el) el.remove();
}

function addMessage(text, sender, isLoading = false, sources = []) {
    const div = document.createElement('div');
    div.id = 'msg-' + Date.now() + '-' + Math.floor(Math.random() * 10000);
    div.className = `message ${sender}-message ${isLoading ? 'loading' : ''}`;
    
    const contentHtml = isLoading ? text : marked.parse(text);
    div.innerHTML = `<div class="markdown-content">${contentHtml}</div>`;

    if (!isLoading && Array.isArray(sources) && sources.length > 0) {
        const validSources = sources
            .map(s => (typeof s === 'object' ? (s.text || s.nodeText || JSON.stringify(s)) : s))
            .slice(0, 3);

        if (validSources.length > 0) {
            const srcDiv = document.createElement('div');
            srcDiv.className = 'sources-container';
            srcDiv.innerHTML = `<div class="source-label">🔍 Nguồn tham khảo</div>`;
            validSources.forEach((txt, index) => {
                const card = document.createElement('div');
                card.className = 'source-card';
                card.innerHTML = `<div class="source-header">Trích dẫn #${index + 1}</div><div class="source-text" title="${txt}">${txt}</div>`;
                srcDiv.appendChild(card);
            });
            div.appendChild(srcDiv);
        }
    }
    chatBox.appendChild(div);
    requestAnimationFrame(() => {
        chatBox.scrollTo({ top: chatBox.scrollHeight, behavior: 'smooth' });
    });
    return div.id;
}

function usePrompt(text) {
    userInput.value = text;
    sendMessage();
}

function openGraphModal() {
    graphModal.style.display = 'block'; 
    
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;
    const modalWidth = viewportWidth * 0.9; 
    const modalHeight = viewportHeight * 0.85;

    const topPos = (viewportHeight - modalHeight) / 2;
    const leftPos = (viewportWidth - modalWidth) / 2;

    if (graphContent) {
        graphContent.style.top = topPos + "px";
        graphContent.style.left = leftPos + "px";
        graphContent.style.margin = "0"; 
    }

    setTimeout(() => {
        renderGraph();
    }, 100);
}

function closeGraphModal() {
    graphModal.style.display = 'none';
    const container = document.getElementById('3d-graph');
    if (container) container.innerHTML = ''; 
}

async function renderGraph(retryCount = 0) {
    const container = document.getElementById('3d-graph');
    const inputEl = document.getElementById('cypher-input'); 
    
    if (!container) return;
    
    if (container.style.display === 'none') container.style.display = 'block';

    if (container.clientHeight === 0) {
        container.style.height = "100%";
        container.style.flex = "1";
    }

    let { width, height } = container.getBoundingClientRect();
    
    if ((width === 0 || height === 0) && retryCount < 10) {
        setTimeout(() => renderGraph(retryCount + 1), 200); 
        return;
    }
    
    if (height === 0) height = window.innerHeight * 0.85 - 100;

    if (retryCount === 0) {
        container.innerHTML = '<div style="color:#aaa; text-align:center; padding-top:20%;">⏳ Đang tải dữ liệu...</div>';
    }

    try {
        const query = inputEl ? inputEl.value : "";
        const res = await fetch('/api/graph_viz', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query })
        });

        const contentType = res.headers.get("content-type");
        if (contentType && contentType.indexOf("application/json") === -1) {
            throw new Error("Server Error 500: Backend không trả về JSON.");
        }
        
        const data = await res.json();
        
        if (data.error) throw new Error(data.error);

        if (!data.nodes || data.nodes.length === 0) {
            container.innerHTML = `<div style="text-align:center; padding-top:20%; color:#ff6b6b;">
                <h3>📭 Không tìm thấy dữ liệu</h3>
                <p style="font-size:0.9rem; color:#888;">Hãy kiểm tra lại câu truy vấn Cypher hoặc upload thêm tài liệu.</p>
            </div>`;
            return;
        }
        
        container.innerHTML = '';

        function fitTextInCircleNew(ctx, text, maxWidth) {
            const words = text.split(' ');
            let lines = [];
            let currentLine = words[0];

            for (let i = 1; i < words.length; i++) {
                const word = words[i];
                const width = ctx.measureText(currentLine + " " + word).width;
                if (width < maxWidth) {
                    currentLine += " " + word;
                } else {
                    lines.push(currentLine);
                    currentLine = word;
                }
            }
            lines.push(currentLine);

            if (lines.length > 3) {
                let remaining = lines.slice(2).join(" "); 
                lines = lines.slice(0, 2); 
                lines.push(remaining); 
            }

            let lastIdx = lines.length - 1;
            let lastLine = lines[lastIdx];
            if (ctx.measureText(lastLine).width > maxWidth) {
                let chopped = "";
                for (let char of lastLine) {
                    if (ctx.measureText(chopped + char + "...").width < maxWidth) {
                        chopped += char;
                    } else {
                        break;
                    }
                }
                lines[lastIdx] = chopped + "...";
            }
            return lines;
        }

        const Graph = ForceGraph()
            (container)
            .width(width)
            .height(height)
            .graphData(data)
            .backgroundColor('#f5f5f5') 
            .nodeAutoColorBy('group')
            .nodeCanvasObject((node, ctx, globalScale) => {
                const label = node.name || node.id;
                const radius = 24; 
                node.r = radius;    

                ctx.beginPath();
                ctx.arc(node.x, node.y, radius, 0, 2 * Math.PI, false);
                ctx.fillStyle = node.color;
                ctx.fill();
                ctx.strokeStyle = '#fff'; 
                ctx.lineWidth = 1.5; 
                ctx.stroke();

                const baseFontSize = 9; 
                if (globalScale < 0.7) return; 

                ctx.font = `bold ${baseFontSize}px Sans-Serif`;
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillStyle = '#fff'; 

                const maxWidth = (radius * 2) - 4; 
                const lines = fitTextInCircleNew(ctx, label, maxWidth);
                const lineHeight = baseFontSize * 1.1;
                
                lines.forEach((line, i) => {
                    const yOffset = (i - (lines.length - 1) / 2) * lineHeight;
                    ctx.fillText(line, node.x, node.y + yOffset);
                });
            })
            
            .nodePointerAreaPaint((node, color, ctx) => {
                ctx.fillStyle = color;
                ctx.beginPath();
                ctx.arc(node.x, node.y, node.r, 0, 2 * Math.PI, false);
                ctx.fill();
            })
            
            .nodeLabel(node => `
                <div style="color:#333; padding:6px; background:white; border:1px solid #999; border-radius:4px; box-shadow: 2px 2px 5px rgba(0,0,0,0.2); z-index:1000;">
                    <div style="font-weight:bold; font-size:11px; color:#666; margin-bottom:2px; text-transform:uppercase;">${node.group}</div>
                    <div style="font-size:13px; font-weight:600;">${node.name}</div>
                </div>
            `)

            .linkColor(() => '#a0a0a0')
            .linkWidth(1.2)
            .linkDirectionalArrowLength(6) 
            .linkDirectionalArrowRelPos(link => {
                const nodeRadius = 24; 
                const arrowLength = 6; 
                const padding = 2;     

                const dx = link.target.x - link.source.x;
                const dy = link.target.y - link.source.y;
                const distance = Math.sqrt(dx * dx + dy * dy);

                if (distance === 0) return 0.5;
                const t = 1 - ((nodeRadius + arrowLength + padding) / distance);
                return Math.max(0, t);
            })
            
            .linkCanvasObjectMode(() => 'after')
            .linkCanvasObject((link, ctx) => {
                const start = link.source;
                const end = link.target;
                if (!link.type) return;

                const lenX = end.x - start.x;
                const lenY = end.y - start.y;
                
                let textAngle = Math.atan2(lenY, lenX);
                if (textAngle > Math.PI / 2) textAngle = -(Math.PI - textAngle);
                if (textAngle < -Math.PI / 2) textAngle = -(-Math.PI - textAngle);

                const label = link.type; 

                ctx.font = '3px Sans-Serif';
                ctx.save();
                ctx.translate((start.x + end.x) / 2, (start.y + end.y) / 2);
                ctx.rotate(textAngle);
                
                ctx.textAlign = 'center';
                ctx.textBaseline = 'bottom'; 
                
                const textWidth = ctx.measureText(label).width;
                ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
                ctx.fillRect(-textWidth / 2 - 1, -4, textWidth + 2, 4);
                
                ctx.fillStyle = '#555'; 
                ctx.fillText(label, 0, 0);
                
                ctx.restore();
            })

            .d3Force('charge', d3.forceManyBody().strength(-300)) 
            .d3Force('collide', d3.forceCollide(30)) 
            .d3Force('link', d3.forceLink().id(d => d.id).distance(100));

        setTimeout(() => {
            Graph.zoomToFit(400, 30);
        }, 1000);

    } catch (e) {
        console.error(e);
        container.innerHTML = `<div style="color:red; text-align:center; padding-top:20%;">Lỗi: ${e.message}</div>`;
    }
}

function dragElement(elmnt, handle) {
    let pos1 = 0, pos2 = 0, pos3 = 0, pos4 = 0;
    if (handle) handle.onmousedown = dragMouseDown;
    else elmnt.onmousedown = dragMouseDown;

    function dragMouseDown(e) {
        e = e || window.event;
        e.preventDefault();
        pos3 = e.clientX;
        pos4 = e.clientY;
        document.onmouseup = closeDragElement;
        document.onmousemove = elementDrag;
    }
    function elementDrag(e) {
        e = e || window.event;
        e.preventDefault();
        pos1 = pos3 - e.clientX;
        pos2 = pos4 - e.clientY;
        pos3 = e.clientX;
        pos4 = e.clientY;
        elmnt.style.top = (elmnt.offsetTop - pos2) + "px";
        elmnt.style.left = (elmnt.offsetLeft - pos1) + "px";
    }
    function closeDragElement() {
        document.onmouseup = null;
        document.onmousemove = null;
    }
}

function setupDragAndDrop() {
    const dropZone = document.querySelector('.upload-zone');
    const fileInput = document.getElementById('file-input');

    if (!dropZone || !fileInput) return;

    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, preventDefaults, false);
    });

    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.add('drag-over'), false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.remove('drag-over'), false);
    });

    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files.length > 0) {
            fileInput.files = files;
            showToast(`Đã chọn: ${files[0].name}`, { level: 'success' });
        }
    }, false);
}

async function renderGraph(retryCount = 0) {
    const container = document.getElementById('3d-graph');
    const inputEl = document.getElementById('cypher-input'); 
    
    if (!container) return;
    
    if (container.style.display === 'none') container.style.display = 'block';

    if (container.clientHeight === 0) {
        container.style.height = "100%";
        container.style.flex = "1";
    }

    let { width, height } = container.getBoundingClientRect();
    
    if ((width === 0 || height === 0) && retryCount < 10) {
        setTimeout(() => renderGraph(retryCount + 1), 200); 
        return;
    }
    
    if (height === 0) height = window.innerHeight * 0.85 - 100;

    if (retryCount === 0) {
        container.innerHTML = '<div style="color:#aaa; text-align:center; padding-top:20%;">⏳ Đang tải dữ liệu...</div>';
    }

    try {
        const query = inputEl ? inputEl.value : "";
        const res = await fetch('/api/graph_viz', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query })
        });

        const contentType = res.headers.get("content-type");
        if (contentType && contentType.indexOf("application/json") === -1) {
            throw new Error("Server Error 500: Backend không trả về JSON.");
        }
        
        const data = await res.json();
        
        if (data.error) throw new Error(data.error);

        // Check if we have graph data or just table data
        if (data.has_graph && data.nodes && data.nodes.length > 0) {
            // Render graph visualization
            container.innerHTML = '';
            renderGraphVisualization(container, data, width, height);
        } else if (data.raw_data && data.raw_data.length > 0) {
            // Render table
            container.innerHTML = '';
            renderTableVisualization(container, data.raw_data);
        } else {
            container.innerHTML = `<div style="text-align:center; padding-top:20%; color:#ff6b6b;">
                <h3>🔭 Không tìm thấy dữ liệu</h3>
                <p style="font-size:0.9rem; color:#888;">Hãy kiểm tra lại câu truy vấn Cypher hoặc upload thêm tài liệu.</p>
            </div>`;
        }

    } catch (e) {
        console.error(e);
        container.innerHTML = `<div style="color:red; text-align:center; padding-top:20%;">Lỗi: ${e.message}</div>`;
    }
}

function renderTableVisualization(container, rawData) {
    const wrapper = document.createElement('div');
    wrapper.className = 'table-visualization-wrapper';
    
    const header = document.createElement('div');
    header.className = 'table-viz-header';
    header.innerHTML = `
        <h3>📊 Kết quả truy vấn</h3>
        <span class="result-count">${rawData.length} rows</span>
    `;
    
    const tableContainer = document.createElement('div');
    tableContainer.className = 'table-container';
    
    if (rawData.length === 0) {
        tableContainer.innerHTML = '<p style="text-align:center; color:#999; padding:20px;">Không có dữ liệu</p>';
    } else {
        const table = document.createElement('table');
        table.className = 'data-table';
        
        // Get all unique keys from all rows
        const allKeys = new Set();
        rawData.forEach(row => {
            Object.keys(row).forEach(key => allKeys.add(key));
        });
        const columns = Array.from(allKeys);
        
        // Create header
        const thead = document.createElement('thead');
        const headerRow = document.createElement('tr');
        columns.forEach(col => {
            const th = document.createElement('th');
            th.textContent = col;
            headerRow.appendChild(th);
        });
        thead.appendChild(headerRow);
        table.appendChild(thead);
        
        // Create body
        const tbody = document.createElement('tbody');
        rawData.forEach((row, idx) => {
            const tr = document.createElement('tr');
            columns.forEach(col => {
                const td = document.createElement('td');
                const value = row[col];
                
                // Format the value
                if (value === null || value === undefined) {
                    td.innerHTML = '<span class="null-value">null</span>';
                } else if (typeof value === 'object') {
                    td.textContent = JSON.stringify(value);
                    td.title = JSON.stringify(value, null, 2);
                } else if (typeof value === 'string' && value.length > 100) {
                    td.textContent = value.substring(0, 100) + '...';
                    td.title = value;
                } else {
                    td.textContent = String(value);
                }
                
                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        
        tableContainer.appendChild(table);
    }
    
    wrapper.appendChild(header);
    wrapper.appendChild(tableContainer);
    container.appendChild(wrapper);
}

function renderGraphVisualization(container, data, width, height) {
    function fitTextInCircleNew(ctx, text, maxWidth) {
        const words = text.split(' ');
        let lines = [];
        let currentLine = words[0];

        for (let i = 1; i < words.length; i++) {
            const word = words[i];
            const width = ctx.measureText(currentLine + " " + word).width;
            if (width < maxWidth) {
                currentLine += " " + word;
            } else {
                lines.push(currentLine);
                currentLine = word;
            }
        }
        lines.push(currentLine);

        if (lines.length > 3) {
            let remaining = lines.slice(2).join(" "); 
            lines = lines.slice(0, 2); 
            lines.push(remaining); 
        }

        let lastIdx = lines.length - 1;
        let lastLine = lines[lastIdx];
        if (ctx.measureText(lastLine).width > maxWidth) {
            let chopped = "";
            for (let char of lastLine) {
                if (ctx.measureText(chopped + char + "...").width < maxWidth) {
                    chopped += char;
                } else {
                    break;
                }
            }
            lines[lastIdx] = chopped + "...";
        }
        return lines;
    }

    const Graph = ForceGraph()
        (container)
        .width(width)
        .height(height)
        .graphData(data)
        .backgroundColor('#f5f5f5') 
        .nodeAutoColorBy('group')
        .nodeCanvasObject((node, ctx, globalScale) => {
            const label = node.name || node.id;
            const radius = 24; 
            node.r = radius;    

            ctx.beginPath();
            ctx.arc(node.x, node.y, radius, 0, 2 * Math.PI, false);
            ctx.fillStyle = node.color;
            ctx.fill();
            ctx.strokeStyle = '#fff'; 
            ctx.lineWidth = 1.5; 
            ctx.stroke();

            const baseFontSize = 9; 
            if (globalScale < 0.7) return; 

            ctx.font = `bold ${baseFontSize}px Sans-Serif`;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillStyle = '#fff'; 

            const maxWidth = (radius * 2) - 4; 
            const lines = fitTextInCircleNew(ctx, label, maxWidth);
            const lineHeight = baseFontSize * 1.1;
            
            lines.forEach((line, i) => {
                const yOffset = (i - (lines.length - 1) / 2) * lineHeight;
                ctx.fillText(line, node.x, node.y + yOffset);
            });
        })
        
        .nodePointerAreaPaint((node, color, ctx) => {
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.arc(node.x, node.y, node.r, 0, 2 * Math.PI, false);
            ctx.fill();
        })
        
        .nodeLabel(node => `
            <div style="color:#333; padding:6px; background:white; border:1px solid #999; border-radius:4px; box-shadow: 2px 2px 5px rgba(0,0,0,0.2); z-index:1000;">
                <div style="font-weight:bold; font-size:11px; color:#666; margin-bottom:2px; text-transform:uppercase;">${node.group}</div>
                <div style="font-size:13px; font-weight:600;">${node.name}</div>
            </div>
        `)

        .linkColor(() => '#a0a0a0')
        .linkWidth(1.2)
        .linkDirectionalArrowLength(6) 
        .linkDirectionalArrowRelPos(link => {
            const nodeRadius = 24; 
            const arrowLength = 6; 
            const padding = 2;     

            const dx = link.target.x - link.source.x;
            const dy = link.target.y - link.source.y;
            const distance = Math.sqrt(dx * dx + dy * dy);

            if (distance === 0) return 0.5;
            const t = 1 - ((nodeRadius + arrowLength + padding) / distance);
            return Math.max(0, t);
        })
        
        .linkCanvasObjectMode(() => 'after')
        .linkCanvasObject((link, ctx) => {
            const start = link.source;
            const end = link.target;
            if (!link.type) return;

            const lenX = end.x - start.x;
            const lenY = end.y - start.y;
            
            let textAngle = Math.atan2(lenY, lenX);
            if (textAngle > Math.PI / 2) textAngle = -(Math.PI - textAngle);
            if (textAngle < -Math.PI / 2) textAngle = -(-Math.PI - textAngle);

            const label = link.type; 

            ctx.font = '3px Sans-Serif';
            ctx.save();
            ctx.translate((start.x + end.x) / 2, (start.y + end.y) / 2);
            ctx.rotate(textAngle);
            
            ctx.textAlign = 'center';
            ctx.textBaseline = 'bottom'; 
            
            const textWidth = ctx.measureText(label).width;
            ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
            ctx.fillRect(-textWidth / 2 - 1, -4, textWidth + 2, 4);
            
            ctx.fillStyle = '#555'; 
            ctx.fillText(label, 0, 0);
            
            ctx.restore();
        })

        .d3Force('charge', d3.forceManyBody().strength(-300)) 
        .d3Force('collide', d3.forceCollide(30)) 
        .d3Force('link', d3.forceLink().id(d => d.id).distance(100));

    setTimeout(() => {
        Graph.zoomToFit(400, 30);
    }, 1000);
}