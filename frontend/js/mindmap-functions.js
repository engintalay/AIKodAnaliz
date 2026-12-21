// ============================================
// GELIS45: Mind Map (akış + ilişki odaklı)
//   services | flow | technology | modules | concepts
// ============================================

let mindmapCy = null;
let mindmapMode = 'services';
let mindmapProjectId = null;
let mindmapData = null;
let mindmapLoading = false;
let mindmapAllNodes = [];
let mindmapAllEdges = [];
let mindmapExpanded = new Set();
let mindmapRootId = null;
let mindmapSearchTerm = '';

const MINDMAP_MODES = ['services', 'flow', 'technology', 'modules', 'concepts'];
const MINDMAP_GRAPH_MODES = new Set(['flow', 'modules']);

const MINDMAP_NODE_COLORS = {
    project: '#2c3e50',
    service: '#935116',
    category: '#16a085',
    technology: '#8e44ad',
    package: '#7f8c8d',
    file: '#2980b9',
    module: '#d35400',
    function: '#27ae60',
    entry: '#f39c12',
    external: '#95a5a6',
    concept: '#c0392b'
};

function initMindMap() {
    if (!currentProjectId) return;
    if (mindmapProjectId !== currentProjectId) {
        mindmapProjectId = currentProjectId;
        mindmapData = null;
        mindmapSearchTerm = '';
        const search = document.getElementById('mindmapSearch');
        if (search) search.value = '';
        destroyMindMap();
    }
    applyMindMapModeUI(mindmapMode);
    if (!mindmapData) {
        loadMindMap(mindmapMode);
    } else {
        setTimeout(() => {
            if (mindmapCy) {
                mindmapCy.resize();
                forceEdgeRepaint();
            }
        }, 50);
    }
}

// Bu Cytoscape kurulumunda kenarlar ilk resize()/fit() sonrası yeniden
// boyanmıyor (düğümler çiziliyor, kenarlar kayboluyordu). Kenarları çıkarıp
// yeniden eklemek boyamayı tetikliyor; resize sonrasında çağrılmalı.
// Tarayıcıda taze yükleme dahil doğrulandı.
function forceEdgeRepaint() {
    if (!mindmapCy || !mindmapCy.edges().length) return;
    const edgeJsons = mindmapCy.edges().jsons();
    mindmapCy.remove(mindmapCy.edges());
    mindmapCy.add(edgeJsons);
}

function destroyMindMap() {
    if (mindmapCy) {
        mindmapCy.destroy();
        mindmapCy = null;
    }
}

function applyMindMapModeUI(mode) {
    document.querySelectorAll('.mindmap-mode-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.mode === mode);
    });
    document.querySelectorAll('.mindmap-tree-only').forEach(el => {
        el.style.display = MINDMAP_GRAPH_MODES.has(mode) ? 'none' : '';
    });
}

function setMindMapMode(mode) {
    if (!MINDMAP_MODES.includes(mode)) return;
    if (mindmapMode === mode && mindmapData) return;
    mindmapMode = mode;
    mindmapSearchTerm = '';
    const search = document.getElementById('mindmapSearch');
    if (search) search.value = '';
    applyMindMapModeUI(mode);
    loadMindMap(mode);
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

        const response = await fetch(
            `${API_URL}/mindmap/project/${currentProjectId}/?mode=${encodeURIComponent(mode)}`
        );
        if (!response.ok) {
            let detail = `HTTP ${response.status}`;
            try {
                const err = await response.json();
                if (err && err.error) detail = err.error;
            } catch (e) { /* yanıt JSON değil */ }
            throw new Error(detail);
        }

        mindmapData = await response.json();
        renderMindMap(mindmapData);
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
        isEntry: !!(node.meta && node.meta.is_entry),
        isCenter: !!(node.meta && node.meta.is_center),
        isMainPath: !!(node.meta && node.meta.is_main_path),
        isServiceEntry: !!(node.meta && node.meta.is_service_entry),
        depth: node.meta && typeof node.meta.depth === 'number' ? node.meta.depth : 0,
        meta: node.meta || {}
    }));
    const nodeIds = new Set(mindmapAllNodes.map(node => node.id));
    mindmapAllEdges = (data.edges || [])
        .filter(edge => nodeIds.has(String(edge.source)) && nodeIds.has(String(edge.target)))
        .map(edge => ({
            source: String(edge.source),
            target: String(edge.target),
            type: edge.type || 'call',
            label: edge.label || '',
            main: !!edge.main
        }));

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
    if (MINDMAP_GRAPH_MODES.has(mindmapMode)) {
        return new Set(mindmapAllNodes.map(node => node.id));
    }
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

