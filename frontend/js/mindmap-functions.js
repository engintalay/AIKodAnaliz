// ============================================
// GELIS45: Mind Map (kod yapısı + kavram haritası)
// ============================================

let mindmapCy = null;
let mindmapMode = 'structure';
let mindmapProjectId = null;
let mindmapData = null;
let mindmapLoading = false;
let mindmapIncludeFunctions = false;
let mindmapAllNodes = [];
let mindmapAllEdges = [];
let mindmapExpanded = new Set();
let mindmapRootId = null;

const MINDMAP_NODE_COLORS = {
    project: '#2c3e50',
    package: '#8e44ad',
    file: '#2980b9',
    class: '#e67e22',
    function: '#27ae60',
    more: '#95a5a6',
    concept: '#c0392b'
};

function initMindMap() {
    if (!currentProjectId) return;
    // Proje değiştiyse eski grafiği bırak.
    if (mindmapProjectId !== currentProjectId) {
        mindmapProjectId = currentProjectId;
        mindmapData = null;
        if (mindmapCy) {
            mindmapCy.destroy();
            mindmapCy = null;
        }
    }
    if (!mindmapData) {
        loadMindMap(mindmapMode);
    } else {
        // Sekmeye dönüldüğünde boyut değişmiş olabilir.
        setTimeout(() => { if (mindmapCy) mindmapCy.resize(); }, 50);
    }
}

function setMindMapMode(mode) {
    if (mode !== 'structure' && mode !== 'concepts') return;
    if (mindmapMode === mode && mindmapData) return;
    mindmapMode = mode;
    document.querySelectorAll('.mindmap-mode-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.mode === mode);
    });
    // Fonksiyon anahtarı yalnızca yapı modunda anlamlı.
    const toggle = document.getElementById('mindmapShowFunctions');
    if (toggle) toggle.disabled = (mode !== 'structure');
    loadMindMap(mode);
}

function toggleMindMapFunctions(checked) {
    mindmapIncludeFunctions = !!checked;
    if (mindmapMode === 'structure') {
        loadMindMap('structure');
    }
}

function setMindMapStatus(text, isError) {
    const el = document.getElementById('mindmapStatus');
    if (!el) return;
    el.textContent = text || '';
    el.style.color = isError ? '#c0392b' : '#555';
    el.style.display = text ? 'block' : 'none';
}

async function loadMindMap(mode) {
    const container = document.getElementById('mindmapContainer');
    if (!container || !currentProjectId || mindmapLoading) return;

    mindmapLoading = true;
    setMindMapStatus('Mind map yükleniyor…');
    try {
        if (typeof cytoscape === 'undefined') {
            await new Promise(resolve => {
                const check = setInterval(() => {
                    if (typeof cytoscape !== 'undefined') {
                        clearInterval(check);
                        resolve();
                    }
                }, 100);
                setTimeout(() => clearInterval(check), 5000);
            });
        }

        const params = new URLSearchParams({ mode });
        if (mode === 'structure' && mindmapIncludeFunctions) {
            params.set('include_functions', '1');
        }
        const response = await fetch(`${API_URL}/mindmap/project/${currentProjectId}/?${params.toString()}`);
        if (!response.ok) {
            let detail = `HTTP ${response.status}`;
            try {
                const err = await response.json();
                if (err && err.error) detail = err.error;
            } catch (e) { /* yanıt JSON değil */ }
            throw new Error(detail);
        }

        const data = await response.json();
        mindmapData = data;
        renderMindMap(data);
    } catch (error) {
        console.error('Mind map yükleme hatası:', error);
        setMindMapStatus('Mind map yüklenemedi: ' + error.message, true);
    } finally {
        mindmapLoading = false;
    }
}