// Graf modlarında deterministik halka yerleşimi: merkez düğüm ortada,
// komşuları iç halkada, daha uzaklar dış halkada. `cose` her açılışta
// rastgele yerleştiği için kaldırıldı; aynı veri her seferinde aynı resim.
function computeGraphPositions(nodes, edges) {
    const positions = new Map();
    if (!nodes.length) return positions;

    const adjacency = new Map(nodes.map(node => [node.data.id, new Set()]));
    edges.forEach(edge => {
        if (adjacency.has(edge.data.source) && adjacency.has(edge.data.target)) {
            adjacency.get(edge.data.source).add(edge.data.target);
            adjacency.get(edge.data.target).add(edge.data.source);
        }
    });
    nodes.forEach(node => { node.data.degree = adjacency.get(node.data.id).size; });

    let center = nodes.find(node => (node.classes || '').includes('center'))
        || nodes.find(node => node.data.id === mindmapRootId)
        || nodes.slice().sort((a, b) => b.data.degree - a.data.degree
            || a.data.label.localeCompare(b.data.label, 'tr'))[0];

    const distance = new Map([[center.data.id, 0]]);
    const queue = [center.data.id];
    while (queue.length) {
        const id = queue.shift();
        adjacency.get(id).forEach(next => {
            if (!distance.has(next)) {
                distance.set(next, distance.get(id) + 1);
                queue.push(next);
            }
        });
    }
    const maxDistance = Math.max(0, ...distance.values());
    nodes.forEach(node => {
        if (!distance.has(node.data.id)) distance.set(node.data.id, maxDistance + 1);
    });

    const typeRank = { entry: 0, function: 1, file: 2, module: 3, external: 4 };
    const rings = new Map();
    nodes.forEach(node => {
        const d = distance.get(node.data.id);
        if (!rings.has(d)) rings.set(d, []);
        rings.get(d).push(node);
    });

    positions.set(center.data.id, { x: 0, y: 0 });
    let prevRadius = 0;
    [...rings.keys()].sort((a, b) => a - b).forEach(d => {
        if (d === 0) return;
        const ring = rings.get(d).slice().sort((a, b) => {
            const rank = typeRank[a.data.type] ?? 5;
            const rankB = typeRank[b.data.type] ?? 5;
            return rank - rankB || a.data.label.localeCompare(b.data.label, 'tr');
        });
        const radius = Math.max(prevRadius + 240, (ring.length * 150) / (Math.PI * 2));
        prevRadius = radius;
        ring.forEach((node, index) => {
            const angle = -Math.PI / 2 + (index * 2 * Math.PI) / ring.length;
            positions.set(node.data.id, {
                x: Math.cos(angle) * radius,
                // Konteyner geniş-yatay olduğu için halka eliptik sıkıştırılır;
                // aksi halde alt düğümler görünüm dışına taşıyordu.
                y: Math.sin(angle) * radius * 0.62
            });
        });
    });
    return positions;
}