function renderMindMap(data) {
    const container = document.getElementById('mindmapContainer');
    if (!container) return;

    mindmapRootId = `project:${currentProjectId}`;
    mindmapAllNodes = (data.nodes || []).map(node => ({
        id: String(node.id),
        label: node.label || '',
        type: node.type || 'function',
        parent: node.parent ? String(node.parent) : null,
        functionId: node.meta && node.meta.function_id != null ? node.meta.function_id : null,
        summary: (node.meta && node.meta.summary) || '',
        isEntry: !!(node.meta && node.meta.is_entry)
    }));
    const nodeIds = new Set(mindmapAllNodes.map(n => n.id));
    mindmapAllEdges = (data.edges || [])
        .filter(edge => nodeIds.has(String(edge.source)) && nodeIds.has(String(edge.target)))
        .map(edge => ({ source: String(edge.source), target: String(edge.target) }));

    // Başlangıçta yalnızca kök ve ilk kırılım görünür; düğüme tıklayınca açılır.
    mindmapExpanded = new Set([mindmapRootId]);
    drawMindMap();
    updateMindMapStatus(data);
}

function mindmapChildrenMap() {
    const map = new Map();
    mindmapAllNodes.forEach(node => {
        if (!node.parent) return;
        if (!map.has(node.parent)) map.set(node.parent, []);
        map.get(node.parent).push(node.id);
    });
    return map;
}

function mindmapVisibleIds(children) {
    const visible = new Set();
    const queue = [mindmapRootId];
    while (queue.length) {
        const id = queue.shift();
        if (!id || visible.has(id)) continue;
        visible.add(id);
        if (mindmapExpanded.has(id)) {
            (children.get(id) || []).forEach(child => queue.push(child));
        }
    }
    return visible;
}

function computeRadialPositions(children, depthOf, maxDepth, container) {
    const positions = new Map();
    if (!mindmapRootId || !maxDepth) {
        positions.set(mindmapRootId, { x: 0, y: 0 });
        return positions;
    }

    const width = Math.max(600, container.clientWidth || 1200);
    const height = Math.max(400, container.clientHeight || 600);
    const rxMax = width / 2 - 130;
    const ryMax = height / 2 - 70;

    // Her düğüm, ebeveyninin açı dilimini alt düğümlerine böler.
    // Böylece aynı dalın düğümleri birbirine yakın kalır.
    const place = (id, start, end) => {
        const depth = depthOf.get(id) || 0;
        const middle = (start + end) / 2;
        if (depth === 0) {
            positions.set(id, { x: 0, y: 0 });
        } else {
            const ratio = depth / maxDepth;
            positions.set(id, {
                x: Math.cos(middle) * rxMax * ratio,
                y: Math.sin(middle) * ryMax * ratio
            });
        }

        const childIds = children.get(id) || [];
        if (!childIds.length) return;
        const step = (end - start) / childIds.length;
        childIds.forEach((childId, index) => {
            place(childId, start + step * index, start + step * (index + 1));
        });
    };

    place(mindmapRootId, 0, Math.PI * 2);
    return positions;
}

function drawMindMap() {
    const container = document.getElementById('mindmapContainer');
    if (!container) return;

    if (mindmapCy) {
        mindmapCy.destroy();
        mindmapCy = null;
    }

    const children = mindmapChildrenMap();
    const visible = mindmapVisibleIds(children);
    const nodes = mindmapAllNodes
        .filter(node => visible.has(node.id))
        .map(node => {
            const childCount = (children.get(node.id) || []).length;
            return {
                data: {
                    id: node.id,
                    label: node.label,
                    type: node.type,
                    functionId: node.functionId,
                    summary: node.summary,
                    isEntry: node.isEntry,
                    hasChildren: childCount > 0,
                    expanded: mindmapExpanded.has(node.id),
                    childCount: childCount
                },
                classes: [
                    node.type,
                    node.isEntry ? 'entry' : '',
                    childCount > 0 && !mindmapExpanded.has(node.id) ? 'collapsed' : ''
                ].filter(Boolean).join(' ')
            };
        });

    const visibleIds = new Set(nodes.map(n => n.data.id));
    const edges = mindmapAllEdges
        .filter(edge => visibleIds.has(edge.source) && visibleIds.has(edge.target))
        .map(edge => ({ data: { source: edge.source, target: edge.target } }));

    // Radyal (elips) yerleşim: kök merkezde, her derinlik kendi elips
    // halkasında. Konteyner geniş-kısa olduğu için elips kullanılıyor;
    // böylece düğümler okunaklı boyutta kalıyor.
    const depthOf = new Map([[mindmapRootId, 0]]);
    const depthQueue = [mindmapRootId];
    while (depthQueue.length) {
        const id = depthQueue.shift();
        const depth = depthOf.get(id);
        (children.get(id) || []).forEach(child => {
            if (!depthOf.has(child)) {
                depthOf.set(child, depth + 1);
                depthQueue.push(child);
            }
        });
    }
    let maxDepth = 0;
    depthOf.forEach(value => { if (value > maxDepth) maxDepth = value; });

    const positions = computeRadialPositions(children, depthOf, maxDepth, container);
    const layout = {
        name: 'preset',
        positions: node => positions.get(node.id()) || { x: 0, y: 0 },
        fit: true,
        padding: 20,
        animate: false
    };

    mindmapCy = cytoscape({
        container: container,
        elements: [...nodes, ...edges],
        style: [
            {
                selector: 'node',
                style: {
                    'content': 'data(label)',
                    'text-valign': 'center',
                    'text-halign': 'center',
                    'text-wrap': 'wrap',
                    'text-max-width': '80px',
                    'font-size': '10px',
                    'color': '#fff',
                    'background-color': '#27ae60',
                    'padding': '8px',
                    'border-width': '2px',
                    'border-color': '#2c3e50',
                    'width': 'label',
                    'height': 'label',
                    'min-width': '40px',
                    'min-height': '28px'
                }
            },
            {
                selector: 'node.project',
                style: {
                    'background-color': MINDMAP_NODE_COLORS.project,
                    'font-size': '14px',
                    'font-weight': 'bold',
                    'padding': '14px'
                }
            },
            {
                selector: 'node.package',
                style: { 'background-color': MINDMAP_NODE_COLORS.package, 'font-size': '12px' }
            },
            {
                selector: 'node.file',
                style: { 'background-color': MINDMAP_NODE_COLORS.file }
            },
            {
                selector: 'node.class',
                style: { 'background-color': MINDMAP_NODE_COLORS.class }
            },
            {
                selector: 'node.function',
                style: { 'background-color': MINDMAP_NODE_COLORS.function }
            },
            {
                selector: 'node.more',
                style: {
                    'background-color': MINDMAP_NODE_COLORS.more,
                    'border-style': 'dashed',
                    'font-style': 'italic'
                }
            },
            {
                selector: 'node.concept',
                style: {
                    'background-color': MINDMAP_NODE_COLORS.concept,
                    'font-size': '12px',
                    'font-weight': 'bold',
                    'padding': '12px'
                }
            },
            {
                selector: 'node.entry',
                style: { 'border-color': '#f1c40f', 'border-width': '4px' }
            },
            {
                selector: 'node.collapsed',
                style: { 'border-style': 'dashed', 'border-width': '3px' }
            },
            {
                selector: 'edge',
                style: {
                    'line-color': '#bdc3c7',
                    'target-arrow-color': '#bdc3c7',
                    'target-arrow-shape': 'triangle',
                    'curve-style': 'bezier',
                    'width': 1.5,
                    'arrow-scale': 0.8
                }
            },
            {
                selector: 'node.dimmed',
                style: { 'opacity': 0.2 }
            },
            {
                selector: 'edge.dimmed',
                style: { 'opacity': 0.1 }
            },
            {
                selector: 'node.highlighted',
                style: { 'border-color': '#f39c12', 'border-width': '4px' }
            },
            {
                selector: 'node:selected',
                style: { 'border-color': '#f39c12', 'border-width': '4px' }
            }
        ],
        layout: layout,
        wheelSensitivity: 0.2
    });

    mindmapCy.on('tap', 'node', function (evt) {
        const node = evt.target;
        const id = node.id();
        const type = node.data('type');
        // Fonksiyon düğümü mevcut detay modalını açar.
        if (type === 'function') {
            const functionId = node.data('functionId');
            if (functionId != null && typeof showFunctionDetails === 'function') {
                showFunctionDetails(functionId);
            }
            return;
        }
        // Diğer düğümler alt kırılımı açar/kapatır.
        if (node.data('hasChildren')) {
            if (mindmapExpanded.has(id)) {
                mindmapExpanded.delete(id);
            } else {
                mindmapExpanded.add(id);
            }
            drawMindMap();
        }
    });

    setTimeout(() => {
        if (!mindmapCy) return;
        mindmapCy.resize();
        mindmapCy.fit(undefined, 40);
    }, 60);
}