// Akış yerleşimi: x = çağrı derinliği (soldan sağa yürütme yönü),
// aynı katmandakiler dikeyde ortalanır; ana yol düğümü her katmanda üstte.
function computeFlowPositions(nodes) {
    const positions = new Map();
    const byDepth = new Map();
    nodes.forEach(node => {
        const depth = node.data.depth || 0;
        if (!byDepth.has(depth)) byDepth.set(depth, []);
        byDepth.get(depth).push(node);
    });
    byDepth.forEach((column, depth) => {
        column.sort((a, b) => {
            const mainA = a.data.isMainPath ? 0 : 1;
            const mainB = b.data.isMainPath ? 0 : 1;
            return mainA - mainB || a.data.fullLabel.localeCompare(b.data.fullLabel, 'tr');
        });
        column.forEach((node, index) => {
            positions.set(node.data.id, {
                x: depth * 340,
                y: (index - (column.length - 1) / 2) * 115
            });
        });
    });
    return positions;
}

function mindmapStyle() {
    const typeColor = type => MINDMAP_NODE_COLORS[type] || MINDMAP_NODE_COLORS.function;
    return [
        {
            selector: 'node',
            style: {
                'content': 'data(label)',
                'text-valign': 'center',
                'text-halign': 'center',
                'text-wrap': 'wrap',
                'text-max-width': '130px',
                'font-size': '11px',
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
        ...Object.keys(MINDMAP_NODE_COLORS).map(type => ({
            selector: `node.${type}`,
            style: {
                'background-color': typeColor(type),
                ...(type === 'project' ? { 'font-size': '14px', 'font-weight': 'bold', 'padding': '14px' } : {}),
                ...(type === 'category' || type === 'technology' || type === 'service' ? { 'font-size': '12px', 'font-weight': 'bold' } : {})
            }
        })),
        {
            selector: 'node.center',
            style: { 'border-color': '#f1c40f', 'border-width': '5px' }
        },
        {
            selector: 'node.mainpath',
            style: { 'border-color': '#f1c40f', 'border-width': '5px' }
        },
        {
            selector: 'node.serviceentry',
            style: { 'border-color': '#8e44ad', 'border-width': '5px' }
        },
        {
            selector: 'node.collapsed',
            style: { 'border-style': 'dashed', 'border-width': '3px' }
        },
        {
            selector: 'edge',
            style: {
                'line-color': '#7d8a96',
                'target-arrow-color': '#7d8a96',
                'target-arrow-shape': 'triangle',
                'curve-style': 'bezier',
                'width': 2.5,
                'arrow-scale': 1.1
            }
        },
        {
            selector: 'edge.import',
            style: { 'line-color': '#2471a3', 'target-arrow-color': '#2471a3', 'line-style': 'dashed', 'width': 2.5 }
        },
        {
            selector: 'edge.contains',
            style: { 'line-color': '#aab7b8', 'target-arrow-color': '#aab7b8', 'line-style': 'dotted', 'width': 2 }
        },
        {
            selector: 'edge.related',
            style: { 'line-color': '#c0392b', 'target-arrow-color': '#c0392b', 'width': 2.5 }
        },
        {
            selector: 'edge.evidence',
            style: { 'line-color': '#8e44ad', 'target-arrow-color': '#8e44ad', 'width': 2.5 }
        },
        {
            selector: 'edge.main',
            style: { 'line-color': '#c0392b', 'target-arrow-color': '#c0392b', 'width': 4 }
        },
        { selector: 'node.dimmed', style: { 'opacity': 0.2 } },
        { selector: 'edge.dimmed', style: { 'opacity': 0.1 } },
        { selector: 'node.highlighted', style: { 'border-color': '#f39c12', 'border-width': '4px' } },
        { selector: 'node:selected', style: { 'border-color': '#f39c12', 'border-width': '4px' } }
    ];
}

function drawMindMap() {
    const container = document.getElementById('mindmapContainer');
    if (!container) return;

    destroyMindMap();
    const children = mindmapChildrenMap();
    const visible = mindmapVisibleIds(children);
    const isGraph = MINDMAP_GRAPH_MODES.has(mindmapMode);

    const nodes = mindmapAllNodes
        .filter(node => visible.has(node.id))
        .map(node => {
            const childCount = (children.get(node.id) || []).length;
            const classes = [
                node.type,
                node.isCenter ? 'center' : '',
                node.isMainPath ? 'mainpath' : '',
                node.isServiceEntry ? 'serviceentry' : '',
                !isGraph && childCount > 0 && !mindmapExpanded.has(node.id) ? 'collapsed' : ''
            ].filter(Boolean).join(' ');
            return {
                data: {
                    id: node.id,
                    label: node.label.length > 32 ? node.label.slice(0, 31) + '…' : node.label,
                    fullLabel: node.label,
                    type: node.type,
                    functionId: node.functionId,
                    summary: node.summary,
                    isEntry: node.isEntry,
                    isMainPath: node.isMainPath,
                    depth: node.depth,
                    hasChildren: childCount > 0
                },
                classes: classes
            };
        });

    const visibleIds = new Set(nodes.map(node => node.data.id));
    const edges = mindmapAllEdges
        .filter(edge => visibleIds.has(edge.source) && visibleIds.has(edge.target))
        .map(edge => ({
            data: {
                source: edge.source,
                target: edge.target,
                type: edge.type,
                label: edge.label
            },
            classes: edge.type + (edge.main ? ' main' : '')
        }));

    let layout;
    if (isGraph) {
        const positions = mindmapMode === 'flow'
            ? computeFlowPositions(nodes)
            : computeGraphPositions(nodes, edges);
        layout = {
            name: 'preset',
            positions: node => positions.get(node.id()) || { x: 0, y: 0 },
            fit: true,
            padding: 30,
            animate: false
        };
    } else {
        const depthOf = new Map([[mindmapRootId, 0]]);
        const queue = [mindmapRootId];
        while (queue.length) {
            const id = queue.shift();
            const depth = depthOf.get(id);
            (children.get(id) || []).forEach(child => {
                if (!depthOf.has(child)) {
                    depthOf.set(child, depth + 1);
                    queue.push(child);
                }
            });
        }
        let maxDepth = 0;
        depthOf.forEach(value => { if (value > maxDepth) maxDepth = value; });
        const positions = computeRadialPositions(children, depthOf, maxDepth, container);
        layout = {
            name: 'preset',
            positions: node => positions.get(node.id()) || { x: 0, y: 0 },
            fit: true,
            padding: 20,
            animate: false
        };
    }

    mindmapCy = cytoscape({
        container: container,
        elements: [...nodes, ...edges],
        style: mindmapStyle(),
        layout: layout,
        wheelSensitivity: 0.2
    });

    mindmapCy.on('tap', 'node', event => {
        const node = event.target;
        const functionId = node.data('functionId');
        if (functionId != null && node.data('type') !== 'module') {
            if (typeof showFunctionDetails === 'function') {
                showFunctionDetails(functionId);
            }
            return;
        }
        if (!isGraph && node.data('hasChildren')) {
            const id = node.id();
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
        if (!mindmapSearchTerm) mindmapCy.fit(undefined, isGraph ? 30 : 40);
        // Kenar yenileme en son: fit/resize sonrası erken yapılırsa kenarlar
        // yine kayboluyor (taze yüklemede doğrulandı).
        forceEdgeRepaint();
        applyMindMapHighlight();
    }, 60);
}

function updateMindMapStatus(data) {
    const stats = data.stats || {};
    let text = '';
    if (data.mode === 'services') {
        text = `${stats.services || 0} servis, ${stats.shown_methods || 0} metot, ` +
            `${stats.entry_services || 0} servis giriş noktası içeriyor`;
    } else if (data.mode === 'flow') {
        text = `${stats.shown_functions || 0}/${stats.functions || 0} akış adımı, ` +
            `derinlik ${stats.max_depth || 0}, ana yol ${stats.main_path_length || 0} adım`;
    } else if (data.mode === 'technology') {
        text = `${stats.technologies || 0} teknoloji, ${stats.categories || 0} kategori, ` +
            `${stats.files || 0} dosya tarandı`;
    } else if (data.mode === 'modules') {
        text = `${stats.shown_files || stats.files || 0} dosya, ${stats.packages || 0} paket, ` +
            `${stats.imports || 0} import bağı, ${stats.external_modules || 0} harici modül`;
    } else {
        text = `${stats.concepts || 0} kavram, ${stats.functions_with_summary || 0} özetli fonksiyon`;
    }
    if (data.message) text = data.message;
    if (data.truncated) text += ' (görünüm sınırlandı)';
    if (data.mode === 'flow') {
        text += ' · Soldan sağa çağrı akışı, kırmızı çizgi ana yol';
    } else if (MINDMAP_GRAPH_MODES.has(data.mode)) {
        text += ' · Fonksiyona tıklayınca detay açılır';
    } else {
        text += ' · Alt kırılım için düğüme tıklayın';
    }
    setMindMapStatus(text);
}

function expandAllMindMap() {
    if (MINDMAP_GRAPH_MODES.has(mindmapMode)) return;
    if (!mindmapAllNodes.length) return;
    mindmapExpanded = new Set(mindmapAllNodes.map(node => node.id));
    drawMindMap();
}

function collapseAllMindMap() {
    if (MINDMAP_GRAPH_MODES.has(mindmapMode)) return;
    mindmapExpanded = new Set([mindmapRootId]);
    drawMindMap();
}

function applyMindMapHighlight() {
    if (!mindmapCy) return;
    mindmapCy.elements().removeClass('dimmed highlighted');
    const term = mindmapSearchTerm;
    if (!term) return;
    const matches = mindmapCy.nodes().filter(node => {
        const label = (node.data('fullLabel') || node.data('label') || '').toLowerCase();
        const summary = (node.data('summary') || '').toLowerCase();
        return label.includes(term) || summary.includes(term);
    });
    if (!matches.length) return;
    mindmapCy.elements().addClass('dimmed');
    matches.removeClass('dimmed').addClass('highlighted');
    if (!MINDMAP_GRAPH_MODES.has(mindmapMode)) {
        matches.ancestors().removeClass('dimmed');
    }
    matches.connectedEdges().removeClass('dimmed');
    mindmapCy.fit(matches, 80);
}

function searchMindMap(query) {
    if (!mindmapAllNodes.length) return;
    mindmapSearchTerm = (query || '').trim().toLowerCase();
    if (!mindmapSearchTerm) {
        applyMindMapHighlight();
        if (mindmapCy) mindmapCy.fit(undefined, 30);
        return;
    }

    const matches = mindmapAllNodes.filter(node => {
        const label = (node.label || '').toLowerCase();
        const summary = (node.summary || '').toLowerCase();
        return label.includes(mindmapSearchTerm) || summary.includes(mindmapSearchTerm);
    });
    if (!matches.length) {
        setMindMapStatus(`Eşleşme yok: ${query}`);
        return;
    }

    if (!MINDMAP_GRAPH_MODES.has(mindmapMode)) {
        const parentOf = new Map(mindmapAllNodes.map(node => [node.id, node.parent]));
        matches.forEach(match => {
            let parent = match.parent;
            while (parent) {
                mindmapExpanded.add(parent);
                parent = parentOf.get(parent);
            }
        });
        drawMindMap();
    }
    applyMindMapHighlight();
    if (mindmapData) updateMindMapStatus(mindmapData);
}

function zoomMindMap(factor) {
    if (!mindmapCy) return;
    mindmapCy.zoom({
        level: mindmapCy.zoom() * factor,
        renderedPosition: { x: mindmapCy.width() / 2, y: mindmapCy.height() / 2 }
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