function updateMindMapStatus(data) {
    const stats = data.stats || {};
    let statusText = '';
    if (data.mode === 'concepts') {
        statusText = `${stats.concepts || 0} kavram, ${stats.functions_with_summary || 0} özetli fonksiyon`;
        if (data.message) statusText = data.message;
    } else {
        statusText = `${stats.packages || 0} paket, ${stats.files || 0} dosya, ` +
            `${stats.classes || 0} sınıf`;
        if (data.include_functions) {
            statusText += `, ${stats.shown_functions || 0}/${stats.functions || 0} fonksiyon`;
        } else {
            statusText += `, ${stats.functions || 0} fonksiyon gizli`;
        }
    }
    if (data.truncated) statusText += ' (görünüm sınırlandı)';
    statusText += ' · Alt kırılım için düğüme tıklayın';
    setMindMapStatus(statusText);
}

function expandAllMindMap() {
    if (!mindmapAllNodes.length) return;
    mindmapExpanded = new Set(mindmapAllNodes.map(n => n.id));
    drawMindMap();
}

function collapseAllMindMap() {
    mindmapExpanded = new Set([mindmapRootId]);
    drawMindMap();
}

function searchMindMap(query) {
    if (!mindmapAllNodes.length) return;
    const term = (query || '').trim().toLowerCase();
    if (!term) {
        if (mindmapCy) mindmapCy.elements().removeClass('dimmed highlighted');
        return;
    }

    const matches = mindmapAllNodes.filter(node => {
        const label = (node.label || '').toLowerCase();
        const summary = (node.summary || '').toLowerCase();
        return label.includes(term) || summary.includes(term);
    });
    if (matches.length === 0) {
        setMindMapStatus(`Eşleşme yok: ${query}`);
        return;
    }

    // Eşleşen düğümlerin atalarını aç ki sonuç görünür olsun.
    const parentOf = new Map(mindmapAllNodes.map(node => [node.id, node.parent]));
    matches.forEach(match => {
        let parent = match.parent;
        while (parent) {
            mindmapExpanded.add(parent);
            parent = parentOf.get(parent);
        }
    });
    drawMindMap();

    const matchIds = new Set(matches.map(match => match.id));
    const cyMatches = mindmapCy.nodes().filter(node => matchIds.has(node.id()));
    mindmapCy.elements().addClass('dimmed');
    cyMatches.removeClass('dimmed').addClass('highlighted');
    cyMatches.ancestors().removeClass('dimmed');
    cyMatches.connectedEdges().removeClass('dimmed');
    mindmapCy.fit(cyMatches, 80);
    setMindMapStatus(`${matches.length} eşleşme: ${query}`);
}

function zoomMindMap(factor) {
    if (!mindmapCy) return;
    mindmapCy.zoom({
        level: mindmapCy.zoom() * factor,
        renderedPosition: {
            x: mindmapCy.width() / 2,
            y: mindmapCy.height() / 2
        }
    });
}

function fitMindMap() {
    if (mindmapCy) mindmapCy.fit(undefined, 30);
}

function exportMindMap() {
    if (!mindmapCy) return;
    try {
        const png = mindmapCy.png({ full: true, scale: 2, bg: '#ffffff' });
        const a = document.createElement('a');
        a.href = png;
        a.download = `mindmap_${mindmapMode}_${currentProjectId}.png`;
        a.click();
    } catch (error) {
        console.error('Mind map PNG dışa aktarma hatası:', error);
        setMindMapStatus('PNG dışa aktarılamadı: ' + error.message, true);
    }
}
