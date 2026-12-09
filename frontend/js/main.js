// API URL: Use current hostname/port dynamically, but override /api path on root
const API_URL = `${window.location.protocol}//${window.location.host}/api`;
let currentProjectId = null;
let allProjects = [];
let currentProjectName = '';
let currentUser = null;
let cy = null;

// Escape user/AI supplied text before injecting into innerHTML.
function escapeHtml(value) {
    if (value === null || value === undefined) return '';
    return String(value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// ============================================
// SECTION: Message Modal Functions
// ============================================

function showMessage(title, message, type = 'info') {
    const modal = document.getElementById('messageModal');
    const iconElement = document.getElementById('messageIcon');

    // Set icon based on type
    const icons = {
        'error': '❌',
        'success': '✅',
        'info': 'ℹ️',
        'warning': '⚠️'
    };

    iconElement.textContent = icons[type] || '❌';

    // Set content
    document.getElementById('messageTitle').textContent = title;
    document.getElementById('messageText').textContent = message;

    // Remove old type classes and add new one
    modal.className = 'message-modal visible ' + type;
}

function closeMessageModal() {
    const modal = document.getElementById('messageModal');
    modal.classList.remove('visible');
}

// Alias functions for compatibility with different message types
function showError(title, message) {
    showMessage(title, message, 'error');
}

function showSuccess(title, message) {
    showMessage(title, message, 'success');
}

function showInfo(title, message) {
    showMessage(title, message, 'info');
}

function showWarning(title, message) {
    showMessage(title, message, 'warning');
}

function getTokenBadgeStyle(tokenCount) {
    const value = Number(tokenCount || 0);
    if (value >= 16000) {
        return 'background:#fdecea; color:#c0392b; border:1px solid #f5b7b1;';
    }
    if (value >= 4000) {
        return 'background:#fff4e5; color:#b9770e; border:1px solid #f8c471;';
    }
    return 'background:#eafaf1; color:#1e8449; border:1px solid #a9dfbf;';
}

function renderTokenBadge(tokenCount, codeMode) {
    const value = Number(tokenCount || 0);
    return `<span style="display:inline-block; margin-top:4px; padding:1px 6px; border-radius:999px; font-size:11px; ${getTokenBadgeStyle(value)}">AI Tahmini Girdi: ~${value} token${codeMode ? `, ${codeMode}` : ''}</span>`;
}

// ============================================
// SECTION: Utility Functions
// ============================================

function showSection(sectionId) {
    document.querySelectorAll('.section').forEach(s => s.classList.remove('visible'));
    document.getElementById(sectionId).classList.add('visible');
}

function goBack() {
    if (typeof releaseProjectLock === 'function') {
        releaseProjectLock();
    }
    showSection('projectsSection');
    loadProjects();
}

// ============================================
// SECTION: Global Search (GELIS35)
// ============================================

function _gsEscape(value) {
    return String(value == null ? '' : value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function showGlobalSearch(query) {
    showSection('globalSearchSection');
    const input = document.getElementById('globalSearchInput');
    if (!input) return;
    if (typeof query === 'string' && query.trim()) {
        input.value = query;
        runGlobalSearch();
    } else {
        input.focus();
    }
}

async function runGlobalSearch() {
    const input = document.getElementById('globalSearchInput');
    const meta = document.getElementById('globalSearchMeta');
    const list = document.getElementById('globalSearchResults');
    if (!input || !meta || !list) return;

    const q = input.value.trim();
    if (!q) {
        meta.textContent = 'Aramak için bir şey yazın.';
        list.innerHTML = '';
        return;
    }

    meta.textContent = '⏳ Aranıyor...';
    list.innerHTML = '';

    try {
        const response = await fetch(`${API_URL}/search/global?q=${encodeURIComponent(q)}&limit=50`);
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Arama başarısız');
        }
        // Keep the URL shareable without triggering a hashchange loop.
        try {
            history.replaceState(null, '', `#/search?q=${encodeURIComponent(q)}`);
        } catch (e) { /* ignore */ }
        renderGlobalSearchResults(data.results || [], q);
    } catch (error) {
        meta.textContent = 'Hata: ' + error.message;
    }
}

function renderGlobalSearchResults(results, query) {
    const meta = document.getElementById('globalSearchMeta');
    const list = document.getElementById('globalSearchResults');
    if (!meta || !list) return;

    if (!results.length) {
        meta.textContent = `"${query}" için eşleşen fonksiyon bulunamadı.`;
        list.innerHTML = '';
        return;
    }

    meta.textContent = `"${query}" için ${results.length} sonuç bulundu (en alakalıdan en alakasıza).`;

    list.innerHTML = results.map(item => {
        const projectName = item.project_name || `Proje #${item.project_id}`;
        const title = item.qualified_name || item.function_name || '(isimsiz)';
        const fileName = item.file_name || '';
        const snippetSource = item.ai_summary || item.description || '';
        const snippet = snippetSource.length > 240
            ? snippetSource.slice(0, 240).trim() + '...'
            : snippetSource;
        const scorePct = Math.round((Number(item.score) || 0) * 100);
        const matchLabel = item.match_field && item.match_field !== 'fts'
            ? ` · ${_gsEscape(item.match_field)}`
            : '';

        return `
            <div class="global-result-card">
                <div class="global-result-head">
                    <span class="global-result-project">📁 ${_gsEscape(projectName)}</span>
                    <span class="global-result-score" title="Alaka skoru">%${scorePct}${matchLabel}</span>
                </div>
                <h4 class="global-result-title">${_gsEscape(title)}</h4>
                ${fileName ? `<div class="global-result-file">📄 ${_gsEscape(fileName)}</div>` : ''}
                ${snippet ? `<p class="global-result-snippet">${_gsEscape(snippet)}</p>` : ''}
                <div class="global-result-actions">
                    <button class="btn btn-secondary btn-sm" onclick="openGlobalChat(${item.project_id})">💬 Sohbete Git</button>
                    <button class="btn btn-secondary btn-sm" onclick="openGlobalFunction(${item.project_id}, ${item.id})">🔧 Fonksiyona Git</button>
                    <button class="btn btn-secondary btn-sm" onclick="copyGlobalLink(${item.project_id}, ${item.id})">🔗 Link</button>
                </div>
            </div>
        `;
    }).join('');
}

async function openGlobalChat(projectId) {
    const target = `#/project/${projectId}/chat`;
    if (window.location.hash === target) {
        await handleHashRoute();
    } else {
        window.location.hash = target;
    }
}

async function openGlobalFunction(projectId, functionId) {
    const target = `#/project/${projectId}/function/${functionId}`;
    if (window.location.hash === target) {
        await handleHashRoute();
    } else {
        window.location.hash = target;
    }
}

function copyGlobalLink(projectId, functionId) {
    const url = `${window.location.origin}${window.location.pathname}#/project/${projectId}/function/${functionId}`;
    const done = () => showSuccess('Bağlantı', '🔗 Bağlantı panoya kopyalandı.');
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(done).catch(() => {
            window.prompt('Bağlantıyı kopyalayın:', url);
        });
    } else {
        window.prompt('Bağlantıyı kopyalayın:', url);
    }
}

async function handleHashRoute() {
    const raw = (window.location.hash || '').replace(/^#/, '');
    if (!raw) return false;

    const [pathPart, queryPart] = raw.split('?');
    const parts = pathPart.split('/').filter(Boolean);

    if (parts[0] === 'search') {
        const params = new URLSearchParams(queryPart || '');
        showGlobalSearch(params.get('q') || '');
        return true;
    }

    if (parts[0] === 'project' && parts[1]) {
        const projectId = parseInt(parts[1], 10);
        if (!projectId) return false;

        await viewProject(projectId);

        const sub = parts[2];
        if (sub === 'chat') {
            switchTab('chat');
            initChatTab();
        } else if (sub === 'function' && parts[3]) {
            const functionId = parseInt(parts[3], 10);
            if (functionId) {
                switchTab('functions');
                await showFunctionDetails(functionId);
            }
        }
        return true;
    }

    return false;
}

function switchTab(tabName) {
    document.querySelectorAll('#projectDetailSection .tab-content').forEach(tab => tab.style.display = 'none');
    document.querySelectorAll('#projectDetailSection .tab-btn').forEach(btn => btn.classList.remove('active'));

    const tabEl = document.getElementById(tabName + 'Tab');
    if (tabEl) tabEl.style.display = 'block';

    // Mark the matching button active (works both on click and programmatic calls)
    const activeBtn = document.querySelector(`#projectDetailSection .tab-btn[onclick*="'${tabName}'"]`);
    if (activeBtn) activeBtn.classList.add('active');
    else if (typeof event !== 'undefined' && event && event.target) event.target.classList.add('active');
}

// ============================================
// SECTION: Projects Management
// ============================================

async function loadProjects() {
    showSection('projectsSection');

    try {
        const response = await fetch(`${API_URL}/projects`);
        const projects = await response.json();

        if (!response.ok) {
            if (response.status === 401) {
                localStorage.removeItem('currentUser');
                currentUser = null;
                const navbar = document.getElementById('navbar');
                const mainContent = document.getElementById('mainContent');
                const loginSection = document.getElementById('loginSection');
                if (navbar) navbar.style.display = 'none';
                if (mainContent) mainContent.style.display = 'none';
                if (loginSection) loginSection.style.display = 'block';
                return;
            }
            throw new Error(projects.error || `HTTP ${response.status}`);
        }

        if (!Array.isArray(projects)) {
            throw new Error(projects.error || 'Beklenmeyen proje listesi yanıtı');
        }

        allProjects = projects;
        renderProjects();
    } catch (error) {
        if (String(error).toLowerCase().includes('unauthorized')) {
            return;
        }
        showError('Projeler Yükleme Hatası', 'Projeler yüklenirken hata oluştu: ' + error);
    }
}

function filterProjects() {
    renderProjects();
}

function renderProjects() {
    const projectsList = document.getElementById('projectsList');
    if (!projectsList) return;
    projectsList.innerHTML = '';

    if (!allProjects.length) {
        projectsList.innerHTML = '<p>Henüz proje yok. Yeni bir proje yükleyin.</p>';
        return;
    }

    const searchEl = document.getElementById('projectSearchInput');
    const term = (searchEl ? searchEl.value : '').trim().toLowerCase();
    const projects = term
        ? allProjects.filter(p =>
            String(p.name || '').toLowerCase().includes(term) ||
            String(p.description || '').toLowerCase().includes(term))
        : allProjects;

    if (!projects.length) {
        projectsList.innerHTML = `<p>“${term}” ile eşleşen proje bulunamadı.</p>`;
        return;
    }

    projects.forEach(project => {
        const card = document.createElement('div');
        card.className = 'project-card';
        card.onclick = () => viewProject(project.id);

        let actionButtons = `<button onclick="event.stopPropagation(); viewProject(${project.id})" class="btn btn-primary">Aç</button>`;

        // Restrict Delete & Reanalyze to admin and project owners
        const canManage = currentUser && (currentUser.role === 'admin' || project.admin_id === currentUser.id);

        actionButtons += `<button onclick="event.stopPropagation(); exportProjectWeb(${project.id})" class="btn btn-secondary">📤 Dışa Aktar</button>`;

        if (canManage) {
            actionButtons += `
                <button onclick="event.stopPropagation(); reanalyzeProject(${project.id})" class="btn btn-secondary">🔄 Tekrar Analiz Et</button>
                <button onclick="event.stopPropagation(); deleteProject(${project.id})" class="btn btn-secondary">Sil</button>
            `;
        }

        const totalFuncs = project.total_functions || 0;
        const aiCount = project.ai_summary_count || 0;
        const embCount = project.rag_embedding_indexed || 0;
        const ftsCount = project.rag_fts_indexed || 0;
        const ragStatus = project.rag_status || '';

        // GELIS33: her oran icin ayri renk (kirmizi -> turuncu -> sari -> yesil)
        const pct = (value) => totalFuncs > 0 ? Math.min(100, Math.round((value / totalFuncs) * 100)) : 0;
        const aiPct = project.ai_summary_pct != null ? Number(project.ai_summary_pct) : pct(aiCount);
        const ragPct = pct(ftsCount);
        const embPct = pct(embCount);
        const rateColor = (p) => {
            if (p >= 90) return '#27ae60';
            if (p >= 67) return '#f1c40f';
            if (p >= 34) return '#e67e22';
            if (p > 0) return '#e74c3c';
            return '#bdc3c7';
        };
        const metricRow = (label, value, color) => `
            <div class="project-metric">
                <span class="project-metric-label">${label}</span>
                <div class="project-metric-bar">
                    <div class="project-metric-fill" style="width:${value}%; background:${color};"></div>
                </div>
                <span class="project-metric-pct" style="color:${color};">${value}%</span>
            </div>`;

        card.innerHTML = `
            <div class="project-card-accent" style="background:linear-gradient(90deg, ${rateColor(aiPct)} 0 33.33%, ${rateColor(ragPct)} 33.33% 66.66%, ${rateColor(embPct)} 66.66% 100%);"></div>
            <h3>${project.name}${project.team_name ? ` <span class="team-badge" style="font-size:11px; font-weight:500; background:#eef4ff; color:#2c5aa0; border-radius:10px; padding:2px 8px; vertical-align:middle;">👥 ${project.team_name}</span>` : ''}</h3>
            <p>${project.description || 'Açıklama yok'}</p>
            <div class="project-metrics">
                ${metricRow('AI', aiPct, rateColor(aiPct))}
                ${metricRow('RAG', ragPct, rateColor(ragPct))}
                ${metricRow('Emb', embPct, rateColor(embPct))}
            </div>
            <p style="font-size:12px; color:#4a4a4a; margin:6px 0 4px 0;">
                <strong>RAG:</strong> FTS ${ftsCount}/${totalFuncs} | Emb ${embCount}/${totalFuncs} ${ragStatus ? `(${ragStatus})` : ''}<br>
                <strong>AI:</strong> ${aiCount}/${totalFuncs} (${aiPct}%)
            </p>
            <small>Yüklenme: ${new Date(project.upload_date).toLocaleDateString('tr-TR')}</small>
            <div class="project-card-actions">
                ${actionButtons}
            </div>
        `;
        projectsList.appendChild(card);
    });
}

async function viewProject(projectId) {
    currentProjectId = projectId;
    console.log('viewProject called with projectId:', projectId);

    // GELIS29: attachments are chat/project scoped; drop local list on switch.
    chatAttachments = [];
    renderChatAttachments();

    try {
        const response = await fetch(`${API_URL}/projects/${projectId}`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        const project = await response.json();

        currentProjectName = project.name || '';
        currentProjectVersion = project.version == null ? 1 : Number(project.version);
        document.getElementById('projectTitle').textContent = project.name;
        document.getElementById('projectDescriptionInput').value = project.description || '';
        showSection('projectDetailSection');
        switchTab('overview');

        // GELIS43: duzenleme kilidi + presence
        if (typeof initProjectLock === 'function') {
            initProjectLock(projectId, currentProjectVersion);
        }

        // Load diagram
        console.log('Loading diagram...');
        await loadDiagramData();
        console.log('Diagram loaded');

        // Load functions
        console.log('Loading functions...');
        await loadFunctions();
        console.log('Functions loaded');

        // Load marks
        console.log('Loading marks...');
        await loadMarks();
        console.log('Marks loaded');

        // Load files
        console.log('Loading files...');
        await loadFiles();
        console.log('Files loaded');
    } catch (error) {
        console.error('viewProject error:', error);
        showError('Proje Yükleme Hatası', 'Hata: ' + error.message);
    }
}

async function updateProjectDescription() {
    if (!currentProjectId) return;

    const newDescription = document.getElementById('projectDescriptionInput').value;
    const btn = document.querySelector('#overviewTab .btn-primary');
    const originalText = btn.innerHTML;

    try {
        btn.innerHTML = '⏳ Kaydediliyor...';
        btn.disabled = true;

        const response = await fetch(`${API_URL}/projects/${currentProjectId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                description: newDescription,
                version: currentProjectVersion
            })
        });

        if (response.status === 409) {
            const err = await response.json().catch(() => ({}));
            if (typeof showProjectConflict === 'function') {
                showProjectConflict(err);
            } else {
                showError('Çakışma', err.error || 'Proje başka bir kullanıcı tarafından güncellendi.');
            }
            return;
        }

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.error || 'Kaydetme hatası');
        }

        const updated = await response.json().catch(() => ({}));
        if (updated && updated.version != null) {
            currentProjectVersion = Number(updated.version);
        }

        showSuccess('Başarılı', 'Proje açıklaması güncellendi.');
        loadProjects(); // Ensure project list reflects the new description later
    } catch (error) {
        showError('Hata', error.message);
    } finally {
        btn.innerHTML = originalText;
        btn.disabled = false;
    }
}

// ================================================================
// SECTION: RAG Index (GELIS4)
// ================================================================

async function loadRagStatus() {
    if (!currentProjectId) return;
    const box = document.getElementById('ragStatusBox');
    const txt = document.getElementById('ragStatusText');
    if (!box || !txt) return;
    box.style.display = 'block';
    txt.textContent = 'Durum kontrol ediliyor...';
    try {
        const res = await fetch(`${API_URL}/rag/project/${currentProjectId}/status`);
        if (!res.ok) { txt.textContent = 'Durum alınamadı.'; return; }
        const d = await res.json();
        const total = d.total_functions || 0;
        const emb = d.indexed || 0;
        const fts = d.fts_indexed || 0;
        const pct = total > 0 ? Math.round((emb / total) * 100) : 0;
        const statusLabel = d.status === 'running' ? ' 🔄 Oluşturuluyor...' : d.status === 'done' ? ' ✅ Tamamlandı' : '';
        txt.innerHTML = `
            <b>FTS5:</b> ${fts} / ${total} fonksiyon indekslendi &nbsp;|&nbsp;
            <b>Embedding:</b> ${emb} / ${total} (%${pct})${statusLabel}
            ${d.elapsed ? `<br><small>Son işlem: ${d.elapsed}s</small>` : ''}
        `;
        // Auto-refresh while running
        if (d.status === 'running') {
            setTimeout(loadRagStatus, 3000);
        }
    } catch (e) {
        txt.textContent = `Hata: ${e.message}`;
    }
}

async function buildRagIndex() {
    if (!currentProjectId) return;
    if (!confirm('FTS5 tam metin indeksi hemen, embedding indeksi arka planda oluşturulacak. Devam edilsin mi?')) return;
    const box = document.getElementById('ragStatusBox');
    const txt = document.getElementById('ragStatusText');
    box.style.display = 'block';
    txt.textContent = '⏳ İndeks oluşturma başlatılıyor...';
    try {
        const res = await fetch(`${API_URL}/rag/project/${currentProjectId}/build`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ fts: true, embeddings: true })
        });
        const d = await res.json();
        txt.innerHTML = `✅ FTS5 indeks tamam (${d.fts_indexed || 0} fonksiyon). Embedding arka planda çalışıyor... <span id="ragPollNote">Otomatik güncelleniyor</span>`;
        // Start polling status
        setTimeout(loadRagStatus, 2000);
    } catch (e) {
        txt.textContent = `❌ Hata: ${e.message}`;
    }
}

async function startBulkAiAnalysis() {
    if (!currentProjectId) return;

    if (!confirm('Tüm eksik AI analizleri için arka planda istek başlatılacaktır. Emin misiniz?')) {
        return;
    }

    const progressDiv = document.getElementById('uploadProgress');
    const progressBar = document.getElementById('uploadProgressBar');
    const progressText = document.getElementById('uploadProgressText');
    const progressTitle = document.querySelector('#uploadProgress h3');

    if (progressTitle) progressTitle.textContent = 'Toplu AI Analizi Yapılıyor';
    progressDiv.style.display = 'block';

    if (progressBar) {
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
    }
    if (progressText) {
        progressText.textContent = 'İşlem başlatılıyor...';
    }

    try {
        const taskId = 'bulk_ai_' + Date.now();
        const extraCriteria = (document.getElementById('bulkAiExtraCriteria')?.value || '').trim();
        const extraQuestion = (document.getElementById('bulkAiExtraQuestion')?.value || '').trim();
        
        // Call startTrackedAnalysis from admin-functions.js
        const response = await window.startTrackedAnalysis(
            taskId,
            `Toplu AI Ozeti: Proje #${currentProjectId}`,
            () => fetch(`${API_URL}/analysis/project/${currentProjectId}/bulk-ai-summary?task_id=${taskId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    extra_criteria: extraCriteria,
                    extra_question: extraQuestion,
                    force: true
                })
            })
        );

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.error || 'İşlem başlatılamadı');
        }

        if (progressText) {
            progressText.textContent = 'AI toplu analiz işi global kuyruğa alındı.';
        }
        setTimeout(() => {
            progressDiv.style.display = 'none';
        }, 1200);
    } catch (error) {
        showError('Hata', error.message);
        progressDiv.style.display = 'none';
    }
}

// ============================================
// SECTION: AI Chat
// ============================================

let chatHistory = [];        // { role: 'user'|'assistant', content: string }
let chatStreaming = false;
let ragSearchResults = [];   // latest RAG search results
let ragSearchBestScore = 0;   // best score from last RAG search (0-1)
let ragSelectedFunctionIds = new Set();
let ragSelectedDocumentKeys = new Set();
let chatExpanded = false;
// GELIS29: chat-scoped attachments (not added to the project/RAG index)
let chatAttachments = [];   // { id, name, size, chars }
let chatUploading = false;
// GELIS36: general chat across all accessible projects
let generalChatHistory = [];  // { role: 'user'|'assistant', content: string }
let generalChatStreaming = false;
// GELIS38: general chat parity with the project chat
let generalChatAttachments = [];   // { id, name, size, chars }
let generalChatUploading = false;
let gcRagSearchResults = [];
let gcRagSearchBestScore = 0;
let gcRagSelectedFunctionIds = new Set();
let gcRagSelectedDocumentKeys = new Set();
let gcChatExpanded = false;

function _formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function triggerChatFileUpload() {
    if (!currentProjectId) {
        showError('Proje Seçilmedi', 'Önce bir proje açın.');
        return;
    }
    const input = document.getElementById('chatFileInput');
    if (input) {
        input.value = '';
        input.click();
    }
}

async function handleChatFileSelect(event) {
    const files = Array.from(event.target.files || []);
    if (!files.length) return;
    await uploadChatFiles(files);
    event.target.value = '';
}

async function uploadChatFiles(files) {
    if (!currentProjectId || chatUploading) return;

    chatUploading = true;
    const attachBtn = document.getElementById('chatAttachBtn');
    if (attachBtn) {
        attachBtn.disabled = true;
        attachBtn.textContent = '⏳ Yükleniyor...';
    }

    try {
        const formData = new FormData();
        files.forEach(file => formData.append('files', file, file.name));

        const response = await fetch(`${API_URL}/chat/project/${currentProjectId}/attachments`, {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const err = await response.json().catch(() => ({ error: response.statusText }));
            throw new Error(err.error || 'Dosya yüklenemedi');
        }

        const data = await response.json();
        const results = data.attachments || [];
        const errors = [];

        results.forEach(item => {
            if (item.error) {
                errors.push(`${item.name}: ${item.error}`);
                return;
            }
            if (!chatAttachments.some(a => a.id === item.id)) {
                chatAttachments.push(item);
            }
        });

        renderChatAttachments();

        if (errors.length) {
            showError('Bazı Dosyalar Yüklenemedi', errors.join('\n'));
        }
        if (results.some(item => item.id)) {
            showSuccess('Dosya Eklendi', 'Dosya(lar) bu sohbete eklendi. Projeye eklenmedi.');
        }
    } catch (error) {
        showError('Dosya Yükleme Hatası', error.message);
    } finally {
        chatUploading = false;
        if (attachBtn) {
            attachBtn.disabled = false;
            attachBtn.textContent = '📄 Dosya Ekle';
        }
    }
}

function renderChatAttachments() {
    const container = document.getElementById('chatAttachments');
    if (!container) return;

    if (!chatAttachments.length) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'flex';
    container.innerHTML = chatAttachments.map(item => `
        <span class="chat-attachment-chip" title="${_escapeHtml(item.name)} — ${_formatBytes(item.size)}">
            📄 ${_escapeHtml(item.name)}
            <span class="chat-attachment-size">${_formatBytes(item.size)}</span>
            <button type="button" class="chat-attachment-remove"
                onclick="removeChatAttachment('${item.id}')" title="Dosyayı kaldır">✕</button>
        </span>
    `).join('');
}

async function removeChatAttachment(attachmentId) {
    if (!currentProjectId || !attachmentId) return;

    chatAttachments = chatAttachments.filter(a => a.id !== attachmentId);
    renderChatAttachments();

    try {
        await fetch(`${API_URL}/chat/project/${currentProjectId}/attachments/${attachmentId}`, {
            method: 'DELETE'
        });
    } catch (error) {
        console.warn('Attachment delete failed:', error);
    }
}

async function clearChatAttachments() {
    const hadAttachments = chatAttachments.length > 0;
    chatAttachments = [];
    renderChatAttachments();

    if (!hadAttachments || !currentProjectId) return;
    try {
        await fetch(`${API_URL}/chat/project/${currentProjectId}/attachments/clear`, {
            method: 'POST'
        });
    } catch (error) {
        console.warn('Attachment clear failed:', error);
    }
}

// ------------------------------------------------------------------
// GELIS38: General chat attachments (project_id = 0 on the backend)
// ------------------------------------------------------------------

function triggerGeneralChatFileUpload() {
    const input = document.getElementById('gcFileInput');
    if (input) {
        input.value = '';
        input.click();
    }
}

async function handleGeneralChatFileSelect(event) {
    const files = Array.from(event.target.files || []);
    if (!files.length) return;
    await uploadGeneralChatFiles(files);
    event.target.value = '';
}

async function uploadGeneralChatFiles(files) {
    if (generalChatUploading) return;

    generalChatUploading = true;
    const attachBtn = document.getElementById('gcAttachBtn');
    if (attachBtn) {
        attachBtn.disabled = true;
        attachBtn.textContent = '⏳ Yükleniyor...';
    }

    try {
        const formData = new FormData();
        files.forEach(file => formData.append('files', file, file.name));

        const response = await fetch(`${API_URL}/chat/general/attachments`, {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const err = await response.json().catch(() => ({ error: response.statusText }));
            throw new Error(err.error || 'Dosya yüklenemedi');
        }

        const data = await response.json();
        const results = data.attachments || [];
        const errors = [];

        results.forEach(item => {
            if (item.error) {
                errors.push(`${item.name}: ${item.error}`);
                return;
            }
            if (!generalChatAttachments.some(a => a.id === item.id)) {
                generalChatAttachments.push(item);
            }
        });

        renderGeneralChatAttachments();

        if (errors.length) {
            showError('Bazı Dosyalar Yüklenemedi', errors.join('\n'));
        }
        if (results.some(item => item.id)) {
            showSuccess('Dosya Eklendi', 'Dosya(lar) bu sohbete eklendi. Projeye eklenmedi.');
        }
    } catch (error) {
        showError('Dosya Yükleme Hatası', error.message);
    } finally {
        generalChatUploading = false;
        if (attachBtn) {
            attachBtn.disabled = false;
            attachBtn.textContent = '📄 Dosya Ekle';
        }
    }
}

function renderGeneralChatAttachments() {
    const container = document.getElementById('gcAttachments');
    if (!container) return;

    if (!generalChatAttachments.length) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'flex';
    container.innerHTML = generalChatAttachments.map(item => `
        <span class="chat-attachment-chip" title="${_escapeHtml(item.name)} — ${_formatBytes(item.size)}">
            📄 ${_escapeHtml(item.name)}
            <span class="chat-attachment-size">${_formatBytes(item.size)}</span>
            <button type="button" class="chat-attachment-remove"
                onclick="removeGeneralChatAttachment('${item.id}')" title="Dosyayı kaldır">✕</button>
        </span>
    `).join('');
}

async function removeGeneralChatAttachment(attachmentId) {
    if (!attachmentId) return;

    generalChatAttachments = generalChatAttachments.filter(a => a.id !== attachmentId);
    renderGeneralChatAttachments();

    try {
        await fetch(`${API_URL}/chat/general/attachments/${attachmentId}`, {
            method: 'DELETE'
        });
    } catch (error) {
        console.warn('Attachment delete failed:', error);
    }
}

async function clearGeneralChatAttachments() {
    const hadAttachments = generalChatAttachments.length > 0;
    generalChatAttachments = [];
    renderGeneralChatAttachments();

    if (!hadAttachments) return;
    try {
        await fetch(`${API_URL}/chat/general/attachments/clear`, {
            method: 'POST'
        });
    } catch (error) {
        console.warn('Attachment clear failed:', error);
    }
}

// ------------------------------------------------------------------
// GELIS29: Markdown export helpers
// ------------------------------------------------------------------

function _slugify(value) {
    return String(value || 'sohbet')
        .toLowerCase()
        .replace(/[çğıöşü]/g, ch => ({ 'ç': 'c', 'ğ': 'g', 'ı': 'i', 'ö': 'o', 'ş': 's', 'ü': 'u' }[ch] || ch))
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '')
        .slice(0, 60) || 'sohbet';
}

function _downloadMarkdownFile(content, filename) {
    const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
}

function _markdownTimestamp(ts) {
    if (!ts) return '';
    try {
        return new Date(ts).toLocaleString('tr-TR');
    } catch {
        return '';
    }
}

async function downloadMessageMarkdown(text, index, refs) {
    const content = String(text || '').trim();
    if (!content) {
        showError('Boş Yanıt', 'İndirilecek içerik yok.');
        return;
    }
    const lines = [content];
    const refLines = await _buildReferencesSection(refs || []);
    if (refLines.length) {
        lines.push('');
        lines.push(...refLines);
    }
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
    const suffix = Number.isInteger(index) ? `-${index + 1}` : '';
    _downloadMarkdownFile(lines.join('\n') + '\n', `yanit${suffix}-${stamp}.md`);
}

// GELIS30/GELIS31: Markdown kaynakça üretimi.
// Fonksiyonlar tam gövdesiyle kod bloğu içinde eklenir; ancak kaynak dosya çok
// büyükse veya dosyadan çok fazla fonksiyon referans verilmişse yalnızca dosya
// adı yazılır. Dokümanlar link olarak, sohbete yüklenen dosyalar isimle eklenir.
const MD_REF_MAX_FILE_BYTES = 200 * 1024;
const MD_REF_MAX_FUNCS_PER_FILE = 20;
const MD_REF_MAX_SOURCE_FUNCS = 40;

const MD_LANG_MAP = {
    java: 'java', sql: 'sql', xml: 'xml', xsl: 'xml', xslt: 'xml', wsdl: 'xml',
    xsd: 'xml', jrxml: 'xml', json: 'json', yml: 'yaml', yaml: 'yaml',
    properties: 'properties', gradle: 'groovy', groovy: 'groovy',
    python: 'python', py: 'python', javascript: 'javascript', js: 'javascript',
    typescript: 'typescript', ts: 'typescript', html: 'html', css: 'css',
    sh: 'bash', bash: 'bash', c: 'c', cpp: 'cpp', cs: 'csharp', go: 'go',
    php: 'php', rb: 'ruby', kt: 'kotlin', kotlin: 'kotlin', pb: 'powershell'
};

function _mdCodeLang(language) {
    const key = String(language || '').toLowerCase().trim();
    return MD_LANG_MAP[key] || key || 'text';
}

function _refKind(ref) {
    const type = ref && ref.type;
    if (type === 'document') return 'document';
    if (type === 'attachment') return 'attachment';
    return 'function';
}

async function _fetchFunctionSources(ids) {
    const unique = [...new Set((ids || []).map(Number).filter(n => Number.isFinite(n) && n > 0))];
    if (!unique.length) return new Map();
    try {
        const res = await fetch(`${API_URL}/analysis/functions/source`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ids: unique })
        });
        if (!res.ok) return new Map();
        const data = await res.json();
        const map = new Map();
        (data.functions || []).forEach(fn => map.set(Number(fn.id), fn));
        return map;
    } catch (err) {
        console.warn('Fonksiyon kaynakları alınamadı:', err);
        return new Map();
    }
}

function _documentLink(name, projectId) {
    const base = String(name || '').split('/').pop();
    const pid = projectId == null ? currentProjectId : projectId;
    if (!pid || !base) return '';
    return `${API_URL}/projects/${pid}/docs/file/${encodeURIComponent(base)}`;
}

async function _buildReferencesSection(refsList) {
    const functions = new Map();
    const documents = new Map();
    const attachments = new Map();

    (refsList || []).forEach(ref => {
        if (!ref) return;
        const name = ref.name || ref.file || '';
        if (!name) return;
        const kind = _refKind(ref);
        if (kind === 'function') {
            const key = `${ref.id || ''}|${name}|${ref.file || ''}`;
            if (!functions.has(key)) functions.set(key, ref);
        } else if (kind === 'document') {
            const docKey = `${ref.project_id == null ? '' : ref.project_id}|${name}`;
            if (!documents.has(docKey)) documents.set(docKey, ref);
        } else if (!attachments.has(name)) {
            attachments.set(name, ref);
        }
    });

    if (!functions.size && !documents.size && !attachments.size) return [];

    const lines = ['---', '', '## 📚 Kaynaklar', ''];

    if (functions.size) {
        const byFile = new Map();
        functions.forEach(ref => {
            const file = ref.file || '(dosya bilgisi yok)';
            if (!byFile.has(file)) byFile.set(file, []);
            byFile.get(file).push(ref);
        });

        const detailRefs = [];
        const fileOnly = [];

        [...byFile.keys()].sort((a, b) => a.localeCompare(b, 'tr')).forEach(file => {
            const items = byFile.get(file);
            const size = Math.max(...items.map(r => Number(r.file_size) || 0));
            if (size > MD_REF_MAX_FILE_BYTES || items.length > MD_REF_MAX_FUNCS_PER_FILE) {
                fileOnly.push({ file, items, size });
            } else {
                detailRefs.push(...items);
            }
        });

        const sourceIds = detailRefs
            .map(r => Number(r.id))
            .filter(n => Number.isFinite(n) && n > 0)
            .slice(0, MD_REF_MAX_SOURCE_FUNCS);
        const sources = await _fetchFunctionSources(sourceIds);

        lines.push('### Fonksiyonlar');
        lines.push('');

        fileOnly.forEach(({ file, items, size }) => {
            const reason = size > MD_REF_MAX_FILE_BYTES
                ? `çok büyük dosya, ${_formatBytes(size)}`
                : `${items.length} fonksiyon`;
            lines.push(`- \`${file}\` — ${reason}; fonksiyonlar tek tek listelenmedi.`);
        });
        if (fileOnly.length) lines.push('');

        detailRefs
            .slice()
            .sort((a, b) => String(a.name).localeCompare(String(b.name), 'tr'))
            .forEach(ref => {
                const file = ref.file || '(dosya bilgisi yok)';
                const src = sources.get(Number(ref.id));
                if (src && src.source_code && src.source_code.trim()) {
                    lines.push(`#### \`${ref.name}\` — \`${file}\``);
                    lines.push('');
                    lines.push('```' + _mdCodeLang(src.language));
                    lines.push(src.source_code.replace(/\s+$/, ''));
                    lines.push('```');
                    lines.push('');
                } else {
                    lines.push(`- \`${ref.name}\` — \`${file}\``);
                }
            });
        lines.push('');
    }

    if (documents.size) {
        lines.push('### Dokümanlar');
        lines.push('');
        [...documents.entries()]
            .sort((a, b) => String(a[1].name || a[1].file || '').localeCompare(String(b[1].name || b[1].file || ''), 'tr'))
            .forEach(([, ref]) => {
                const name = ref.name || ref.file || '';
                const url = _documentLink(name, ref.project_id);
                lines.push(url ? `- [\`${name}\`](${url})` : `- \`${name}\``);
            });
        lines.push('');
    }

    if (attachments.size) {
        lines.push('### Sohbete Yüklenen Dosyalar');
        lines.push('');
        [...attachments.keys()]
            .sort((a, b) => a.localeCompare(b, 'tr'))
            .forEach(name => lines.push(`- \`${name}\``));
        lines.push('');
    }

    return lines;
}

async function downloadChatMarkdown() {
    if (!chatHistory.length) {
        showError('Boş Sohbet', 'İndirilecek sohbet geçmişi yok.');
        return;
    }

    const lines = [];
    const title = currentProjectName ? `Sohbet Geçmişi – ${currentProjectName}` : 'Sohbet Geçmişi';
    lines.push(`# ${title}`);
    lines.push('');
    lines.push(`> Dışa aktarma: ${new Date().toLocaleString('tr-TR')}`);
    lines.push('');

    if (chatAttachments.length) {
        lines.push('## Bu Sohbete Yüklenen Dosyalar');
        lines.push('');
        chatAttachments.forEach(item => {
            lines.push(`- \`${item.name}\` (${_formatBytes(item.size)})`);
        });
        lines.push('');
    }

    chatHistory.forEach((msg, idx) => {
        const isUser = msg.role === 'user';
        const ts = _markdownTimestamp(msg.ts);
        lines.push(`## ${isUser ? '👤 Kullanıcı' : '🤖 Asistan'}${ts ? ` — ${ts}` : ''}`);
        lines.push('');

        if (msg.attachments && msg.attachments.length) {
            lines.push(`**Ekli dosyalar:** ${msg.attachments.map(a => `\`${a.name}\``).join(', ')}`);
            lines.push('');
        }

        lines.push(String(msg.content || '').trim());
        lines.push('');

        if (msg.refs && msg.refs.length) {
            const refNames = msg.refs
                .map(r => r.name || r.file || '')
                .filter(Boolean)
                .map(name => `\`${name}\``);
            if (refNames.length) {
                lines.push(`**Kaynaklar:** ${refNames.join(', ')}`);
                lines.push('');
            }
        }

        if (idx < chatHistory.length - 1) {
            lines.push('---');
            lines.push('');
        }
    });

    // GELIS30: tüm sohbetin kaynaklarını dosya sonuna ekle
    const allRefs = [];
    chatHistory.forEach(msg => {
        if (msg.refs && msg.refs.length) allRefs.push(...msg.refs);
    });
    const refLines = await _buildReferencesSection(allRefs);
    if (refLines.length) {
        lines.push(...refLines);
    }

    const stamp = new Date().toISOString().slice(0, 10);
    _downloadMarkdownFile(lines.join('\n'), `sohbet-${_slugify(currentProjectName)}-${stamp}.md`);
}

function _docSelectionKey(fileName, chunkIndex, projectId) {
    return JSON.stringify([String(fileName || ''), Number(chunkIndex || 0), projectId == null ? null : Number(projectId)]);
}

function _docSelectionFromKey(key) {
    try {
        const [fileName, chunkIndex, projectId] = JSON.parse(key);
        const item = { file_name: String(fileName || ''), chunk_index: Number(chunkIndex || 0) };
        if (projectId != null) item.project_id = Number(projectId);
        return item;
    } catch {
        return null;
    }
}

function initChatTab() {
    // Scroll to bottom on tab switch
    const msgs = document.getElementById('chatMessages');
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
    _updateChatLayoutButtons();
}

function _normalizeMarkdownForParagraphs(text) {
    const normalized = String(text || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    const lines = normalized.split('\n');
    const output = [];
    const paragraph = [];
    let inCodeBlock = false;

    const flushParagraph = () => {
        if (paragraph.length) {
            output.push(paragraph.map(x => x.trim()).filter(Boolean).join(' '));
            paragraph.length = 0;
        }
    };

    for (const line of lines) {
        const stripped = line.trim();

        if (stripped.startsWith('```')) {
            flushParagraph();
            output.push(line);
            inCodeBlock = !inCodeBlock;
            continue;
        }

        if (inCodeBlock) {
            output.push(line);
            continue;
        }

        const isOrderedList = /^\d+\.\s/.test(stripped);
        const isMarkdownBlock =
            stripped.startsWith('#') ||
            stripped.startsWith('>') ||
            stripped.startsWith('- ') ||
            stripped.startsWith('* ') ||
            stripped.startsWith('+ ') ||
            stripped.startsWith('|') ||
            stripped.startsWith('---') ||
            isOrderedList;

        if (!stripped) {
            flushParagraph();
            output.push('');
            continue;
        }

        if (isMarkdownBlock) {
            flushParagraph();
            output.push(line);
            continue;
        }

        paragraph.push(line);
    }

    flushParagraph();
    return output.join('\n');
}

function _stripAssistantMeta(text) {
    let cleaned = String(text || '');
    cleaned = cleaned.replace(/<think>[\s\S]*?<\/think>/gi, '');
    cleaned = cleaned.replace(/<\|channel\|>\s*(assistant|final)\b/gi, '');
    cleaned = cleaned.replace(/<\|channel\|>\s*(thought|analysis)\b[\s\S]*?(?=<\|channel\|>\s*final\b|$)/gi, '');
    cleaned = cleaned.replace(/<\|[^>]+\|>/g, '');
    return cleaned.trim();
}

function _improveAssistantStructure(text) {
    let cleaned = String(text || '');
    // Headings that got glued to previous sentence.
    cleaned = cleaned.replace(/([^\n])\s*(#{1,6}\s+)/g, '$1\n\n$2');
    // Bullet markers that are inline in the same sentence.
    cleaned = cleaned.replace(/\s+\*\s+(?=\*\*|[A-Za-z0-9ÇĞİÖŞÜçğıöşü])/g, '\n- ');
    // Numeric sections merged into text.
    cleaned = cleaned.replace(/([^\n])\s+(\d+\.\s+\*\*)/g, '$1\n\n$2');
    // Broken separator patterns.
    cleaned = cleaned.replace(/:---+/g, ':\n\n---\n');
    // Keep blank lines controlled for markdown parser.
    cleaned = cleaned.replace(/\n{3,}/g, '\n\n');
    return cleaned.trim();
}

function _escapeHtml(value) {
    return String(value || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function _renderAssistantMarkdown(el, text) {
    if (!el) return;

    const sanitized = _improveAssistantStructure(_stripAssistantMeta(text));
    const normalized = _normalizeMarkdownForParagraphs(sanitized);
    try {
        if (typeof marked !== 'undefined') {
            el.innerHTML = marked.parse(normalized);
            return;
        }
    } catch (mdErr) {
        console.warn('Markdown render error:', mdErr);
    }

    const paragraphs = normalized
        .split(/\n\s*\n/g)
        .map(p => p.trim())
        .filter(Boolean);
    el.innerHTML = paragraphs.map(p => `<p>${_escapeHtml(p)}</p>`).join('');
}

function _getChatContainer() {
    return document.getElementById('chatContainer');
}

function _updateChatLayoutButtons() {
    const expandBtn = document.getElementById('chatExpandBtn');
    const fullscreenBtn = document.getElementById('chatFullscreenBtn');
    const container = _getChatContainer();

    if (expandBtn) {
        expandBtn.textContent = chatExpanded ? '↩ Normal Görünüm' : '⤢ Sohbeti Genişlet';
    }

    if (fullscreenBtn) {
        const isContainerFullscreen = !!container && document.fullscreenElement === container;
        fullscreenBtn.textContent = isContainerFullscreen ? '🗗 Tam Ekrandan Çık' : '🖥 Tam Ekran';
    }
}

function toggleChatExpanded() {
    const container = _getChatContainer();
    if (!container) return;

    chatExpanded = !chatExpanded;
    container.classList.toggle('chat-expanded', chatExpanded);

    const msgs = document.getElementById('chatMessages');
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
    _updateChatLayoutButtons();
}

async function toggleChatFullscreen() {
    const container = _getChatContainer();
    if (!container) return;

    try {
        if (document.fullscreenElement === container) {
            await document.exitFullscreen();
        } else {
            await container.requestFullscreen();
        }
    } catch (err) {
        console.warn('Fullscreen unsupported or blocked:', err);
    }

    _updateChatLayoutButtons();
}

document.addEventListener('fullscreenchange', _updateChatLayoutButtons);

function runRagSearch() {
    const input = document.getElementById('ragSearchInput');
    const query = input ? input.value.trim() : '';
    if (!query) return;

    const resultsContainer = document.getElementById('ragSearchResults');
    const resultsList = document.getElementById('ragSearchResultsList');
    resultsContainer.style.display = 'block';
    resultsList.innerHTML = '<div style="opacity:.7; font-size:13px;">Aranıyor...</div>';

    // Clear previous selection when a new search is run
    ragSelectedFunctionIds.clear();
    ragSelectedDocumentKeys.clear();

    const crossProjectEl = document.getElementById('ragCrossProject');
    const crossProject = !!(crossProjectEl && crossProjectEl.checked);
    const crossParam = crossProject ? '&cross_project=1&include_source=1' : '';
    fetch(`${API_URL}/rag/project/${currentProjectId}/search?q=${encodeURIComponent(query)}${crossParam}`)
        .then(res => res.json())
        .then(data => {
            if (!data.results) {
                resultsList.innerHTML = '<div style="color:#c0392b;">Arama sonucu alınamadı.</div>';
                return;
            }
            ragSearchResults = data.results;
            ragSearchBestScore = Number(data.best_score || 0);
            renderRagSearchResults();
        })
        .catch(err => {
            resultsList.innerHTML = `<div style="color:#c0392b;">Hata: ${err.message}</div>`;
        });
}

function clearRagSearchResults() {
    ragSearchResults = [];
    ragSearchBestScore = 0;
    ragSelectedFunctionIds.clear();
    ragSelectedDocumentKeys.clear();
    const resultsContainer = document.getElementById('ragSearchResults');
    const resultsList = document.getElementById('ragSearchResultsList');
    if (resultsContainer) resultsContainer.style.display = 'none';
    if (resultsList) resultsList.innerHTML = '';
}

function clearRagSelection() {
    ragSelectedFunctionIds.clear();
    ragSelectedDocumentKeys.clear();
    renderRagSearchResults();
}

function selectAllRagResults() {
    ragSearchResults.forEach(r => {
        const isDoc = (r && (r.result_type || 'function') === 'document');
        if (r && r.id && !isDoc) {
            ragSelectedFunctionIds.add(r.id);
        }
        if (r && isDoc) {
            ragSelectedDocumentKeys.add(_docSelectionKey(r.file_name || '', r.doc_chunk_index || 0, r.project_id));
        }
    });
    renderRagSearchResults();
}

function toggleRagSelection(functionId) {
    if (ragSelectedFunctionIds.has(functionId)) {
        ragSelectedFunctionIds.delete(functionId);
    } else {
        ragSelectedFunctionIds.add(functionId);
    }
    renderRagSearchResults();
}

function toggleRagDocSelection(fileName, chunkIndex, projectId) {
    const key = _docSelectionKey(fileName, chunkIndex, projectId);
    if (ragSelectedDocumentKeys.has(key)) {
        ragSelectedDocumentKeys.delete(key);
    } else {
        ragSelectedDocumentKeys.add(key);
    }
    renderRagSearchResults();
}

function renderRagSearchResults() {
    const resultsList = document.getElementById('ragSearchResultsList');
    if (!resultsList) return;

    if (!ragSearchResults || ragSearchResults.length === 0) {
        resultsList.innerHTML = '<div style="opacity:.7; font-size:13px;">Sonuç bulunamadı.</div>';
        return;
    }

    const bestScore = ragSearchBestScore || Math.max(...ragSearchResults.map(r => Number(r.score) || 0));
    const lowConfidence = bestScore < 0.25;

    resultsList.innerHTML = (lowConfidence ?
        '<div style="color:#c0392b; margin-bottom:8px; font-size:13px;">Bu arama için yeterli bağlam bulunamadı. Lütfen daha genel ya da farklı bir arama yapın.</div>' :
        '') +
        ragSearchResults.map(r => {
            const resultType = r.result_type || 'function';
            const isDoc = resultType === 'document';
            const isSource = resultType === 'source_file';
            const qualified = r.class_name ? `${r.class_name}.${r.function_name}` : r.function_name;
            const selected = !!r.id && ragSelectedFunctionIds.has(r.id);
            const docSelected = isDoc && ragSelectedDocumentKeys.has(_docSelectionKey(r.file_name || '', r.doc_chunk_index || 0, r.project_id));
            const score = r.score != null ? ` (score: ${Number(r.score).toFixed(3)})` : '';
            const projectLabel = r.project_name
                ? `<span class="rag-project-badge" title="Proje">📁 ${r.project_name}</span>`
                : '';
            const typeLabel = isSource
                ? '<span class="rag-type-badge">kaynak dosya</span>'
                : (isDoc ? '<span class="rag-type-badge">doküman</span>' : '');
            let actionBtn = '';
            if (isDoc) {
                actionBtn = `<button class="btn btn-sm" onclick='toggleRagDocSelection(${JSON.stringify(r.file_name || '')}, ${Number(r.doc_chunk_index || 0)}, ${r.project_id == null ? 'null' : Number(r.project_id)})'>${docSelected ? '✓ Seçili Dok.' : 'Dokümanı Seç'}</button>`;
            } else if (!isSource && r.id) {
                actionBtn = `<button class="btn btn-sm" onclick="toggleRagSelection(${r.id})">${selected ? '✓ Seçili' : 'Seç'}</button>`;
            }
            return `
                <div class="rag-result-item">
                    <div class="rag-result-meta">
                        <div><strong>${qualified}</strong>${score} ${projectLabel} ${typeLabel}</div>
                        ${actionBtn}
                    </div>
                    <p style="margin:4px 0 0 0;" title="${r.file_name || ''}">Dosya: ${r.file_name || 'bilinmiyor'}</p>
                    ${r.ai_summary ? `<p style="margin:4px 0 0 0; color:#555;">${isSource ? 'Kod' : 'Özet'}: ${r.ai_summary}</p>` : ''}
                </div>
            `;
        }).join('');
}

function askAiWithRagSelection() {
    if (!ragSelectedFunctionIds.size && !ragSelectedDocumentKeys.size) {
        showError('Seçim Yok', 'Önce en az bir fonksiyon veya doküman sonucu seçin.');
        return;
    }

    // If there is text in the chat input, keep it; otherwise use a default prompt
    const input = document.getElementById('chatInput');

    const selectedNames = Array.from(ragSelectedFunctionIds).map(id => {
        const r = ragSearchResults.find(x => x.id === id);
        if (!r) return null;
        return r.class_name ? `${r.class_name}.${r.function_name}` : r.function_name;
    }).filter(Boolean);

    const selectedDocs = Array.from(ragSelectedDocumentKeys)
        .map(_docSelectionFromKey)
        .filter(Boolean)
        .map(d => d.file_name);

    if (input && !input.value.trim()) {
        const parts = [];
        if (selectedNames.length > 0) {
            parts.push(`fonksiyonlar: ${selectedNames.join(', ')}`);
        }
        if (selectedDocs.length > 0) {
            parts.push(`dokümanlar: ${selectedDocs.join(', ')}`);
        }
        input.value = parts.length > 0
            ? `Bu seçilen kaynaklara göre açıkla: ${parts.join(' | ')}`
            : 'Bu seçilen kaynaklar hakkında ne söyleyebilirsin?';
    }

    // Send message with selection context
    sendChatMessage();
}

function handleChatKeydown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendChatMessage();
    }
}

function _appendChatBubble(role, text) {
    const msgs = document.getElementById('chatMessages');
    if (!msgs) return null;

    const bubble = document.createElement('div');
    bubble.className = `chat-bubble chat-bubble-${role}`;
    bubble.textContent = text;
    msgs.appendChild(bubble);
    msgs.scrollTop = msgs.scrollHeight;
    return bubble;
}

function clearChatHistory() {
    chatHistory = [];
    clearChatAttachments();
    const msgs = document.getElementById('chatMessages');
    if (!msgs) return;
    msgs.innerHTML = `<div class="chat-bubble chat-bubble-assistant">Konuşma sıfırlandı. Yeni bir soru sorabilirsiniz.</div>`;
}

async function viewFunctionFromChat(functionId, projectId) {
    // GELIS38: general chat refs may point at another project; load it first.
    if (projectId != null && Number(projectId) !== Number(currentProjectId)) {
        await viewProject(Number(projectId));
    }

    // Switch to Functions tab
    switchTab('functions');

    // Give the tab + any lazy rendering time to complete
    const tryScroll = (attempts) => {
        const item = document.querySelector(`[data-func-id="${functionId}"]`);
        if (!item) {
            if (attempts > 0) setTimeout(() => tryScroll(attempts - 1), 150);
            return;
        }

        // Expand parent class-content and package-content (they start collapsed)
        let el = item.parentElement;
        while (el) {
            if (el.classList.contains('class-content')) {
                el.style.display = 'block';
                // Update the class header arrow indicator
                const hdr = el.previousElementSibling;
                if (hdr && hdr.classList.contains('class-header')) {
                    const arrow = hdr.querySelector('span');
                    if (arrow) arrow.textContent = '▼';
                }
            }
            if (el.classList.contains('package-content')) {
                el.style.display = 'block';
                // Update the package header arrow indicator
                const hdr = el.previousElementSibling;
                if (hdr && hdr.classList.contains('package-header')) {
                    hdr.innerHTML = hdr.innerHTML.replace('▶', '▼');
                }
            }
            el = el.parentElement;
        }

        // Scroll and highlight
        item.scrollIntoView({ behavior: 'smooth', block: 'center' });
        item.style.outline = '3px solid #3498db';
        item.style.borderRadius = '4px';
        item.style.transition = 'outline 0.5s';
        setTimeout(() => {
            item.style.outline = '';
        }, 2200);
    };

    setTimeout(() => tryScroll(10), 200);
}

function viewDocumentFromChat(fileName, pageStart, projectId) {
    const pid = projectId == null ? currentProjectId : projectId;
    if (!pid) return;
    let url = `${API_URL}/projects/${pid}/docs/file/${encodeURIComponent(fileName)}`;
    if (fileName.toLowerCase().endsWith('.pdf') && pageStart) {
        url += `#page=${pageStart}`;
    }
    window.open(url, '_blank');
}


async function _consumeChatStream(response, msgs, replyBubble) {
    // GELIS36: shared SSE reader used by project chat and general chat.
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let replyText = '';
    let streamDone = false;
    let currentEvent = 'message';
    let refs = [];
    let streamError = null;

    try {
        while (!streamDone) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });

            const lines = buffer.split('\n');
            buffer = lines.pop(); // Last partial line stays in buffer

            for (const line of lines) {
                if (line.startsWith('event:')) {
                    currentEvent = line.slice(6).trim();
                    continue;
                }
                if (!line.startsWith('data:')) continue;

                // NO trim — preserve leading spaces (they are part of LLM word tokens)
                const chunk = line.slice(5);

                if (currentEvent === 'refs') {
                    try { refs = JSON.parse(chunk); } catch (e) { }
                    currentEvent = 'message';
                    continue;
                }

                // GELIS25: rate-limit beklemesi bildirimi.
                if (currentEvent === 'status') {
                    let statusMessage = chunk;
                    try {
                        const status = JSON.parse(chunk);
                        statusMessage = status.message || chunk;
                    } catch (e) { }
                    if (statusMessage && !replyText) {
                        replyBubble.textContent = `⏳ ${statusMessage}`;
                        msgs.scrollTop = msgs.scrollHeight;
                    }
                    currentEvent = 'message';
                    continue;
                }

                // GELIS25: ayrıntılı hata + kalan bekleme süresi.
                if (currentEvent === 'error') {
                    let errorMessage = chunk;
                    let retryAfter = null;
                    try {
                        const errorPayload = JSON.parse(chunk);
                        errorMessage = errorPayload.error || chunk;
                        retryAfter = errorPayload.retry_after_seconds;
                    } catch (e) { }
                    streamError = { message: errorMessage, retryAfter };
                    currentEvent = 'message';
                    continue;
                }

                if (chunk === '[DONE]') {
                    streamDone = true;
                    break;
                }
                // Unescape newlines (backend sends \n as literal \\n)
                const token = chunk.replace(/\\n/g, '\n');
                replyText += token;
                replyBubble.textContent = replyText;
                msgs.scrollTop = msgs.scrollHeight;
            }
        }
    } catch (streamErr) {
        if (!replyText) throw streamErr;
    } finally {
        replyBubble.classList.remove('chat-cursor');

        if (streamError) {
            const retryHint = _retryHint(streamError);
            const errorText = `⚠️ Hata: ${streamError.message}${retryHint}`;
            replyText = replyText ? `${replyText}\n\n${errorText}` : errorText;
            replyBubble.textContent = replyText;
        }

        // Render Markdown after stream completes
        if (replyText) {
            _renderAssistantMarkdown(replyBubble, replyText);

            // GELIS29: per-message Markdown download
            const actionsEl = document.createElement('div');
            actionsEl.className = 'chat-msg-actions';
            const mdBtn = document.createElement('button');
            mdBtn.type = 'button';
            mdBtn.className = 'chat-md-btn';
            mdBtn.textContent = '📥 MD';
            mdBtn.title = 'Bu yanıtı Markdown olarak indir';
            mdBtn.onclick = () => downloadMessageMarkdown(replyText, undefined, refs);
            actionsEl.appendChild(mdBtn);
            replyBubble.appendChild(actionsEl);
        }

        // Render reference function chips
        if (refs.length > 0) {
            const refsEl = document.createElement('div');
            refsEl.className = 'chat-refs';
            refsEl.innerHTML = '<span class="chat-refs-label">📎 Kaynaklar:</span> ' +
                refs.map(r => {
                    const refType = r.type || 'function';
                    if (refType === 'document') {
                        const label = r.name || r.file || 'Doküman';
                        const shortName = label.split('/').pop();
                        const location = r.location || `chunk ${Number(r.chunk_index || 0)}`;
                        const pageStart = r.page_start || '';
                        return `<span class="chat-ref-chip" onclick="viewDocumentFromChat(this.getAttribute('data-filename'), this.getAttribute('data-page'), this.getAttribute('data-project'))" data-filename="${_escapeHtml(label)}" data-page="${pageStart}" data-project="${r.project_id == null ? '' : Number(r.project_id)}" title="${_escapeHtml(label)}\n${_escapeHtml(location)}">📄 ${_escapeHtml(shortName)} (${_escapeHtml(location)})</span>`;
                    }

                    if (refType === 'attachment') {
                        const label = r.name || r.file || 'Dosya';
                        return `<span class="chat-ref-chip chat-ref-attachment" title="Sohbete yüklenen dosya: ${_escapeHtml(label)}">📎 ${_escapeHtml(label)}</span>`;
                    }

                    const shortName = (r.name || '').split('.').pop();
                    return `<span class="chat-ref-chip" onclick="viewFunctionFromChat(${r.id}, ${r.project_id == null ? 'null' : Number(r.project_id)})" title="${_escapeHtml(r.name || '')}\n${_escapeHtml(r.file || '')}">${_escapeHtml(shortName)}</span>`;
                }).join('');
            msgs.appendChild(refsEl);
            msgs.scrollTop = msgs.scrollHeight;
        }
    }

    return { replyText, refs };
}

async function sendChatMessage() {
    if (chatStreaming) return;
    if (!currentProjectId) return;

    const input = document.getElementById('chatInput');
    const sendBtn = document.getElementById('chatSendBtn');
    if (!input) return;

    const text = input.value.trim();
    if (!text) return;

    input.value = '';
    chatStreaming = true;
    sendBtn.disabled = true;
    sendBtn.textContent = '⏳';

    // Show user bubble
    _appendChatBubble('user', text);

    // Show typing indicator
    const msgs = document.getElementById('chatMessages');
    const typingEl = document.createElement('div');
    typingEl.className = 'chat-bubble chat-bubble-assistant chat-typing';
    typingEl.innerHTML = '<span></span><span></span><span></span>';
    msgs.appendChild(typingEl);
    msgs.scrollTop = msgs.scrollHeight;

    // Build history for backend (last 8 messages = 4 turns)
    const historySlice = chatHistory.slice(-8);
    const attachmentsForMessage = chatAttachments.map(a => ({ id: a.id, name: a.name, size: a.size }));

    try {
        const payload = { message: text, history: historySlice };
        const crossProjectEl = document.getElementById('ragCrossProject');
        if (crossProjectEl && crossProjectEl.checked) {
            payload.cross_project = true;
        }
        if (attachmentsForMessage.length > 0) {
            payload.attachments = attachmentsForMessage.map(a => a.id);
        }
        if (ragSelectedFunctionIds.size > 0) {
            payload.context_function_ids = Array.from(ragSelectedFunctionIds);
        }
        if (ragSelectedDocumentKeys.size > 0) {
            payload.context_documents = Array.from(ragSelectedDocumentKeys)
                .map(_docSelectionFromKey)
                .filter(Boolean);
        }

        const response = await fetch(`${API_URL}/chat/project/${currentProjectId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            const err = await response.json().catch(() => ({ error: response.statusText }));
            typingEl.remove();
            _appendChatBubble('assistant', `⚠️ Hata: ${err.error || 'Sunucu hatası'}`);
            return;
        }

        // Remove typing indicator, create reply bubble
        typingEl.remove();
        const replyBubble = document.createElement('div');
        replyBubble.className = 'chat-bubble chat-bubble-assistant chat-cursor';
        replyBubble.textContent = '';
        msgs.appendChild(replyBubble);
        msgs.scrollTop = msgs.scrollHeight;

        const { replyText, refs } = await _consumeChatStream(response, msgs, replyBubble);

        // Store in history
        chatHistory.push({
            role: 'user',
            content: text,
            ts: Date.now(),
            attachments: attachmentsForMessage
        });
        chatHistory.push({
            role: 'assistant',
            content: replyText,
            ts: Date.now(),
            refs: refs
        });

    } catch (err) {
        typingEl.remove();
        _appendChatBubble('assistant', `⚠️ Bağlantı hatası: ${err.message}`);
    } finally {
        chatStreaming = false;
        sendBtn.disabled = false;
        sendBtn.textContent = '➤ Gönder';
        input.focus();
    }
}

// ============================================
// SECTION: General Chat (GELIS36)
// ============================================

function showGeneralChat() {
    showSection('generalChatSection');
    const input = document.getElementById('gcInput');
    if (input) input.focus();
}

function _appendGeneralChatBubble(role, text) {
    const msgs = document.getElementById('gcMessages');
    if (!msgs) return null;

    const bubble = document.createElement('div');
    bubble.className = `chat-bubble chat-bubble-${role}`;
    bubble.textContent = text;
    msgs.appendChild(bubble);
    msgs.scrollTop = msgs.scrollHeight;
    return bubble;
}

function clearGeneralChatHistory() {
    generalChatHistory = [];
    clearGeneralChatAttachments();
    clearGeneralRagSearchResults();
    const msgs = document.getElementById('gcMessages');
    if (!msgs) return;
    msgs.innerHTML = `<div class="chat-bubble chat-bubble-assistant">Konuşma sıfırlandı. Yeni bir soru sorabilirsiniz.</div>`;
}

function handleGeneralChatKeydown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendGeneralChatMessage();
    }
}

async function sendGeneralChatMessage() {
    if (generalChatStreaming) return;

    const input = document.getElementById('gcInput');
    const sendBtn = document.getElementById('gcSendBtn');
    const msgs = document.getElementById('gcMessages');
    if (!input || !msgs) return;

    const text = input.value.trim();
    if (!text) return;

    input.value = '';
    generalChatStreaming = true;
    if (sendBtn) {
        sendBtn.disabled = true;
        sendBtn.textContent = '⏳';
    }

    _appendGeneralChatBubble('user', text);

    const typingEl = document.createElement('div');
    typingEl.className = 'chat-bubble chat-bubble-assistant chat-typing';
    typingEl.innerHTML = '<span></span><span></span><span></span>';
    msgs.appendChild(typingEl);
    msgs.scrollTop = msgs.scrollHeight;

    const historySlice = generalChatHistory.slice(-8);
    const attachmentsForMessage = generalChatAttachments.map(a => ({ id: a.id, name: a.name, size: a.size }));

    try {
        const payload = {
            message: text,
            history: historySlice.map(h => ({ role: h.role, content: h.content }))
        };
        if (attachmentsForMessage.length > 0) {
            payload.attachments = attachmentsForMessage.map(a => a.id);
        }
        if (gcRagSelectedFunctionIds.size > 0) {
            payload.context_function_ids = Array.from(gcRagSelectedFunctionIds);
        }
        if (gcRagSelectedDocumentKeys.size > 0) {
            payload.context_documents = Array.from(gcRagSelectedDocumentKeys)
                .map(_docSelectionFromKey)
                .filter(Boolean);
        }

        const response = await fetch(`${API_URL}/chat/general`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            const err = await response.json().catch(() => ({ error: response.statusText }));
            typingEl.remove();
            _appendGeneralChatBubble('assistant', `⚠️ Hata: ${err.error || 'Sunucu hatası'}`);
            return;
        }

        typingEl.remove();
        const replyBubble = document.createElement('div');
        replyBubble.className = 'chat-bubble chat-bubble-assistant chat-cursor';
        replyBubble.textContent = '';
        msgs.appendChild(replyBubble);
        msgs.scrollTop = msgs.scrollHeight;

        const { replyText, refs } = await _consumeChatStream(response, msgs, replyBubble);

        generalChatHistory.push({
            role: 'user',
            content: text,
            ts: Date.now(),
            attachments: attachmentsForMessage
        });
        generalChatHistory.push({ role: 'assistant', content: replyText, ts: Date.now(), refs: refs });

    } catch (err) {
        typingEl.remove();
        _appendGeneralChatBubble('assistant', `⚠️ Bağlantı hatası: ${err.message}`);
    } finally {
        generalChatStreaming = false;
        if (sendBtn) {
            sendBtn.disabled = false;
            sendBtn.textContent = '➤ Gönder';
        }
        input.focus();
    }
}

// ------------------------------------------------------------------
// GELIS38: General chat RAG search (all accessible projects)
// ------------------------------------------------------------------

function runGeneralRagSearch() {
    const input = document.getElementById('gcRagSearchInput');
    const query = input ? input.value.trim() : '';
    if (!query) return;

    const resultsContainer = document.getElementById('gcRagSearchResults');
    const resultsList = document.getElementById('gcRagSearchResultsList');
    if (!resultsContainer || !resultsList) return;

    resultsContainer.style.display = 'block';
    resultsList.innerHTML = '<div style="opacity:.7; font-size:13px;">Aranıyor...</div>';

    gcRagSelectedFunctionIds.clear();
    gcRagSelectedDocumentKeys.clear();

    fetch(`${API_URL}/rag/general/search?q=${encodeURIComponent(query)}&include_source=1`)
        .then(res => res.json())
        .then(data => {
            if (!data.results) {
                resultsList.innerHTML = '<div style="color:#c0392b;">Arama sonucu alınamadı.</div>';
                return;
            }
            gcRagSearchResults = data.results;
            gcRagSearchBestScore = Number(data.best_score || 0);
            renderGeneralRagSearchResults();
        })
        .catch(err => {
            resultsList.innerHTML = `<div style="color:#c0392b;">Hata: ${err.message}</div>`;
        });
}

function clearGeneralRagSearchResults() {
    gcRagSearchResults = [];
    gcRagSearchBestScore = 0;
    gcRagSelectedFunctionIds.clear();
    gcRagSelectedDocumentKeys.clear();
    const resultsContainer = document.getElementById('gcRagSearchResults');
    const resultsList = document.getElementById('gcRagSearchResultsList');
    if (resultsContainer) resultsContainer.style.display = 'none';
    if (resultsList) resultsList.innerHTML = '';
}

function clearGeneralRagSelection() {
    gcRagSelectedFunctionIds.clear();
    gcRagSelectedDocumentKeys.clear();
    renderGeneralRagSearchResults();
}

function selectAllGeneralRagResults() {
    gcRagSearchResults.forEach(r => {
        const isDoc = (r && (r.result_type || 'function') === 'document');
        if (r && r.id && !isDoc) {
            gcRagSelectedFunctionIds.add(r.id);
        }
        if (r && isDoc) {
            gcRagSelectedDocumentKeys.add(_docSelectionKey(r.file_name || '', r.doc_chunk_index || 0, r.project_id));
        }
    });
    renderGeneralRagSearchResults();
}

function toggleGeneralRagSelection(functionId) {
    if (gcRagSelectedFunctionIds.has(functionId)) {
        gcRagSelectedFunctionIds.delete(functionId);
    } else {
        gcRagSelectedFunctionIds.add(functionId);
    }
    renderGeneralRagSearchResults();
}

function toggleGeneralRagDocSelection(fileName, chunkIndex, projectId) {
    const key = _docSelectionKey(fileName, chunkIndex, projectId);
    if (gcRagSelectedDocumentKeys.has(key)) {
        gcRagSelectedDocumentKeys.delete(key);
    } else {
        gcRagSelectedDocumentKeys.add(key);
    }
    renderGeneralRagSearchResults();
}

function renderGeneralRagSearchResults() {
    const resultsList = document.getElementById('gcRagSearchResultsList');
    if (!resultsList) return;

    if (!gcRagSearchResults || gcRagSearchResults.length === 0) {
        resultsList.innerHTML = '<div style="opacity:.7; font-size:13px;">Sonuç bulunamadı.</div>';
        return;
    }

    const bestScore = gcRagSearchBestScore || Math.max(...gcRagSearchResults.map(r => Number(r.score) || 0));
    const lowConfidence = bestScore < 0.25;

    resultsList.innerHTML = (lowConfidence ?
        '<div style="color:#c0392b; margin-bottom:8px; font-size:13px;">Bu arama için yeterli bağlam bulunamadı. Lütfen daha genel ya da farklı bir arama yapın.</div>' :
        '') +
        gcRagSearchResults.map(r => {
            const resultType = r.result_type || 'function';
            const isDoc = resultType === 'document';
            const isSource = resultType === 'source_file';
            const qualified = r.class_name ? `${r.class_name}.${r.function_name}` : r.function_name;
            const selected = !!r.id && gcRagSelectedFunctionIds.has(r.id);
            const docSelected = isDoc && gcRagSelectedDocumentKeys.has(_docSelectionKey(r.file_name || '', r.doc_chunk_index || 0, r.project_id));
            const score = r.score != null ? ` (score: ${Number(r.score).toFixed(3)})` : '';
            const projectLabel = r.project_name
                ? `<span class="rag-project-badge" title="Proje">📁 ${r.project_name}</span>`
                : '';
            const typeLabel = isSource
                ? '<span class="rag-type-badge">kaynak dosya</span>'
                : (isDoc ? '<span class="rag-type-badge">doküman</span>' : '');
            let actionBtn = '';
            if (isDoc) {
                actionBtn = `<button class="btn btn-sm" onclick='toggleGeneralRagDocSelection(${JSON.stringify(r.file_name || '')}, ${Number(r.doc_chunk_index || 0)}, ${r.project_id == null ? 'null' : Number(r.project_id)})'>${docSelected ? '✓ Seçili Dok.' : 'Dokümanı Seç'}</button>`;
            } else if (!isSource && r.id) {
                actionBtn = `<button class="btn btn-sm" onclick="toggleGeneralRagSelection(${r.id})">${selected ? '✓ Seçili' : 'Seç'}</button>`;
            }
            return `
                <div class="rag-result-item">
                    <div class="rag-result-meta">
                        <div><strong>${qualified}</strong>${score} ${projectLabel} ${typeLabel}</div>
                        ${actionBtn}
                    </div>
                    <p style="margin:4px 0 0 0;" title="${r.file_name || ''}">Dosya: ${r.file_name || 'bilinmiyor'}</p>
                    ${r.ai_summary ? `<p style="margin:4px 0 0 0; color:#555;">${isSource ? 'Kod' : 'Özet'}: ${r.ai_summary}</p>` : ''}
                </div>
            `;
        }).join('');
}

function askAiWithGeneralRagSelection() {
    if (!gcRagSelectedFunctionIds.size && !gcRagSelectedDocumentKeys.size) {
        showError('Seçim Yok', 'Önce en az bir fonksiyon veya doküman sonucu seçin.');
        return;
    }

    const input = document.getElementById('gcInput');

    const selectedNames = Array.from(gcRagSelectedFunctionIds).map(id => {
        const r = gcRagSearchResults.find(x => x.id === id);
        if (!r) return null;
        return r.class_name ? `${r.class_name}.${r.function_name}` : r.function_name;
    }).filter(Boolean);

    const selectedDocs = Array.from(gcRagSelectedDocumentKeys)
        .map(_docSelectionFromKey)
        .filter(Boolean)
        .map(d => d.file_name);

    if (input && !input.value.trim()) {
        const parts = [];
        if (selectedNames.length > 0) {
            parts.push(`fonksiyonlar: ${selectedNames.join(', ')}`);
        }
        if (selectedDocs.length > 0) {
            parts.push(`dokümanlar: ${selectedDocs.join(', ')}`);
        }
        input.value = parts.length > 0
            ? `Bu seçilen kaynaklara göre açıkla: ${parts.join(' | ')}`
            : 'Bu seçilen kaynaklar hakkında ne söyleyebilirsin?';
    }

    sendGeneralChatMessage();
}

// ------------------------------------------------------------------
// GELIS38: General chat Markdown export
// ------------------------------------------------------------------

async function downloadGeneralChatMarkdown() {
    if (!generalChatHistory.length) {
        showError('Boş Sohbet', 'İndirilecek sohbet geçmişi yok.');
        return;
    }

    const lines = [];
    lines.push('# Sohbet Geçmişi – Tüm Projeler');
    lines.push('');
    lines.push(`> Dışa aktarma: ${new Date().toLocaleString('tr-TR')}`);
    lines.push('');

    if (generalChatAttachments.length) {
        lines.push('## Bu Sohbete Yüklenen Dosyalar');
        lines.push('');
        generalChatAttachments.forEach(item => {
            lines.push(`- \`${item.name}\` (${_formatBytes(item.size)})`);
        });
        lines.push('');
    }

    generalChatHistory.forEach((msg, idx) => {
        const isUser = msg.role === 'user';
        const ts = _markdownTimestamp(msg.ts);
        lines.push(`## ${isUser ? '👤 Kullanıcı' : '🤖 Asistan'}${ts ? ` — ${ts}` : ''}`);
        lines.push('');

        if (msg.attachments && msg.attachments.length) {
            lines.push(`**Ekli dosyalar:** ${msg.attachments.map(a => `\`${a.name}\``).join(', ')}`);
            lines.push('');
        }

        lines.push(String(msg.content || '').trim());
        lines.push('');

        if (msg.refs && msg.refs.length) {
            const refNames = msg.refs
                .map(r => r.name || r.file || '')
                .filter(Boolean)
                .map(name => `\`${name}\``);
            if (refNames.length) {
                lines.push(`**Kaynaklar:** ${refNames.join(', ')}`);
                lines.push('');
            }
        }

        if (idx < generalChatHistory.length - 1) {
            lines.push('---');
            lines.push('');
        }
    });

    const allRefs = [];
    generalChatHistory.forEach(msg => {
        if (msg.refs && msg.refs.length) allRefs.push(...msg.refs);
    });
    const refLines = await _buildReferencesSection(allRefs);
    if (refLines.length) {
        lines.push(...refLines);
    }

    const stamp = new Date().toISOString().slice(0, 10);
    _downloadMarkdownFile(lines.join('\n'), `genel-sohbet-${stamp}.md`);
}

// ------------------------------------------------------------------
// GELIS38: General chat expand / fullscreen
// ------------------------------------------------------------------

function _getGeneralChatContainer() {
    return document.getElementById('gcContainer');
}

function _updateGeneralChatLayoutButtons() {
    const expandBtn = document.getElementById('gcExpandBtn');
    const fullscreenBtn = document.getElementById('gcFullscreenBtn');
    const container = _getGeneralChatContainer();

    if (expandBtn) {
        expandBtn.textContent = gcChatExpanded ? '↩ Normal Görünüm' : '⤢ Sohbeti Genişlet';
    }

    if (fullscreenBtn) {
        const isContainerFullscreen = !!container && document.fullscreenElement === container;
        fullscreenBtn.textContent = isContainerFullscreen ? '🗗 Tam Ekrandan Çık' : '🖥 Tam Ekran';
    }
}

function toggleGeneralChatExpanded() {
    const container = _getGeneralChatContainer();
    if (!container) return;

    gcChatExpanded = !gcChatExpanded;
    container.classList.toggle('chat-expanded', gcChatExpanded);

    const msgs = document.getElementById('gcMessages');
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
    _updateGeneralChatLayoutButtons();
}

async function toggleGeneralChatFullscreen() {
    const container = _getGeneralChatContainer();
    if (!container) return;

    try {
        if (document.fullscreenElement === container) {
            await document.exitFullscreen();
        } else {
            await container.requestFullscreen();
        }
    } catch (err) {
        console.warn('Fullscreen unsupported or blocked:', err);
    }

    _updateGeneralChatLayoutButtons();
}

document.addEventListener('fullscreenchange', _updateGeneralChatLayoutButtons);

async function deleteProject(projectId) {
    if (!confirm('Bu projeyi silmek istediğinizden emin misiniz?')) return;

    try {
        const response = await fetch(`${API_URL}/projects/${projectId}`, { method: 'DELETE' });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Silme işlemi başarısız');
        }

        showSuccess('Başarılı', 'Proje silindi');
        loadProjects(); // Refresh project list
    } catch (error) {
        showError('Silme Hatası', 'Proje silinirken hata oluştu: ' + error.message);
    }
}

function showUpload() {
    showSection('uploadSection');
    switchUploadMode('zip');  // Default to ZIP upload
}

function switchUploadMode(mode) {
    const zipForm = document.getElementById('uploadForm');
    const gitForm = document.getElementById('gitImportForm');
    const zipTab = document.getElementById('zipUploadTab');
    const gitTab = document.getElementById('gitImportTab');

    if (mode === 'zip') {
        zipForm.style.display = 'block';
        gitForm.style.display = 'none';
        zipTab.style.background = '#3498db';
        zipTab.style.color = 'white';
        gitTab.style.background = '';
        gitTab.style.color = '';
    } else {
        zipForm.style.display = 'none';
        gitForm.style.display = 'block';
        zipTab.style.background = '';
        zipTab.style.color = '';
        gitTab.style.background = '#3498db';
        gitTab.style.color = 'white';
    }
}

function showSettings() {
    showSection('settingsSection');
    loadSettings();
}

function showReport() {
    showSection('reportSection');
    loadReport();
    // Render analysis monitor to show active AI jobs
    if (typeof renderAnalysisMonitor === 'function') {
        renderAnalysisMonitor();
    }
}

function showAiJobs() {
    console.log('[DEBUG] showAiJobs called');
    console.log('[DEBUG] showAiJobs: analysisJobs defined =', typeof analysisJobs !== 'undefined');
    console.log('[DEBUG] showAiJobs: renderAnalysisMonitor defined =', typeof renderAnalysisMonitor !== 'undefined');
    console.log('[DEBUG] showAiJobs: window.pollAnalysisTask defined =', typeof window.pollAnalysisTask !== 'undefined');
    showSection('aiJobsSection');
    
    // Ensure analysisJobs is available
    if (typeof analysisJobs === 'undefined') {
        console.log('[DEBUG] showAiJobs: analysisJobs not defined yet');
        return;
    }
    
    console.log('[DEBUG] showAiJobs: analysisJobs initial size =', analysisJobs.size);
    
    // Fetch active tasks from backend and populate analysisJobs
    fetch(`${API_URL}/analysis/active-tasks`)
        .then(r => r.json())
        .then(data => {
            console.log('[DEBUG] showAiJobs: active tasks from backend:', data);
            if (data.tasks && data.tasks.length > 0) {
                data.tasks.forEach(task => {
                    if (!analysisJobs.has(task.task_id)) {
                        const job = {
                            taskId: task.task_id,
                            label: task.task_id,
                            status: task.status || 'started',
                            progress: task.progress || 0,
                            current_step: task.current_step || 'Analiz ediliyor...',
                            metrics: task.metrics || {},
                            createdAt: task.started_at ? new Date(task.started_at).getTime() : Date.now(),
                            retentionMs: 45000,
                            notFoundCount: 0,
                            errorCount: 0,
                            pollTimer: null,
                        };
                        analysisJobs.set(task.task_id, job);
                        // Start polling for this job
                        if (typeof window.pollAnalysisTask === 'function') {
                            window.pollAnalysisTask(task.task_id);
                        }
                    }
                });
            }
            console.log('[DEBUG] showAiJobs: analysisJobs size after fetch =', analysisJobs.size);
            if (typeof renderAnalysisMonitor === 'function') {
                console.log('[DEBUG] showAiJobs: calling renderAnalysisMonitor');
                renderAnalysisMonitor();
            }
        })
        .catch(err => {
            console.error('[DEBUG] showAiJobs: error fetching active tasks:', err);
            if (typeof renderAnalysisMonitor === 'function') {
                renderAnalysisMonitor();
            }
        });
    
    // Also fetch global AI stats
    fetch(`${API_URL}/analysis/global-ai-stats`)
        .then(r => r.json())
        .then(stats => {
            const statsEl = document.getElementById('globalAiJobsStats');
            if (statsEl) {
                statsEl.innerHTML = `
                    <strong>Toplam AI Çağrısı:</strong> ${stats.total_ai_calls || 0} |
                    <strong>Toplam Token:</strong> ${stats.total_ai_prompt_tokens || 0} + ${stats.total_ai_completion_tokens || 0} |
                    <strong>Toplam Süre:</strong> ${formatDuration(stats.total_ai_duration_seconds || 0)} |
                    <strong>Ort. Süre:</strong> ${formatDuration(stats.total_avg_duration_seconds || 0)} |
                    <strong>Son Çağrı:</strong> ${stats.last_ai_call ? new Date(stats.last_ai_call).toLocaleTimeString('tr-TR') : '-'}
                `;
            }
        })
        .catch(err => console.error('Global AI stats error:', err));
    
    // Fetch recent AI files
    fetch(`${API_URL}/analysis/recent-files?limit=20`)
        .then(r => r.json())
        .then(data => {
            const container = document.getElementById('recentAiFilesList');
            if (!container) return;
            
            if (!data.files || data.files.length === 0) {
                container.innerHTML = '<div style="color:#7f8c8d; padding:12px;">Henüz işlenmiş dosya yok.</div>';
                return;
            }
            
            container.innerHTML = data.files.map(file => {
                const date = file.analyzed_at ? new Date(file.analyzed_at).toLocaleString('tr-TR') : '-';
                return `
                <div onclick="showFunctionDetails(${file.function_id})" 
                     style="background:white; border:1px solid #e4ecf5; border-radius:4px; padding:10px; font-size:13px; cursor:pointer; transition:all 0.2s;"
                     onmouseover="this.style.borderColor='#3498db'; this.style.boxShadow='0 2px 8px rgba(52,152,219,0.2)';"
                     onmouseout="this.style.borderColor='#e4ecf5'; this.style.boxShadow='none';">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div style="font-weight:bold; color:#2c3e50;">${file.class_name ? file.class_name + '.' : ''}${file.function_name}</div>
                        <div style="font-size:11px; color:#95a5a6;">${date}</div>
                    </div>
                    <div style="color:#7f8c8d; font-size:12px; margin-top:4px;">📁 ${file.project_name} / ${file.file_name}</div>
                    <div style="color:#555; margin-top:6px; font-size:12px;">${file.ai_summary || '(özet yok)'}</div>
                </div>
            `}).join('');
        })
        .catch(err => console.error('Recent files error:', err));
}

function formatDuration(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '-';
    const value = Number(seconds);
    if (value < 60) return `${value.toFixed(1)} sn`;
    const minutes = Math.floor(value / 60);
    const remaining = Math.round(value % 60);
    return `${minutes} dk ${remaining} sn`;
}

// ============================================
// SECTION: Upload & Analysis
// ============================================

let uploadPolling = null;
let analysisPolling = null;
let reanalysisPolling = null;
let aiPolling = null;

async function pollUploadProgress(taskId, projectId) {
    const progressBar = document.getElementById('uploadProgressBar');
    const progressText = document.getElementById('uploadProgressText');
    const progressDetails = document.getElementById('uploadProgressDetails');

    const poll = async () => {
        try {
            const response = await fetch(`${API_URL}/projects/progress/${taskId}`);

            if (!response.ok) {
                clearInterval(uploadPolling);
                return;
            }

            const progress = await response.json();

            // Update progress bar
            if (progressBar) {
                progressBar.style.width = `${progress.progress}%`;
                progressBar.textContent = `${progress.progress}%`;
            }

            // Update status text
            if (progressText) {
                progressText.textContent = progress.current_step || 'İşleniyor...';
            }

            // Update details list
            if (progressDetails && progress.details && progress.details.length > 0) {
                const lastDetails = progress.details.slice(-5); // Show last 5 details
                progressDetails.innerHTML = lastDetails.map(detail =>
                    `<div class="progress-detail">• ${detail.message}</div>`
                ).join('');
                // Auto-scroll to bottom
                progressDetails.scrollTop = progressDetails.scrollHeight;
            }

            // Check if completed
            if (progress.status === 'completed') {
                clearInterval(uploadPolling);

                // Start analysis with its own progress task
                progressText.textContent = 'Kod analizi başlatılıyor...';
                startAnalysisWithProgress(projectId);
            } else if (progress.status === 'failed') {
                clearInterval(uploadPolling);
                showError('Yükleme Başarısız', progress.current_step || 'Bilinmeyen hata');
                document.getElementById('uploadProgress').style.display = 'none';
            }
        } catch (error) {
            console.error('Progress polling error:', error);
        }
    };

    // Poll every 1500ms to reduce backend load
    uploadPolling = setInterval(poll, 1500);
    poll(); // Initial call
}

// Reanalyze an existing project
async function reanalyzeProject(projectId) {
    const confirmed = confirm('Projeyi tekrar analiz etmek istiyor musunuz? Mevcut bağımlılık bilgileri yenilenecektir.');
    if (!confirmed) return;

    // Show progress UI
    document.getElementById('uploadProgress').style.display = 'block';
    const progressBar = document.getElementById('uploadProgressBar');
    const progressText = document.getElementById('uploadProgressText');
    const progressDetails = document.getElementById('uploadProgressDetails');
    const progressTitle = document.querySelector('#uploadProgress h3');

    if (progressTitle) {
        progressTitle.textContent = 'Tekrar Analiz İlerlemesi';
    }

    const analysisTaskId = (window.crypto && window.crypto.randomUUID)
        ? window.crypto.randomUUID()
        : `reanalysis-${Date.now()}-${Math.floor(Math.random() * 10000)}`;

    if (progressBar) {
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
    }
    if (progressText) {
        progressText.textContent = 'Tekrar analiz başlatılıyor...';
    }
    if (progressDetails) {
        progressDetails.innerHTML = '<div class="progress-detail">• Analiz görevi oluşturuluyor...</div>';
    }

    const poll = async () => {
        try {
            const response = await fetch(`${API_URL}/projects/progress/${analysisTaskId}`);
            if (!response.ok) return;

            const progress = await response.json();

            if (progressBar) {
                progressBar.style.width = `${progress.progress}%`;
                progressBar.textContent = `${progress.progress}%`;
            }

            if (progressText) {
                progressText.textContent = progress.current_step || 'Analiz sürüyor...';
            }

            if (progressDetails && progress.details && progress.details.length > 0) {
                const lastDetails = progress.details.slice(-8);
                progressDetails.innerHTML = lastDetails.map(detail =>
                    `<div class="progress-detail">• ${detail.message}</div>`
                ).join('');
                progressDetails.scrollTop = progressDetails.scrollHeight;
            }

            if (progress.status === 'completed') {
                clearInterval(reanalysisPolling);
            }

            if (progress.status === 'failed') {
                clearInterval(reanalysisPolling);
            }
        } catch (error) {
            console.error('Reanalysis progress polling error:', error);
        }
    };

    reanalysisPolling = setInterval(poll, 1500);
    poll();

    try {
        const analysisResponse = await fetch(
            `${API_URL}/analysis/project/${projectId}?task_id=${encodeURIComponent(analysisTaskId)}`,
            { method: 'POST' }
        );
        const analysisResult = await analysisResponse.json();

        clearInterval(reanalysisPolling);

        if (!analysisResponse.ok) {
            throw new Error(analysisResult.error || 'Bilinmeyen analiz hatası');
        }

        showSuccess(
            'Tekrar Analiz Tamamlandı',
            `✓ Proje başarıyla tekrar analiz edildi!\n` +
            `${analysisResult.functions_found} fonksiyon bulundu.\n` +
            `Bağımlılıklar yenilendi.`
        );

        document.getElementById('uploadProgress').style.display = 'none';

        // Reload current project if it's being viewed
        if (currentProjectId === projectId) {
            viewProject(projectId);
        }
    } catch (analysisError) {
        clearInterval(reanalysisPolling);
        showError('Tekrar Analiz Hatası', 'Analiz sırasında hata: ' + analysisError.message);
        document.getElementById('uploadProgress').style.display = 'none';
    }
}

async function startAnalysisWithProgress(projectId) {
    const progressBar = document.getElementById('uploadProgressBar');
    const progressText = document.getElementById('uploadProgressText');
    const progressDetails = document.getElementById('uploadProgressDetails');
    const progressTitle = document.querySelector('#uploadProgress h3');

    if (progressTitle) {
        progressTitle.textContent = 'Analiz İlerlemesi';
    }

    const analysisTaskId = (window.crypto && window.crypto.randomUUID)
        ? window.crypto.randomUUID()
        : `analysis-${Date.now()}-${Math.floor(Math.random() * 10000)}`;

    if (progressBar) {
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
    }
    if (progressText) {
        progressText.textContent = 'Analiz görevi oluşturuluyor...';
    }
    if (progressDetails) {
        progressDetails.innerHTML = '<div class="progress-detail">• Analiz başlatılıyor...</div>';
    }

    const poll = async () => {
        try {
            const response = await fetch(`${API_URL}/projects/progress/${analysisTaskId}`);
            if (!response.ok) return;

            const progress = await response.json();

            if (progressBar) {
                progressBar.style.width = `${progress.progress}%`;
                progressBar.textContent = `${progress.progress}%`;
            }

            if (progressText) {
                progressText.textContent = progress.current_step || 'Analiz sürüyor...';
            }

            if (progressDetails && progress.details && progress.details.length > 0) {
                const lastDetails = progress.details.slice(-8);
                progressDetails.innerHTML = lastDetails.map(detail =>
                    `<div class="progress-detail">• ${detail.message}</div>`
                ).join('');
                progressDetails.scrollTop = progressDetails.scrollHeight;
            }

            if (progress.status === 'completed') {
                clearInterval(analysisPolling);
            }

            if (progress.status === 'failed') {
                clearInterval(analysisPolling);
            }
        } catch (error) {
            console.error('Analysis progress polling error:', error);
        }
    };

    analysisPolling = setInterval(poll, 1500);
    poll();

    try {
        const analysisResponse = await fetch(
            `${API_URL}/analysis/project/${projectId}?task_id=${encodeURIComponent(analysisTaskId)}`,
            { method: 'POST' }
        );
        const analysisResult = await analysisResponse.json();

        clearInterval(analysisPolling);

        if (!analysisResponse.ok) {
            throw new Error(analysisResult.error || 'Bilinmeyen analiz hatası');
        }

        showSuccess(
            'İşlem Tamamlandı',
            `✓ Proje yüklendi ve analiz edildi!\n` +
            `${analysisResult.functions_found} fonksiyon bulundu.\n` +
            `Atlanan (desteklenmeyen): ${analysisResult.files_skipped_unsupported || 0}`
        );

        document.getElementById('uploadForm').reset();
        document.getElementById('uploadProgress').style.display = 'none';
        loadProjects();
    } catch (analysisError) {
        clearInterval(analysisPolling);
        showError('Analiz Hatası', 'Analiz sırasında hata: ' + analysisError.message);
        document.getElementById('uploadProgress').style.display = 'none';
    }
}

document.getElementById('uploadForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();

    const name = document.getElementById('projectName').value;
    const desc = document.getElementById('projectDesc').value;
    const file = document.getElementById('projectFile').files[0];

    if (!file) {
        showError('Dosya Seçilmedi', 'Lütfen bir dosya seçin');
        return;
    }

    const formData = new FormData();
    formData.append('file', file);
    formData.append('name', name);
    formData.append('description', desc);

    try {
        // Show progress UI
        const progressSection = document.getElementById('uploadProgress');
        progressSection.style.display = 'block';

        const progressBar = document.getElementById('uploadProgressBar');
        const progressText = document.getElementById('uploadProgressText');
        const progressDetails = document.getElementById('uploadProgressDetails');
        const progressTitle = document.querySelector('#uploadProgress h3');
        if (progressTitle) progressTitle.textContent = 'Yükleme İlerlemesi';

        if (progressBar) {
            progressBar.style.width = '0%';
            progressBar.textContent = '0%';
        }
        if (progressText) progressText.textContent = 'Yükleme başlatılıyor...';
        if (progressDetails) progressDetails.innerHTML = '';

        // Start upload
        const response = await fetch(`${API_URL}/projects/upload`, {
            method: 'POST',
            body: formData
        });

        const result = await response.json();

        if (response.ok && result.task_id) {
            // Start polling for progress
            pollUploadProgress(result.task_id, result.project_id);
        } else {
            showError('Yükleme Hatası', 'Hata: ' + (result.error || 'Bilinmeyen hata'));
            progressSection.style.display = 'none';
        }
    } catch (error) {
        showError('Yükleme Hatası', 'Yükleme hatası oluştu: ' + error);
        document.getElementById('uploadProgress').style.display = 'none';
    }
});

// Git Repository Import Handler
document.getElementById('gitImportForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();

    const repoUrl = document.getElementById('gitRepoUrl').value.trim();
    const branch = document.getElementById('gitBranch').value.trim() || 'main';
    const projectName = document.getElementById('gitProjectName').value.trim();
    const projectDesc = document.getElementById('gitProjectDesc').value.trim();

    if (!repoUrl || !projectName) {
        showError('Gerekli Alan Eksik', 'Git URL ve Proje Adı gereklidir');
        return;
    }

    try {
        // Show progress UI
        const progressSection = document.getElementById('uploadProgress');
        progressSection.style.display = 'block';

        const progressBar = document.getElementById('uploadProgressBar');
        const progressText = document.getElementById('uploadProgressText');
        const progressDetails = document.getElementById('uploadProgressDetails');
        const progressTitle = document.querySelector('#uploadProgress h3');
        if (progressTitle) progressTitle.textContent = 'Git Clone ve Analiz İlerlemesi';

        if (progressBar) {
            progressBar.style.width = '0%';
            progressBar.textContent = '0%';
        }
        if (progressText) progressText.textContent = 'Repository klonlanıyor...';
        if (progressDetails) progressDetails.innerHTML = '';

        // Start Git import
        const response = await fetch(`${API_URL}/projects/import-git`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                url: repoUrl,
                branch: branch,
                name: projectName,
                description: projectDesc
            })
        });

        const result = await response.json();

        if (response.ok && result.task_id) {
            // Start polling for progress
            pollUploadProgress(result.task_id, result.project_id);
        } else {
            showError('Git Import Hatası', 'Hata: ' + (result.error || 'Bilinmeyen hata'));
            progressSection.style.display = 'none';
        }
    } catch (error) {
        showError('Git Import Hatası', 'Hata oluştu: ' + error.message);
        document.getElementById('uploadProgress').style.display = 'none';
    }
});

// ============================================
// SECTION: Diagram
// ============================================

async function loadDiagramData() {
    try {
        const container = document.getElementById('diagramContainer');
        if (!container || !currentProjectId) return;

        // Check if Cytoscape is loaded
        if (typeof cytoscape === 'undefined') {
            console.error('Cytoscape library not loaded. Waiting...');
            // Wait for Cytoscape to load
            await new Promise(resolve => {
                const checkInterval = setInterval(() => {
                    if (typeof cytoscape !== 'undefined') {
                        clearInterval(checkInterval);
                        resolve();
                    }
                }, 100);
                setTimeout(() => clearInterval(checkInterval), 5000); // 5 second timeout
            });
        }

        const response = await fetch(`${API_URL}/diagram/project/${currentProjectId}/`);
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        const data = await response.json();
        const validNodeIds = new Set(data.nodes.map(node => node.id.toString()));

        cy = cytoscape({
            container: container,
            elements: [
                ...data.nodes.map(node => ({
                    data: {
                        id: node.id.toString(),
                        label: node.label,
                        type: node.type,
                        summary: node.summary,
                        is_external: !!node.is_external,
                        external_source: node.external_source || ''
                    },
                    classes: (node.is_entry_point ? 'entry ' : '') + (node.type || '') + (node.is_external ? ' external-node' : '')
                })),
                ...data.edges
                    // Filter out edges with nonexistent nodes (defensive check)
                    .filter(edge => validNodeIds.has(edge.from.toString()) && validNodeIds.has(edge.to.toString()))
                    .map(edge => ({
                        data: {
                            source: edge.from.toString(),
                            target: edge.to.toString(),
                            call_type: edge.call_type || ''
                        },
                        classes: edge.call_type === 'external_call' ? 'external-edge' : ''
                    }))
            ],
            style: [
                {
                    selector: 'node',
                    style: {
                        'content': 'data(label)',
                        'text-valign': 'center',
                        'text-halign': 'center',
                        'background-color': '#3498db',
                        'color': '#fff',
                        'padding': '10px',
                        'border-width': '2px',
                        'border-color': '#2c3e50',
                        'font-size': '12px',
                        'width': '150px',
                        'height': '100px'
                    }
                },
                {
                    selector: 'node.entry',
                    style: {
                        'background-color': '#27ae60'
                    }
                },
                {
                    selector: 'node.class',
                    style: {
                        'background-color': '#e74c3c'
                    }
                },
                {
                    selector: 'node.external-node',
                    style: {
                        'background-color': '#8e44ad',
                        'border-style': 'dashed',
                        'border-color': '#6c3483'
                    }
                },
                {
                    selector: 'edge',
                    style: {
                        'line-color': '#95a5a6',
                        'target-arrow-color': '#95a5a6',
                        'target-arrow-shape': 'triangle',
                        'curve-style': 'bezier',
                        'width': 2
                    }
                },
                {
                    selector: 'edge.external-edge',
                    style: {
                        'line-color': '#8e44ad',
                        'target-arrow-color': '#8e44ad',
                        'line-style': 'dashed'
                    }
                },
                {
                    selector: 'node:selected',
                    style: {
                        'background-color': '#f39c12',
                        'border-width': '3px'
                    }
                }
            ],
            layout: {
                name: 'cose',
                directed: true,
                animate: true,
                animationDuration: 500
            }
        });

        // Click handler
        cy.on('tap', 'node', function (evt) {
            const node = evt.target;
            showFunctionDetails(node.data('id'));

            // Display entry points legend
            if (data.entry_points && data.entry_points.length > 0) {
                const legendDiv = document.getElementById('diagramLegend');
                const entryPointsList = document.getElementById('entryPointsList');

                // Get entry point names from nodes
                const entryPointNames = data.nodes
                    .filter(node => data.entry_points.includes(node.id))
                    .map(node => node.label);

                if (entryPointNames.length > 0) {
                    entryPointsList.innerHTML = entryPointNames
                        .map(name => `<div style="padding: 4px 8px; background: white; margin: 2px 0; border-left: 3px solid #27ae60; border-radius: 2px;">🟢 ${name}</div>`)
                        .join('');
                    legendDiv.style.display = 'block';
                }
            } else {
                document.getElementById('diagramLegend').style.display = 'none';
            }
        });

    } catch (error) {
        console.error('Diagram yükleme hatası:', error);
    }
}

function zoomIn() {
    if (cy) cy.zoom(cy.zoom() * 1.2);
}

function zoomOut() {
    if (cy) cy.zoom(cy.zoom() / 1.2);
}

function fitDiagram() {
    if (cy) cy.fit();
}

async function exportDiagram() {
    try {
        const png = cy.png();
        const a = document.createElement('a');
        a.href = png;
        a.download = `diagram_${currentProjectId}.png`;
        a.click();
    } catch (error) {
        showError('Dışa Aktarma Hatası', 'PNG dışa aktarımı hatayla sonuçlandı');
    }
}

// ============================================
// SECTION: Functions
// ============================================

async function loadExternalSettings() {
    if (!currentProjectId) return;
    try {
        const resp = await fetch(`${API_URL}/analysis/project/${currentProjectId}/external-settings`);
        if (!resp.ok) return;
        const data = await resp.json();
        const enabledEl = document.getElementById('externalAnalysisEnabled');
        const maxEl = document.getElementById('externalMaxFunctions');
        if (enabledEl) enabledEl.checked = !!data.enabled;
        if (maxEl) {
            maxEl.value = data.max_functions;
            maxEl.max = data.hard_limit || 2000;
        }
    } catch (err) {
        console.warn('Harici analiz ayarları yüklenemedi:', err);
    }
}

async function saveExternalSettings() {
    if (!currentProjectId) return;
    const enabledEl = document.getElementById('externalAnalysisEnabled');
    const maxEl = document.getElementById('externalMaxFunctions');
    try {
        const resp = await fetch(`${API_URL}/analysis/project/${currentProjectId}/external-settings`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                enabled: enabledEl ? enabledEl.checked : true,
                max_functions: maxEl ? parseInt(maxEl.value, 10) || 0 : 2000
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        showMessage('Başarılı', 'Harici analiz ayarları kaydedildi.');
    } catch (err) {
        showError('Hata', 'Ayarlar kaydedilemedi: ' + err.message);
    }
}

async function loadFunctions() {
    try {
        console.log('loadFunctions started. currentProjectId:', currentProjectId, 'API_URL:', API_URL);

        if (!currentProjectId) {
            console.error('loadFunctions: currentProjectId is null!');
            showError('Hata', 'Proje seçilmedi. Lütfen bir proje açınız.');
            return;
        }

        loadExternalSettings();

        const url = `${API_URL}/analysis/project/${currentProjectId}/functions`;
        console.log('Fetching from URL:', url);

        const response = await fetch(url);
        console.log('Response status:', response.status, 'ok:', response.ok);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        let functions = await response.json();

        // GELIS29: harici fonksiyonları isteğe göre gizle
        const showExternalEl = document.getElementById('showExternalFunctions');
        if (showExternalEl && !showExternalEl.checked && Array.isArray(functions)) {
            functions = functions.filter(f => !f.is_external);
        }

        // Ensure functions from @Service files are processed first so they appear at top
        if (Array.isArray(functions)) {
            functions.sort((a, b) => {
                if ((a.is_service_file ? 1 : 0) === (b.is_service_file ? 1 : 0)) return 0;
                return (a.is_service_file ? -1 : 1);
            });
        }
        console.log('Functions loaded, count:', functions.length);

        const list = document.getElementById('functionsList');
        list.innerHTML = '';

        // Group functions by package and class
        const groups = {};
        functions.forEach(func => {
            const pkg = func.package_name || 'Bilinmeyen Paket';
            const cls = func.class_name || 'Global Fonksiyonlar';

            if (!groups[pkg]) groups[pkg] = {};
            if (!groups[pkg][cls]) groups[pkg][cls] = [];
            groups[pkg][cls].push(func);
        });

        // Render groups
        for (const [pkgName, classes] of Object.entries(groups)) {
            const pkgDiv = document.createElement('div');
            pkgDiv.className = 'package-group';

            // Allow package collapsing
            const pkgHeader = document.createElement('h3');
            pkgHeader.className = 'package-header';
            pkgHeader.style.cssText = 'background: #2c3e50; color: white; padding: 8px 12px; margin-bottom: 5px; border-radius: 4px; cursor: pointer; user-select: none; display: flex; justify-content: space-between;';
            pkgHeader.innerHTML = `<span>📦 ${pkgName}</span> <span>▶</span>`;

            const pkgContent = document.createElement('div');
            pkgContent.className = 'package-content';
            pkgContent.style.display = 'none'; // Default: collapsed

            pkgHeader.onclick = () => {
                const isHidden = pkgContent.style.display === 'none';
                pkgContent.style.display = isHidden ? 'block' : 'none';
                pkgHeader.innerHTML = `<span>📦 ${pkgName}</span> <span>${isHidden ? '▼' : '▶'}</span>`;
            };

            pkgDiv.appendChild(pkgHeader);
            pkgDiv.appendChild(pkgContent);

            for (const [clsName, funcs] of Object.entries(classes)) {
                const clsDiv = document.createElement('div');
                clsDiv.className = 'class-group';
                clsDiv.style.marginLeft = '15px';
                clsDiv.style.borderLeft = '2px solid #3498db';
                clsDiv.style.paddingLeft = '10px';

                // Check if class has AI summary
                const classHasSummary = funcs.some(f => f.ai_summary && f.ai_summary.trim() && !f.ai_summary.startsWith('⚠️') && !f.ai_summary.startsWith('Error:'));
                const classColor = classHasSummary ? '#27ae60' : '#e74c3c';

                // Allow class collapsing
                const clsHeader = document.createElement('h4');
                clsHeader.className = 'class-header';
                clsHeader.style.cssText = `color: ${classColor}; margin: 10px 0 5px 0; cursor: pointer; user-select: none; display: flex; align-items: center;`;
                clsHeader.innerHTML = `<span style="margin-right: 5px;">${classHasSummary ? '✅' : '❌'}</span> 🏷️ ${clsName}`;

                const clsContent = document.createElement('div');
                clsContent.className = 'class-content';
                clsContent.style.display = 'none'; // Default: collapsed

                clsHeader.onclick = () => {
                    const isHidden = clsContent.style.display === 'none';
                    clsContent.style.display = isHidden ? 'block' : 'none';
                    clsHeader.innerHTML = `<span style="margin-right: 5px;">${isHidden ? '▼' : '▶'}</span> 🏷️ ${clsName}`;

                    // Lazy-load dependencies when class opens
                    if (isHidden) {
                        setTimeout(() => populateDependencies(clsContent), 0);
                    }
                };

                clsDiv.appendChild(clsHeader);
                clsDiv.appendChild(clsContent);

                // Move functions that belong to @Service files to the top of the list
                funcs.sort((a, b) => {
                    if (a.is_service_file === b.is_service_file) return 0;
                    return a.is_service_file ? -1 : 1;
                });

                // Check if any function in this class has summary
                const classHasAnySummary = funcs.some(f => f.ai_summary && f.ai_summary.trim() && !f.ai_summary.startsWith('⚠️') && !f.ai_summary.startsWith('Error:'));

                funcs.forEach(func => {
                    const called = Array.isArray(func.called_functions) ? func.called_functions : [];
                    const calledBy = Array.isArray(func.called_by_functions) ? func.called_by_functions : [];
                    const estimatedTokens = Number(func.ai_estimated_input_tokens || 0);
                    const codeMode = func.ai_code_mode || 'full';
                    const hasSummary = func.ai_summary && func.ai_summary.trim() && !func.ai_summary.startsWith('⚠️') && !func.ai_summary.startsWith('Error:');

                    const item = document.createElement('div');
                    item.className = 'function-item searchable-item';
                    item.dataset.search = `${func.function_name} ${func.ai_summary || ''}`.toLowerCase();

                    // Store dependencies as data attributes (lazy-load on accordion open)
                    item.dataset.funcId = func.id;
                    item.dataset.called = JSON.stringify(called);
                    item.dataset.calledBy = JSON.stringify(calledBy);

                    // Color based on analysis status
                    const summaryColor = hasSummary ? '#27ae60' : '#e74c3c';
                    const summaryIcon = hasSummary ? '✅' : '❌';

                    // Minimal HTML - dependencies lazy-loaded when class opens
                    const externalBadge = func.is_external
                        ? `<span class="badge external-badge" style="background:#8e44ad;color:#fff;padding:2px 6px;border-radius:12px;margin-left:8px;font-size:11px;" title="${func.external_source || ''}">HARİCİ${func.external_kind ? ' · ' + func.external_kind : ''}</span>`
                        : '';
                    item.innerHTML = `
                        <h5 style="color: ${summaryColor};">${summaryIcon} ${func.function_name} ${func.is_service_file ? '<span class="badge service-badge" style="background:#f39c12;color:#fff;padding:2px 6px;border-radius:12px;margin-left:8px;font-size:11px;">SERVICE</span>' : ''} ${externalBadge} <small>(${func.function_type})</small></h5>
                        <p style="color: #666;">${func.ai_summary || 'Özet henüz oluşturulmadı'}</p>
                        <div class="function-meta">
                            Satırlar: ${func.start_line}-${func.end_line}
                            <br/><small>Dosya: ${func.file_path || 'Bilinmiyor'}</small>
                            <br/>${renderTokenBadge(estimatedTokens, codeMode)}
                            <div class="function-deps" data-deps-loaded="false">
                                <div><strong>Çağırdığı Fonksiyonlar:</strong> <span class="deps-placeholder">Yükleniyor...</span></div>
                                <div><strong>Bunu Çağıran Fonksiyonlar:</strong> <span class="deps-placeholder">Yükleniyor...</span></div>
                            </div>
                        </div>
                    `;
                    item.onclick = () => showFunctionDetails(func.id);
                    clsContent.appendChild(item);
                });
                pkgContent.appendChild(clsDiv);
            }
            list.appendChild(pkgDiv);
        }

        // Attach search listener once after load
        setupSearchListener();
    } catch (error) {
        console.error('Fonksiyonlar yükleme hatası:', error);
    }
}

// Global var for current function ID in modal
let currentModalFunctionId = null;

async function showFunctionDetails(functionId) {
    // Hide error state when loading new function
    document.getElementById('funcModalError').style.display = 'none';

    try {
        currentModalFunctionId = functionId;
        const response = await fetch(`${API_URL}/analysis/function/${functionId}`, {
            signal: AbortSignal.timeout(15000) // 15 second timeout
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        let func = await response.json();

        // Validate response data
        if (!func || typeof func !== 'object') {
            throw new Error('Geçersiz sunucu yanıtı (invalid JSON)');
        }

        const modal = document.getElementById('functionModal');
        // Use qualified name (ClassName.functionName) if available, else just function name
        const displayName = func.qualified_name || func.function_name;
        document.getElementById('funcModalTitle').textContent = displayName;

        // Build dependency chips HTML with qualified names
        const called = Array.isArray(func.called_functions) ? func.called_functions : [];
        const calledBy = Array.isArray(func.called_by_functions) ? func.called_by_functions : [];

        const calledHtml = called.length > 0
            ? called.map(c => {
                const label = c.qualified_name || c.function_name;
                return `<span class="dep-chip" data-func-id="${c.id}" style="cursor: pointer; margin: 2px 4px 2px 0;" title="${label}">${label}</span>`;
            }).join('')
            : '<span class="dep-empty">Yok</span>';

        const calledByHtml = calledBy.length > 0
            ? calledBy.map(c => {
                const label = c.qualified_name || c.function_name;
                return `<span class="dep-chip dep-chip-caller" data-func-id="${c.id}" style="cursor: pointer; margin: 2px 4px 2px 0;" title="${label}">${label}</span>`;
            }).join('')
            : '<span class="dep-empty">Yok</span>';

        // Build DB mapping section placeholders (will be filled async)
        const dbTablesPlaceholderId = 'funcModalDbTables';
        const dbProcsPlaceholderId = 'funcModalDbProcs';

        // Meta info display with dependencies
        document.getElementById('funcModalContent').innerHTML = `
            <p><strong>Tür:</strong> ${func.function_type}</p>
            <p><strong>Parametreler:</strong> ${Array.isArray(func.parameters) ? func.parameters.join(', ') : (func.parameters || 'Yok')}</p>
            <p><strong>Dönüş Tipi:</strong> ${func.return_type || 'Yok'}</p>
            <hr style="margin: 15px 0; border: none; border-top: 1px solid #ddd;">
            <div style="margin-top: 15px;">
                <p><strong>Çağırdığı Fonksiyonlar:</strong></p>
                <div style="padding: 8px 0;">${calledHtml}</div>
            </div>
            <div style="margin-top: 15px;">
                <p><strong>Bunu Çağıran Fonksiyonlar:</strong></p>
                <div style="padding: 8px 0;">${calledByHtml}</div>
            </div>
            <div style="margin-top: 15px;">
                <p><strong>Kullanılan Veri Tabanı Tabloları:</strong></p>
                <div id="${dbTablesPlaceholderId}" style="padding: 8px 0; color: #555;">Yükleniyor...</div>
            </div>
            <div style="margin-top: 15px;">
                <p><strong>Kullanılan SP/Fonksiyonlar:</strong></p>
                <div id="${dbProcsPlaceholderId}" style="padding: 8px 0; color: #555;">Yükleniyor...</div>
            </div>
        `;

        // Start async load of DB mapping info
        (async () => {
            try {
                const resp = await fetch(`${API_URL}/projects/${currentProjectId}/dalmaps`);
                if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

                const data = await resp.json();
                const dalmaps = Array.isArray(data.dalmaps) ? data.dalmaps : [];
                const sqlTables = (data.sql_tables && typeof data.sql_tables === 'object') ? data.sql_tables : {};
                const sqlProcs = (data.sql_procedures && typeof data.sql_procedures === 'object') ? data.sql_procedures : {};

                const className = func.class_name || '';
                const usedTablesFromCode = Array.isArray(func.used_db_tables) ? func.used_db_tables : [];
                const usedProcsFromCode = Array.isArray(func.used_stored_procedures) ? func.used_stored_procedures : [];
                const usedDalmapClasses = Array.isArray(func.used_dalmap_classes) ? func.used_dalmap_classes : [];

                // Collect table candidates (from code usage + DALMap class mapping)
                const tableEntries = [];

                // From code usage (.from("table"))
                usedTablesFromCode.forEach(t => {
                    const normalized = (t || '').toLowerCase().split('.').pop();
                    const createStmt = sqlTables[normalized];
                    tableEntries.push({label: t, sql: createStmt, source: 'code'});
                });

                // From DALMap class -> table mapping
                if (className) {
                    const match = dalmaps
                        .flatMap(d => (d.sections && Array.isArray(d.sections.classes) ? d.sections.classes : []))
                        .find(c => (c.name || c.class || '').toLowerCase() === className.toLowerCase());
                    if (match && match.table) {
                        const tableName = match.table;
                        const normalized = tableName.toLowerCase().split('.').pop();
                        const createStmt = sqlTables[normalized];
                        tableEntries.push({label: tableName, sql: createStmt, source: 'dalmap'});
                    }
                }

                // From DALMap insert class usage (DALDB.persistenceBroker().insert(..., ClassInstance))
                usedDalmapClasses.forEach(cls => {
                    const match = dalmaps
                        .flatMap(d => (d.sections && Array.isArray(d.sections.classes) ? d.sections.classes : []))
                        .find(c => (c.name || c.class || '').toLowerCase().endsWith(cls.toLowerCase()));
                    if (match && match.table) {
                        const tableName = match.table;
                        const normalized = tableName.toLowerCase().split('.').pop();
                        const createStmt = sqlTables[normalized];
                        tableEntries.push({label: tableName, sql: createStmt, source: 'dalmap'});
                    }
                });

                const tableContainer = document.getElementById(dbTablesPlaceholderId);
                if (!tableContainer) return;

                if (tableEntries.length === 0) {
                    tableContainer.textContent = 'Tablo ilişkisi bulunamadı.';
                } else {
                    tableContainer.innerHTML = tableEntries.map((t, idx) => {
                        if (t.sql) {
                            return `<div style="margin-bottom:6px;"><a href="#" data-sql-index="${idx}" class="db-table-link">${t.label}</a></div>`;
                        } else {
                            return `<div style="margin-bottom:6px;">${t.label}</div>`;
                        }
                    }).join('');

                    // Attach click handlers to show SQL DDL
                    tableContainer.querySelectorAll('.db-table-link').forEach(link => {
                        link.onclick = (e) => {
                            e.preventDefault();
                            const idx = parseInt(link.dataset.sqlIndex);
                            if (!Number.isNaN(idx) && tableEntries[idx] && tableEntries[idx].sql) {
                                openFileViewerModal(`Tablo DDL: ${tableEntries[idx].label}`, tableEntries[idx].sql);
                            }
                        };
                    });
                }

                // Build SP list HTML (from code usage + SQL procedure definitions)
                const procContainer = document.getElementById(dbProcsPlaceholderId);
                if (!procContainer) return;

                const procFromCode = usedProcsFromCode || [];
                const procFromSql = Object.keys(sqlProcs || {});

                const procCandidates = Array.from(new Set([...(procFromCode || []), ...procFromSql]));

                if (procCandidates.length === 0) {
                    procContainer.textContent = 'İlişkili SP/fonksiyon bulunamadı.';
                } else {
                    procContainer.innerHTML = procCandidates.map((pn, idx) => {
                        const hasSql = Boolean(sqlProcs && sqlProcs[pn]);
                        return `<div style="margin-bottom:6px;"><a href="#" data-proc-name="${pn}" class="db-proc-link">${pn}</a>${hasSql ? ' <small style="color:#666;">(tanım bulundu)</small>' : ''}</div>`;
                    }).join('');

                    procContainer.querySelectorAll('.db-proc-link').forEach(link => {
                        link.onclick = (e) => {
                            e.preventDefault();
                            const procName = link.dataset.procName;
                            const sql = sqlProcs[procName];
                            openFileViewerModal(`SP: ${procName}`, sql || '<i>Tanım bulunamadı</i>');
                        };
                    });
                }
            } catch (innerErr) {
                const tableContainer = document.getElementById(dbTablesPlaceholderId);
                const procContainer = document.getElementById(dbProcsPlaceholderId);
                if (tableContainer) tableContainer.textContent = 'DB haritalama yüklenirken hata oluştu.';
                if (procContainer) procContainer.textContent = 'DB haritalama yüklenirken hata oluştu.';
                console.warn('DALMap/SQL mapping load error', innerErr);
            }
        })();

        // Update Text Areas
        const summaryTextarea = document.getElementById('funcModalSummary');
        summaryTextarea.value = func.ai_summary || '';
        document.getElementById('funcModalSource').textContent = func.source_code || 'Kaynak kod yok.';

        // Apply role constraints: analyzer cannot edit, others can.
        // If currentUser is temporarily null (e.g. transient session/UI state), keep editor writable.
        const canEdit = !currentUser || currentUser.role !== 'analyzer';
        summaryTextarea.readOnly = !canEdit;
        const saveBtn = document.getElementById('btnSaveSummary');
        const aiBtn = document.getElementById('btnGenerateAI');
        const addMarkBtn = document.getElementById('btnAddMark');

        if (saveBtn) saveBtn.style.display = canEdit ? 'inline-block' : 'none';
        if (aiBtn) aiBtn.style.display = canEdit ? 'inline-block' : 'none';
        if (addMarkBtn) addMarkBtn.style.display = canEdit ? 'inline-block' : 'none';

        modal.classList.add('visible');

        // Show copy button if there's source code
        const copyBtn = document.getElementById('copyCodeBtn');
        if (copyBtn && func.source_code && func.source_code.trim() !== 'Kaynak kod yok.') {
            copyBtn.style.display = 'inline-block';
            copyBtn.textContent = '📋 Kopyala';
        } else if (copyBtn) {
            copyBtn.style.display = 'none';
        }

        // Attach click handlers to dependency chips in modal
        setTimeout(() => {
            modal.querySelectorAll('.dep-chip[data-func-id]').forEach(chip => {
                chip.onclick = (e) => {
                    e.stopPropagation();
                    const funcId = chip.dataset.funcId;
                    if (funcId) {
                        showFunctionDetails(parseInt(funcId));
                    }
                };
                chip.style.transition = 'all 0.2s';
                chip.onmouseover = () => chip.style.opacity = '0.7';
                chip.onmouseout = () => chip.style.opacity = '1';
            });
        }, 0);
    } catch (error) {
        // User-friendly error handling
        const errorDiv = document.getElementById('funcModalError');
        const errorMsg = document.getElementById('funcModalErrorMessage');

        let userMessage = 'Bilinmeyen bir hata oluştu.';

        // Detect error type
        if (error.name === 'AbortError') {
            userMessage = 'İstek zaman aşımına uğradı. Fonksiyon çok uzun yanıt vermiş olabilir.';
        } else if (error instanceof TypeError) {
            if (error.message.includes('fetch')) {
                userMessage = 'Sunucuya bağlanılamadı. Lütfen ağ bağlantınızı kontrol edin.';
            } else {
                userMessage = 'Sunucu yanıtı işlenemedi: ' + error.message;
            }
        } else if (error.message.includes('HTTP')) {
            userMessage = 'Sunucu hatası: ' + error.message + '. Lütfen yeniden deneyin.';
        } else {
            userMessage = 'Hata: ' + error.message;
        }

        errorMsg.textContent = userMessage;
        errorDiv.style.display = 'block';

        // Show modal with error state
        const modal = document.getElementById('functionModal');
        modal.classList.add('visible');

        // Hide copy button on error
        const copyBtn = document.getElementById('copyCodeBtn');
        if (copyBtn) copyBtn.style.display = 'none';

        console.error('Fonksiyon detayları yükleme hatası:', error);
    }
}

// Retry loading function
function retryFunctionLoad() {
    if (currentModalFunctionId) {
        showFunctionDetails(currentModalFunctionId);
    }
}

// Copy function code to clipboard
function copyFunctionCode() {
    const codeElement = document.getElementById('funcModalSource');
    if (!codeElement || !codeElement.textContent) {
        showError('Hata', 'Kopyalanacak kod bulunamadı');
        return;
    }

    const code = codeElement.textContent;

    // Try modern Clipboard API first
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(() => {
            const btn = document.getElementById('copyCodeBtn');
            const oldText = btn.textContent;
            btn.textContent = '✅ Kopyalandı!';
            setTimeout(() => {
                btn.textContent = oldText;
            }, 2000);
        }).catch(err => {
            fallbackCopyToClipboard(code);
        });
    } else {
        // Fallback for older browsers
        fallbackCopyToClipboard(code);
    }
}

// Fallback copy method
function fallbackCopyToClipboard(text) {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    document.body.appendChild(textarea);
    textarea.select();

    try {
        document.execCommand('copy');
        const btn = document.getElementById('copyCodeBtn');
        const oldText = btn.textContent;
        btn.textContent = '✅ Kopyalandı!';
        setTimeout(() => {
            btn.textContent = oldText;
        }, 2000);
    } catch (err) {
        showError('Hata', 'Kopyalama başarısız oldu: ' + err.message);
    } finally {
        document.body.removeChild(textarea);
    }
}

// ============================================================
// GELIS10: Security scanning
// ============================================================
const SECURITY_SEVERITY_META = {
    critical: { label: 'Kritik', color: '#b71c1c', bg: '#fdecea' },
    high: { label: 'Yüksek', color: '#e53935', bg: '#fdecea' },
    medium: { label: 'Orta', color: '#ef6c00', bg: '#fff4e5' },
    low: { label: 'Düşük', color: '#9e9d24', bg: '#fbfbe6' },
    info: { label: 'Bilgi', color: '#546e7a', bg: '#eceff1' }
};

function securitySeverityBadge(severity) {
    const meta = SECURITY_SEVERITY_META[(severity || '').toLowerCase()] || SECURITY_SEVERITY_META.info;
    return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600;color:${meta.color};background:${meta.bg};border:1px solid ${meta.color}33;">${meta.label}</span>`;
}

function renderSecurityFindings(findings, container, options = {}) {
    if (!container) return;
    const list = Array.isArray(findings) ? findings : [];
    if (list.length === 0) {
        container.innerHTML = `<div style="padding:12px 14px;border-radius:6px;background:#e8f5e9;color:#2e7d32;font-size:13px;">✅ Güvenlik riski bulunmadı.</div>`;
        container.style.display = 'block';
        return;
    }
    const showFunction = Boolean(options.showFunction);
    const cards = list.map(f => {
        const fnLine = showFunction && f.function_name
            ? `<div style="font-size:12px;color:#607d8b;margin-bottom:4px;">🔧 ${escapeHtml(f.function_name)}${f.line_hint ? ' · satır ' + escapeHtml(String(f.line_hint)) : ''}</div>`
            : (f.line_hint ? `<div style="font-size:12px;color:#607d8b;margin-bottom:4px;">Satır ${escapeHtml(String(f.line_hint))}</div>` : '');
        const desc = f.description ? `<div style="font-size:13px;color:#37474f;margin:6px 0;white-space:pre-wrap;">${escapeHtml(f.description)}</div>` : '';
        const rec = f.recommendation ? `<div style="font-size:12px;color:#2e7d32;background:#f1f8e9;border-radius:4px;padding:6px 8px;margin-top:6px;">💡 ${escapeHtml(f.recommendation)}</div>` : '';
        return `<div style="border:1px solid #e0e6ed;border-left:4px solid ${(SECURITY_SEVERITY_META[(f.severity||'').toLowerCase()]||SECURITY_SEVERITY_META.info).color};border-radius:6px;padding:10px 12px;margin-bottom:8px;background:#fff;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <strong style="font-size:13px;color:#263238;">${escapeHtml(f.title || 'Bulgu')}</strong>
                ${securitySeverityBadge(f.severity)}
            </div>
            ${fnLine}
            ${desc}
            ${rec}
        </div>`;
    }).join('');
    container.innerHTML = `<div style="max-height:420px;overflow-y:auto;">${cards}</div>`;
    container.style.display = 'block';
}

async function scanFunctionSecurity() {
    if (!currentModalFunctionId) return;
    const container = document.getElementById('funcSecurityResults');
    const btn = document.getElementById('btnSecurityScan');
    if (container) {
        container.style.display = 'block';
        container.innerHTML = '<div style="padding:10px;color:#607d8b;font-size:13px;">🛡️ Güvenlik taraması yapılıyor...</div>';
    }
    if (btn) btn.disabled = true;
    try {
        const response = await fetch(`${API_URL}/analysis/function/${currentModalFunctionId}/security-scan`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ use_ai: true })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
        renderSecurityFindings(data.findings, container);
    } catch (error) {
        if (container) {
            container.style.display = 'block';
            container.innerHTML = `<div style="padding:10px;border-radius:6px;background:#fdecea;color:#b71c1c;font-size:13px;">Tarama hatası: ${escapeHtml(error.message)}</div>`;
        }
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function scanProjectSecurity() {
    if (!currentProjectId) {
        showError('Hata', 'Önce bir proje seçin.');
        return;
    }
    const container = document.getElementById('projectSecurityResults');
    if (container) {
        container.style.display = 'block';
        container.innerHTML = '<div style="padding:12px;color:#607d8b;font-size:13px;">🛡️ Tüm fonksiyonlar taranıyor...</div>';
    }
    try {
        const response = await fetch(`${API_URL}/analysis/project/${currentProjectId}/security-scan`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ use_ai: false })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
        const sev = data.by_severity || {};
        const summary = `<div style="padding:10px 12px;border-radius:6px;background:#eef4fb;color:#2c5f8a;font-size:13px;margin-bottom:10px;">
            ${data.scanned_functions} fonksiyon tarandı · <strong>${data.count}</strong> bulgu ·
            Kritik: ${sev.critical || 0}, Yüksek: ${sev.high || 0}, Orta: ${sev.medium || 0}, Düşük: ${sev.low || 0}
        </div>`;
        if (container) {
            container.innerHTML = summary;
            const inner = document.createElement('div');
            container.appendChild(inner);
            renderSecurityFindings(data.findings, inner, { showFunction: true });
        }
    } catch (error) {
        if (container) {
            container.style.display = 'block';
            container.innerHTML = `<div style="padding:10px;border-radius:6px;background:#fdecea;color:#b71c1c;font-size:13px;">Tarama hatası: ${escapeHtml(error.message)}</div>`;
        }
    }
}

async function saveFunctionSummary() {
    if (!currentModalFunctionId) return;

    const newSummary = document.getElementById('funcModalSummary').value;

    try {
        const response = await fetch(`${API_URL}/analysis/function/${currentModalFunctionId}/summary`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ summary: newSummary })
        });

        if (response.ok) {
            showSuccess('Başarılı', 'Özet başarıyla kaydedildi!');
            loadFunctions(); // Refresh lists behind the modal optionally
        } else {
            showError('Kaydetme Hatası', 'Kaydetme hatası oluştu.');
        }
    } catch (error) {
        showError('Hata', 'Hata: ' + error);
    }
}

async function generateAISummary() {
    if (!currentModalFunctionId) {
        showWarning('Bilgi', 'Önce bir fonksiyon detayı açmalısınız.');
        return;
    }

    const summaryArea = document.getElementById('funcModalSummary');
    if (summaryArea.readOnly) {
        showWarning('Yetki', 'Bu kullanıcı rolü ile özet düzenleme/AI üretimi kapalı.');
        return;
    }

    const oldText = summaryArea.value;
    const trimmedExisting = (oldText || '').trim();
    const hasExistingSummary = trimmedExisting.length > 0 && trimmedExisting !== 'AI Yükleniyor... Lütfen bekleyin...';

    // If summary exists, ask user if they want to regenerate
    if (hasExistingSummary) {
        const confirmOverwrite = confirm('Bu fonksiyon için mevcut bir AI özeti var. Tekrar oluşturmak istiyor musunuz?');
        if (!confirmOverwrite) {
            return;
        }
    }

    // Show progress UI
    const progressDiv = document.getElementById('uploadProgress');
    const progressBar = document.getElementById('uploadProgressBar');
    const progressText = document.getElementById('uploadProgressText');
    const progressDetails = document.getElementById('uploadProgressDetails');
    const progressTitle = document.querySelector('#uploadProgress h3');

    if (progressTitle) {
        progressTitle.textContent = 'AI Özeti Üretiliyor';
    }

    progressDiv.style.display = 'block';
    if (progressBar) {
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
    }
    if (progressText) {
        progressText.textContent = 'AI işi global kuyruğa alındı, sıra bekleniyor...';
    }
    if (progressDetails) {
        progressDetails.innerHTML = '<div class="progress-detail">• İş global kuyruğa alındı. Sırası gelince başlatılacak...</div>';
    }

    // Generate task ID for progress tracking
    const aiTaskId = (window.crypto && window.crypto.randomUUID)
        ? window.crypto.randomUUID()
        : `ai-summary-${Date.now()}-${Math.floor(Math.random() * 10000)}`;

    // Progress polling starts only after the request is actually started by the global queue.
    const poll = async () => {
        try {
            const response = await fetch(`${API_URL}/projects/progress/${aiTaskId}`);
            if (!response.ok) return;

            const progress = await response.json();

            if (progressBar) {
                progressBar.style.width = `${progress.progress}%`;
                progressBar.textContent = `${progress.progress}%`;
            }

            if (progressText) {
                progressText.textContent = progress.current_step || 'AI analiz sürüyor...';
            }

            if (progressDetails && progress.details && progress.details.length > 0) {
                const lastDetails = progress.details.slice(-10);  // Show last 10 details
                progressDetails.innerHTML = lastDetails.map(detail =>
                    `<div class="progress-detail">• ${detail.message}</div>`
                ).join('');
                progressDetails.scrollTop = progressDetails.scrollHeight;
            }

            if (progress.status === 'completed' || progress.status === 'failed') {
                clearInterval(aiPolling);
            }
        } catch (error) {
            console.error('AI progress polling error:', error);
        }
    };

    let aiPolling = null;
    let requestStarted = false;

    try {
        const extraCriteria = (document.getElementById('funcAiExtraCriteria')?.value || '').trim();
        const extraQuestion = (document.getElementById('funcAiExtraQuestion')?.value || '').trim();
        const aiResponse = await startTrackedAnalysis(
            aiTaskId,
            `Fonksiyon AI Ozeti: #${currentModalFunctionId}`,
            () => fetch(`${API_URL}/analysis/function/${currentModalFunctionId}/ai-summary?task_id=${encodeURIComponent(aiTaskId)}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    extra_criteria: extraCriteria,
                    extra_question: extraQuestion,
                    force: hasExistingSummary
                })
            })
        );
        requestStarted = true;

        summaryArea.value = 'AI Yükleniyor... Lütfen bekleyin...';
        summaryArea.disabled = true;

        if (progressText) {
            progressText.textContent = 'AI analiz başlatıldı...';
        }
        if (progressDetails) {
            progressDetails.innerHTML = '<div class="progress-detail">• AI sunucu bağlantısı kontrol ediliyor...</div>';
        }

        aiPolling = setInterval(poll, 1500);
        poll();

        const aiResult = await aiResponse.json();

        if (aiPolling) clearInterval(aiPolling);

        if (aiResponse.ok) {
            summaryArea.value = aiResult.summary;

            if (progressText) {
                progressText.textContent = '✓ AI özeti başarıyla oluşturuldu!';
            }

            // Hide progress after 2 seconds
            setTimeout(() => {
                progressDiv.style.display = 'none';
            }, 2000);

            loadFunctions(); // optionally refresh list in background
        } else {
            summaryArea.value = oldText;
            progressDiv.style.display = 'none';
            showError('AI Analiz Hatası', 'AI analiz hatası: ' + aiResult.error);
        }
    } catch (error) {
        if (aiPolling) clearInterval(aiPolling);
        if (requestStarted) {
            summaryArea.value = oldText;
        }
        progressDiv.style.display = 'none';
        showError('Bağlantı Hatası', 'AI analiz bağlantı hatası: ' + error);
    } finally {
        summaryArea.disabled = false;
    }
}

function closeFunctionModal() {
    const modal = document.getElementById('functionModal');
    modal.classList.remove('visible');
    // Reset fullscreen when closing
    const content = modal.querySelector('.modal-content');
    if (content.classList.contains('fullscreen')) {
        content.classList.remove('fullscreen');
        document.getElementById('fullscreenBtn').textContent = '⛶';
    }
    // Clear source code search when closing
    clearSourceCodeSearch();
}

function openFileViewerModal(title, content) {
    const modal = document.getElementById('fileViewerModal');
    const titleEl = document.getElementById('fileViewerTitle');
    const contentEl = document.getElementById('fileViewerContent');

    if (!modal || !titleEl || !contentEl) return;
    titleEl.textContent = title;
    contentEl.textContent = content;

    modal.classList.add('visible');
}

function closeFileViewerModal() {
    const modal = document.getElementById('fileViewerModal');
    if (!modal) return;
    modal.classList.remove('visible');
}

// Close modals on Escape
document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;

    const fileModal = document.getElementById('fileViewerModal');
    if (fileModal && fileModal.classList.contains('visible')) {
        closeFileViewerModal();
        return;
    }

    const funcModal = document.getElementById('functionModal');
    if (funcModal && funcModal.classList.contains('visible')) {
        closeFunctionModal();
    }
});

// Search in source code
function searchInSourceCode() {
    const searchTerm = document.getElementById('sourceCodeSearch').value.trim();
    const sourceCodeElement = document.getElementById('funcModalSource');
    const resultsDiv = document.getElementById('searchResults');

    if (!searchTerm) {
        clearSourceCodeSearch();
        return;
    }

    // Get original source code (from stored data or current text)
    let sourceCode = sourceCodeElement.dataset.originalSource || sourceCodeElement.textContent;

    // Store original if not already stored
    if (!sourceCodeElement.dataset.originalSource) {
        sourceCodeElement.dataset.originalSource = sourceCode;
    }

    // Case-insensitive search with highlights
    const regex = new RegExp(`(${searchTerm.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
    const matches = sourceCode.match(regex);
    const matchCount = matches ? matches.length : 0;

    if (matchCount > 0) {
        // Highlight matches
        const highlightedCode = sourceCode.replace(regex, '<mark style="background-color: #ffeb3b; color: #000; padding: 2px 0;">$1</mark>');
        sourceCodeElement.innerHTML = highlightedCode;

        // Show results
        resultsDiv.textContent = `${matchCount} eşleşme bulundu`;
        resultsDiv.style.display = 'block';
        resultsDiv.style.color = '#28a745';
    } else {
        // No matches
        resultsDiv.textContent = 'Eşleşme bulunamadı';
        resultsDiv.style.display = 'block';
        resultsDiv.style.color = '#dc3545';
    }
}

// Clear source code search
function clearSourceCodeSearch() {
    const searchInput = document.getElementById('sourceCodeSearch');
    const sourceCodeElement = document.getElementById('funcModalSource');
    const resultsDiv = document.getElementById('searchResults');

    // Clear input
    if (searchInput) {
        searchInput.value = '';
    }

    // Restore original source code
    if (sourceCodeElement && sourceCodeElement.dataset.originalSource) {
        sourceCodeElement.textContent = sourceCodeElement.dataset.originalSource;
    }

    // Hide results
    if (resultsDiv) {
        resultsDiv.style.display = 'none';
    }
}

function toggleFullscreenModal() {
    const modal = document.getElementById('functionModal');
    const content = modal.querySelector('.modal-content');
    const btn = document.getElementById('fullscreenBtn');

    content.classList.toggle('fullscreen');
    btn.textContent = content.classList.contains('fullscreen') ? '✕' : '⛶';
    btn.title = content.classList.contains('fullscreen') ? 'Normal Görünüm (F11)' : 'Tam Ekran (F11)';
}

// Lazy-load dependency chips when class accordion opens
function populateDependencies(classContent) {
    classContent.querySelectorAll('.function-deps[data-deps-loaded="false"]').forEach(depsDiv => {
        const item = depsDiv.closest('.function-item');
        if (!item) return;

        const called = JSON.parse(item.dataset.called || '[]');
        const calledBy = JSON.parse(item.dataset.calledBy || '[]');

        const calledHtml = called.length > 0
            ? called.map(c => `<span class="dep-chip" data-func-id="${c.id}" style="cursor: pointer;">${c.function_name}</span>`).join(' ')
            : '<span class="dep-empty">Yok</span>';

        const calledByHtml = calledBy.length > 0
            ? calledBy.map(c => `<span class="dep-chip dep-chip-caller" data-func-id="${c.id}" style="cursor: pointer;">${c.function_name}</span>`).join(' ')
            : '<span class="dep-empty">Yok</span>';

        // Update HTML with dependency chips
        const divs = depsDiv.querySelectorAll('div');
        if (divs[0]) divs[0].innerHTML = `<strong>Çağırdığı Fonksiyonlar:</strong> ${calledHtml}`;
        if (divs[1]) divs[1].innerHTML = `<strong>Bunu Çağıran Fonksiyonlar:</strong> ${calledByHtml}`;

        // Attach click handlers to newly created chips
        depsDiv.querySelectorAll('.dep-chip[data-func-id]').forEach(chip => {
            chip.onclick = (e) => {
                e.stopPropagation();
                const funcId = chip.dataset.funcId;
                if (funcId) {
                    showFunctionDetails(parseInt(funcId));
                }
            };
            chip.style.transition = 'all 0.2s';
            chip.onmouseover = () => chip.style.opacity = '0.7';
            chip.onmouseout = () => chip.style.opacity = '1';
        });

        depsDiv.setAttribute('data-deps-loaded', 'true');
    });
}

function setupSearchListener() {
    const searchInput = document.getElementById('searchFunctionsText');
    if (!searchInput) return;

    // Remove old listener if exists
    const newSearchInput = searchInput.cloneNode(true);
    searchInput.parentNode.replaceChild(newSearchInput, searchInput);

    newSearchInput.addEventListener('input', (e) => {
        const query = e.target.value.toLowerCase();

        // Filter elements
        document.querySelectorAll('.package-group').forEach(pkgDiv => {
            let pkgHasVisible = false;

            pkgDiv.querySelectorAll('.class-group').forEach(clsDiv => {
                let clsHasVisible = false;

                clsDiv.querySelectorAll('.searchable-item').forEach(item => {
                    if (item.dataset.search.includes(query)) {
                        item.style.display = 'block';
                        clsHasVisible = true;
                    } else {
                        item.style.display = 'none';
                    }
                });

                clsDiv.style.display = clsHasVisible ? 'block' : 'none';
                if (clsHasVisible) pkgHasVisible = true;
            });

            pkgDiv.style.display = pkgHasVisible ? 'block' : 'none';
        });
    });

    // GELIS29: harici fonksiyon filtresi değişince listeyi yenile
    const showExternalEl = document.getElementById('showExternalFunctions');
    if (showExternalEl) {
        showExternalEl.onchange = () => loadFunctions();
    }
}

// ============================================
// GELIS7: Code Fullscreen View
// ============================================

function toggleCodeFullscreen() {
    const container = document.getElementById('sourceCodeContainer');
    const btn = document.getElementById('expandCodeBtn');

    if (!container || !btn) return;

    // Toggle the fullscreen class
    const isFullscreen = container.classList.toggle('fullscreen-code-container');

    // Update button text and styling based on state
    if (isFullscreen) {
        btn.innerHTML = '🗗 Küçült';
        btn.classList.replace('btn-primary', 'btn-secondary');
        document.body.style.overflow = 'hidden'; // Prevent background scrolling
    } else {
        btn.innerHTML = '⛶ Genişlet';
        btn.classList.replace('btn-secondary', 'btn-primary');
        document.body.style.overflow = ''; // Restore background scrolling
    }
}

// ============================================
// SECTION: Marks (Comments)
// ============================================

async function loadMarks() {
    try {
        const response = await fetch(`${API_URL}/users/marks/${currentProjectId}`);
        const marks = await response.json();

        const list = document.getElementById('marksList');
        list.innerHTML = '';

        if (marks.length === 0) {
            list.innerHTML = '<p>Henüz işaret yok</p>';
            return;
        }

        marks.forEach(mark => {
            const item = document.createElement('div');
            item.className = `mark-item ${mark.status === 'resolved' ? 'resolved' : ''}`;
            item.innerHTML = `
                <h4>${mark.username} - ${mark.function_name}</h4>
                <p><strong>Tür:</strong> ${mark.mark_type}</p>
                <p>${mark.comment}</p>
                <small>${new Date(mark.created_at).toLocaleDateString('tr-TR')}</small>
            `;
            list.appendChild(item);
        });
    } catch (error) {
        console.error('İşaretler yükleme hatası:', error);
    }
}

async function addMark() {
    if (!currentModalFunctionId) {
        showError('Hata', 'İşaret koymak için önce bir fonksiyon açın.');
        return;
    }
    if (!currentUser || !currentUser.id) {
        showError('Hata', 'Oturum bilgisi bulunamadı, lütfen tekrar giriş yapın.');
        return;
    }

    const comment = prompt('İşaret açıklaması girin:');
    if (!comment) return;

    try {
        const response = await fetch(`${API_URL}/users/marks`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                project_id: currentProjectId,
                function_id: currentModalFunctionId,
                user_id: currentUser.id,
                mark_type: 'comment',
                comment: comment
            })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || `HTTP ${response.status}`);
        }
        showSuccess('Başarılı', 'İşaret eklendi');
        loadMarks();
    } catch (error) {
        showError('İşaret Ekleme Hatası', 'İşaret eklenirken hata oluştu: ' + error.message);
    }
}

// ============================================
// SECTION: Files
// ============================================

let allSourceFiles = [];
let allDocuments = [];

async function loadFiles() {
    try {
        const response = await fetch(`${API_URL}/projects/${currentProjectId}/files`);
        const data = await response.json();

        const list = document.getElementById('filesList');
        list.innerHTML = '';

        allSourceFiles = data.source_files || [];
        allDocuments = data.documents || [];

        filterFiles();
        await loadDalmapFiles();
        updateDocumentsRagStatus();        return;

    } catch (error) {
        console.error('Dosyalar yükleme hatası:', error);
        updateDocumentsRagStatus(true);
    }
}

async function updateDocumentsRagStatus(isError = false) {
    const statusEl = document.getElementById('docsRagStatus');
    if (!statusEl) return;

    if (!currentProjectId) {
        statusEl.textContent = 'Doküman RAG durumu için önce bir proje seçin.';
        return;
    }

    if (isError) {
        statusEl.textContent = 'Doküman RAG durumu alınamadı.';
        return;
    }

    try {
        const response = await fetch(`${API_URL}/projects/${currentProjectId}/docs`);
        if (!response.ok) {
            statusEl.textContent = 'Doküman RAG durumu alınamadı.';
            return;
        }

        const docs = await response.json();
        if (!docs || docs.length === 0) {
            statusEl.textContent = 'Henüz RAG’e alınmış doküman yok.';
            return;
        }

        const totalDocs = docs.length;
        const totalChunks = docs.reduce((sum, item) => sum + (Number(item.chunk_count) || 0), 0);
        const embeddedChunks = docs.reduce((sum, item) => sum + (Number(item.embedded_count) || 0), 0);
        const latestAddedAt = docs
            .map(item => item.added_at)
            .filter(Boolean)
            .sort()
            .slice(-1)[0];
        const lastText = latestAddedAt ? new Date(latestAddedAt).toLocaleString('tr-TR') : '-';
        const coverage = totalChunks > 0 ? Math.round((embeddedChunks / totalChunks) * 100) : 0;

        statusEl.textContent = `Toplam ${totalDocs} doküman | ${totalChunks} chunk | ${embeddedChunks} embedding | Kapsama ${coverage}% | Son eklenme: ${lastText}`;
    } catch (error) {
        statusEl.textContent = 'Doküman RAG durumu alınamadı.';
    }
}

async function viewFileContent(fileId, fileName) {
    if (!currentProjectId) return;

    try {
        const response = await fetch(`${API_URL}/projects/${currentProjectId}/files/${fileId}`);
        if (!response.ok) {
            const err = await response.json().catch(() => ({}));
            showError('Dosya Yükleme Hatası', err.error || 'Dosya içeriği alınamadı');
            return;
        }

        const data = await response.json();
        const content = data.content || '';
        openFileViewerModal(fileName || data.file_name || 'Dosya Görüntüleme', content);
    } catch (error) {
        showError('Dosya Yükleme Hatası', error.message);
    }
}

async function buildDalmapMappingView(dalmap, sqlTables, sqlProcedures) {
    const sections = dalmap.sections || {};
    const classes = Array.isArray(sections.classes) ? sections.classes : [];
    const virtualTables = Array.isArray(sections.virtual_tables) ? sections.virtual_tables : [];
    const proxyTables = Array.isArray(sections.proxy_tables) ? sections.proxy_tables : [];
    const dalmapProcedures = Array.isArray(sections.procedures) ? sections.procedures : [];
    const dalmapFunctions = Array.isArray(sections.functions) ? sections.functions : [];

    const lines = [];
    lines.push(`DALMap: ${dalmap.file_name || 'DALMap'}`);
    lines.push(`Özet: ${proxyTables.length} proxy tablo, ${virtualTables.length} sanal tablo, ` +
        `${classes.length} CLASS, ${dalmapProcedures.length} SP, ${dalmapFunctions.length} fonksiyon`);
    lines.push('');

    // 1) CLASS -> fiziksel tablo eşlemeleri
    if (classes.length === 0) {
        lines.push('⚠️ Hiç CLASS tanımı bulunamadı.');
        lines.push('');
    } else {
        lines.push('CLASS → TABLO EŞLEMELERİ:');
        lines.push('');
        classes.forEach((cls, idx) => {
            const className = cls.name || cls['class'] || '<unknown>';
            const tableName = cls.table || '<yok>';
            lines.push(`${idx + 1}. CLASS: ${className}`);
            lines.push(`   TABLO: ${tableName}`);

            if (Array.isArray(cls.fields) && cls.fields.length > 0) {
                lines.push('   Alanlar:');
                cls.fields.forEach(f => {
                    const fieldName = f.name || f['column'] || f.field || '<unknown>';
                    const fieldType = f.type || f['datatype'] || '';
                    const pk = String(f.primarykey || '').toLowerCase() === 'true' ? ' [PK]' : '';
                    lines.push(`     - ${fieldName}${fieldType ? ` (${fieldType})` : ''}${pk}`);
                });
            } else {
                lines.push('   (Bu CLASS için alan bilgisi bulunamadı)');
            }

            // Show SQL schema if available
            const normalizedTable = (tableName || '').toLowerCase().split('.').pop();
            if (normalizedTable && sqlTables) {
                const sql = sqlTables[normalizedTable];
                if (sql) {
                    lines.push('   --- DB TABLO ŞEMASI (CREATE TABLE) ---');
                    const sqlLines = sql.split('\n').map(l => `     ${l}`);
                    lines.push(...sqlLines);
                }
            }

            // Find related stored procedures (by table name or class name)
            const normalizedClassName = (className || '').toLowerCase();
            const procMatches = [];
            if (sqlProcedures) {
                Object.keys(sqlProcedures).forEach(procName => {
                    const pn = procName.toLowerCase();
                    if (normalizedTable && pn.includes(normalizedTable)) {
                        procMatches.push(procName);
                    } else if (normalizedClassName && pn.includes(normalizedClassName)) {
                        procMatches.push(procName);
                    }
                });
            }

            if (procMatches.length > 0) {
                lines.push('   İlgili SP/Function (SQL):');
                procMatches.forEach(pn => lines.push(`     - ${pn}`));
            }

            lines.push('');
        });
    }

    // 2) Sanal tablo -> proxy tablo ilişkileri
    if (virtualTables.length > 0) {
        lines.push('SANAL TABLO → PROXY TABLO İLİŞKİLERİ:');
        lines.push('');
        virtualTables.forEach((vt, idx) => {
            const refs = Array.isArray(vt.proxy_tables) ? vt.proxy_tables : [];
            const refNames = refs.map(r => r.name || r['name'] || '').filter(Boolean);
            lines.push(`${idx + 1}. VT: ${vt.name || '<unknown>'}`);
            lines.push(`   PT: ${refNames.length ? refNames.join(', ') : '<yok>'}`);
        });
        lines.push('');
    }

    // 3) Proxy tablo -> fiziksel tablo
    if (proxyTables.length > 0) {
        lines.push('PROXY TABLO → FİZİKSEL TABLO:');
        lines.push('');
        proxyTables.forEach((pt, idx) => {
            const fieldCount = Array.isArray(pt.fields) ? pt.fields.length : 0;
            const db = pt.db ? ` [db: ${pt.db}]` : '';
            lines.push(`${idx + 1}. ${pt.name || '<unknown>'} → ${pt.table || '<yok>'}${db} (${fieldCount} alan)`);
        });
        lines.push('');
    }

    // 4) DALMap içindeki SP / FUNCTION tanımları
    const dalmapCallables = [
        ...dalmapProcedures.map(p => ({ kind: 'SP', item: p })),
        ...dalmapFunctions.map(f => ({ kind: 'FUNCTION', item: f })),
    ];
    if (dalmapCallables.length > 0) {
        lines.push('DALMAP SP / FONKSİYON TANIMLARI:');
        lines.push('');
        dalmapCallables.forEach(({ kind, item }, idx) => {
            const params = Array.isArray(item.params) ? item.params.length : 0;
            const db = item.db ? ` [db: ${item.db}]` : '';
            lines.push(`${idx + 1}. ${kind}: ${item.name || item.id || '<unknown>'}${db} (${params} parametre)`);
        });
        lines.push('');
    }

    // 5) SQL kaynaklarından çıkarılan prosedürler
    const procedures = sqlProcedures || {};
    const procNames = Object.keys(procedures);
    if (procNames.length > 0) {
        lines.push('SQL PROSEDÜRLERİ / FONKSİYONLARI:');
        lines.push('');
        procNames.forEach(name => {
            lines.push(`- ${name}`);
        });
    }

    return lines.join('\n');
}

async function loadDalmapFiles() {
    if (!currentProjectId) return;

    const container = document.getElementById('dalmapList');
    if (!container) return;
    container.innerHTML = '<div style="color:#666;">DALMap dosyaları yükleniyor...</div>';

    try {
        const resp = await fetch(`${API_URL}/projects/${currentProjectId}/dalmaps`);
        if (!resp.ok) {
            container.innerHTML = `<div style="color:#c0392b;">Hata: ${resp.status}</div>`;
            return;
        }

        const data = await resp.json();
        const dalmaps = Array.isArray(data.dalmaps) ? data.dalmaps : [];
        const sqlTables = (data.sql_tables && typeof data.sql_tables === 'object') ? data.sql_tables : {};
        const sqlProcedures = (data.sql_procedures && typeof data.sql_procedures === 'object') ? data.sql_procedures : {};

        if (!dalmaps.length) {
            container.innerHTML = '<div style="color:#666;">Bu projede DALMap dosyası bulunamadı.</div>';
            return;
        }

        container.innerHTML = '';
        dalmaps.forEach(d => {
            const item = document.createElement('div');
            item.style.cssText = 'padding:8px; border:1px solid #e1e7ee; border-radius:6px; margin-bottom:8px; background:#fff; display:flex; justify-content:space-between; align-items:flex-start;';

            const info = document.createElement('div');
            const title = document.createElement('div');
            title.style.fontWeight = '600';
            title.textContent = d.file_name || 'DALMap';
            const meta = document.createElement('div');
            meta.style.fontSize = '12px';
            meta.style.color = '#555';
            meta.textContent = `Oluşturulma: ${new Date(d.created_at).toLocaleString('tr-TR')}`;
            info.appendChild(title);
            info.appendChild(meta);

            const btn = document.createElement('button');
            btn.className = 'btn btn-secondary';
            btn.style.fontSize = '12px';
            btn.textContent = 'Göster';
            btn.onclick = async () => {
                const mappedView = await buildDalmapMappingView(d, sqlTables, sqlProcedures);
                openFileViewerModal(d.file_name || 'DALMap', mappedView);
            };

            const deleteBtn = document.createElement('button');
            deleteBtn.className = 'btn btn-secondary';
            deleteBtn.style.cssText = 'font-size:12px; color:#c0392b;';
            deleteBtn.textContent = '🗑 Sil';
            deleteBtn.onclick = (e) => { e.stopPropagation(); deleteDalmapFile(d.id, d.file_name); };

            const actions = document.createElement('div');
            actions.style.cssText = 'display:flex; gap:6px; flex-shrink:0;';
            actions.appendChild(btn);
            actions.appendChild(deleteBtn);

            item.appendChild(info);
            item.appendChild(actions);
            container.appendChild(item);
        });
    } catch (error) {
        container.innerHTML = `<div style="color:#c0392b;">Hata: ${error.message}</div>`;
    }
}

async function deleteProjectDocument(fileName) {
    if (!currentProjectId || !fileName) return;
    if (!confirm(`"${fileName}" dokümanını ve RAG indeksini silmek istediğinizden emin misiniz?`)) return;

    try {
        const response = await fetch(
            `${API_URL}/projects/${currentProjectId}/docs/file/${encodeURIComponent(fileName)}`,
            { method: 'DELETE' }
        );
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            alert(`Silme başarısız: ${data.error || response.status}`);
            return;
        }
        await loadFiles();
    } catch (error) {
        alert(`Silme hatası: ${error.message}`);
    }
}

async function deleteDalmapFile(dalmapId, fileName) {
    if (!currentProjectId || !dalmapId) return;
    if (!confirm(`"${fileName || 'DALMap'}" konfigürasyonunu ve RAG indeksini silmek istediğinizden emin misiniz?`)) return;

    try {
        const response = await fetch(
            `${API_URL}/projects/${currentProjectId}/dalmaps/${dalmapId}`,
            { method: 'DELETE' }
        );
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            alert(`Silme başarısız: ${data.error || response.status}`);
            return;
        }
        await loadFiles();
    } catch (error) {
        alert(`Silme hatası: ${error.message}`);
    }
}

function filterFiles() {
    const query = (document.getElementById('fileFilterInput')?.value || '').trim().toLowerCase();
    const type = (document.getElementById('fileFilterType')?.value || 'all');

    const list = document.getElementById('filesList');
    list.innerHTML = '';

    const filteredSources = allSourceFiles.filter(f => {
        if (type === 'doc') return false;
        if (!query) return true;
        return (`${f.file_name} ${f.file_path} ${f.language || ''}`).toLowerCase().includes(query);
    });

    const filteredDocs = allDocuments.filter(d => {
        if (type === 'source') return false;
        if (!query) return true;
        return (`${d.file_name} ${d.file_path} ${d.document_type || ''}`).toLowerCase().includes(query);
    });

        if (filteredSources.length === 0 && filteredDocs.length === 0) {
        const empty = document.createElement('p');
        empty.style.cssText = 'color:#666; padding:10px;';
        empty.textContent = 'Bu filtreye uyan dosya bulunamadı.';
        list.appendChild(empty);
        return;
    }

    if (filteredSources.length > 0) {
        // Bring files containing @Service to the top
        filteredSources.sort((a, b) => {
            if ((a.is_service ? 1 : 0) === (b.is_service ? 1 : 0)) return 0;
            return (a.is_service ? -1 : 1);
        });
        const header = document.createElement('h4');
        header.style.cssText = 'margin: 0 0 10px 0; color: #2c3e50; border-bottom: 1px solid #eee; padding-bottom: 6px;';
        header.textContent = `📄 Kaynak Dosyalar (${filteredSources.length})`;
        list.appendChild(header);

        filteredSources.forEach(file => {
            const item = document.createElement('div');
            item.className = 'file-item';
            item.style.cssText = 'display:flex; justify-content:space-between; align-items:flex-start; gap:8px;';

            const infoDiv = document.createElement('div');
            infoDiv.style.flex = '1';
            const nameEl = document.createElement('h4');
            nameEl.style.margin = '0 0 2px 0';
            nameEl.textContent = file.file_name;
            if (file.is_service) {
                const badge = document.createElement('span');
                badge.className = 'badge service-badge';
                badge.style.cssText = 'background:#f39c12;color:#fff;padding:2px 6px;border-radius:12px;margin-left:8px;font-size:11px;';
                badge.textContent = 'SERVICE';
                nameEl.appendChild(badge);
            }
            const pathEl = document.createElement('p');
            pathEl.style.cssText = 'font-size:12px; color:#666; margin:2px 0;';
            pathEl.textContent = file.file_path;
            const langEl = document.createElement('small');
            langEl.textContent = `Dil: ${file.language || 'bilinmiyor'}`;
            infoDiv.appendChild(nameEl);
            infoDiv.appendChild(pathEl);
            infoDiv.appendChild(langEl);

            const analyzeBtn = document.createElement('button');
            analyzeBtn.className = 'btn btn-secondary';
            analyzeBtn.style.cssText = 'font-size:11px; padding:4px 8px; white-space:nowrap; flex-shrink:0;';
            analyzeBtn.textContent = '🔍 Analiz Et';
            analyzeBtn.onclick = (e) => { e.stopPropagation(); analyzeFileById(file.id, file.file_name, analyzeBtn); };

            item.appendChild(infoDiv);
            item.appendChild(analyzeBtn);
            item.style.cursor = 'pointer';
            item.onclick = () => viewFileContent(file.id, file.file_name);
            list.appendChild(item);
        });
    }

    if (filteredDocs.length > 0) {
        const header = document.createElement('h4');
        header.style.cssText = 'margin: 16px 0 10px 0; color: #2c3e50; border-bottom: 1px solid #eee; padding-bottom: 6px;';
        header.textContent = `📁 Dokümanlar / RAG Dosyaları (${filteredDocs.length})`;
        list.appendChild(header);

        filteredDocs.forEach(doc => {
            const item = document.createElement('div');
            item.className = 'file-item';
            item.style.cssText = 'display:flex; justify-content:space-between; align-items:flex-start; gap:8px;';
            const infoDiv = document.createElement('div');
            infoDiv.style.cssText = 'flex:1; cursor:pointer;';
            infoDiv.onclick = () => viewDocumentFromChat(doc.file_name);
            const nameEl = document.createElement('h4');
            nameEl.textContent = doc.file_name;
            const pathEl = document.createElement('p');
            pathEl.style.cssText = 'font-size:12px; color:#666; margin:2px 0;';
            pathEl.textContent = doc.file_path;
            const typeEl = document.createElement('small');
            typeEl.textContent = `Tip: ${doc.document_type || 'doküman'} • RAG`;
            infoDiv.appendChild(nameEl);
            infoDiv.appendChild(pathEl);
            infoDiv.appendChild(typeEl);

            const deleteBtn = document.createElement('button');
            deleteBtn.className = 'btn btn-secondary';
            deleteBtn.style.cssText = 'font-size:11px; padding:4px 8px; white-space:nowrap; flex-shrink:0; color:#c0392b;';
            deleteBtn.textContent = '🗑 Sil';
            deleteBtn.onclick = (e) => { e.stopPropagation(); deleteProjectDocument(doc.file_name); };

            item.appendChild(infoDiv);
            item.appendChild(deleteBtn);
            list.appendChild(item);
        });
    }
}

function clearFileFilter() {
    const input = document.getElementById('fileFilterInput');
    const typeEl = document.getElementById('fileFilterType');
    if (input) input.value = '';
    if (typeEl) typeEl.value = 'all';
    filterFiles();
}


// Add file to existing project (GELIS8)
async function addFileToProject(inputId = 'addFileInput') {
    const fileInput = document.getElementById(inputId);
    const file = fileInput.files[0];
    
    if (!file) {
        showError('Dosya Seçiniz', 'Lütfen eklemek için bir dosya seçiniz');
        return;
    }
    
    // Validate file type
    const fileName = file.name.toLowerCase();
    const validExtensions = ['.zip', '.war', '.jar', '.java', '.sql', '.py', '.js', '.ts', '.php', '.xml',
                             '.pdf', '.doc', '.docx', '.txt', '.md', '.xlsx', '.xls'];    const isValid = validExtensions.some(ext => fileName.endsWith(ext));
    
    if (!isValid) {
        showError('Geçersiz Dosya Tipi', `Desteklenmeyen dosya tipi: ${file.name}\n\nDesteklenen: ZIP, WAR, JAR, Java, Python, JavaScript, SQL, PDF, DOC, DOCX, TXT, MD, XLSX, XLS`);
        return;
    }
    
    const progressDiv = document.getElementById('addFileProgress');
    const progressBar = document.getElementById('addFileProgressBar');
    const progressText = document.getElementById('addFileProgressText');
    
    progressDiv.style.display = 'block';
    progressBar.style.width = '0%';
    progressText.textContent = `Yükleniyor: ${file.name}...`;
    
    const formData = new FormData();
    formData.append('file', file);
    
    try {
        // Simulate progress
        let simulatedProgress = 0;
        const progressInterval = setInterval(() => {
            if (simulatedProgress < 90) {
                simulatedProgress += Math.random() * 30;
                if (simulatedProgress > 90) simulatedProgress = 90;
                progressBar.style.width = simulatedProgress + '%';
            }
        }, 300);
        
        const response = await fetch(`${API_URL}/projects/${currentProjectId}/add-file`, {
            method: 'POST',
            body: formData
        });
        
        clearInterval(progressInterval);
        
        if (response.ok) {
            const result = await response.json();
            progressBar.style.width = '100%';
            progressText.textContent = `✓ Dosya yüklendi, analiz başlatılıyor...`;

            // If a single source code file was added, auto-analyze it
            if (result.added_file_id) {
                let funcCount = 0;
                try {
                    progressText.textContent = `🔍 Fonksiyonlar çıkarılıyor: ${result.file_name}...`;
                    const analyzeResp = await fetch(
                        `${API_URL}/analysis/project/${currentProjectId}/analyze-single-file/${result.added_file_id}`,
                        { method: 'POST' }
                    );
                    if (analyzeResp.ok) {
                        const analyzeResult = await analyzeResp.json();
                        funcCount = analyzeResult.functions_found || 0;
                    }
                } catch (e) {
                    console.warn('Otomatik analiz başlatılamadı:', e);
                }
                progressText.textContent = `✓ Tamamlandı! ${funcCount} fonksiyon çıkarıldı`;
                setTimeout(() => {
                    fileInput.value = '';
                    progressDiv.style.display = 'none';
                    loadFiles();
                    loadFunctions();
                    showSuccess('Dosya Ekleme', `${result.file_name} eklendi, ${funcCount} fonksiyon çıkarıldı`);
                }, 1200);
            } else {
                // ZIP/doc uploads
                setTimeout(() => {
                    fileInput.value = '';
                    progressDiv.style.display = 'none';
                    loadFiles();
                    showSuccess('Dosya Ekleme', `${result.files_processed} kaynak dosya, ${result.documents_added} doküman başarıyla eklendi`);
                }, 1200);
            }
        } else {
            const error = await response.json();
            clearInterval(progressInterval);
            progressDiv.style.display = 'none';
            showError('Dosya Ekleme Hatası', error.error || 'Dosya eklenirken hata oluştu');
        }
    } catch (error) {
        console.error('Dosya ekleme hatası:', error);
        progressDiv.style.display = 'none';
        showError('Dosya Ekleme Hatası', error.message || 'Bilinmeyen bir hata oluştu');
    }
}

async function rebuildDocumentsRag() {
    if (!currentProjectId) {
        showError('Proje Seçilmedi', 'Önce bir proje seçin.');
        return;
    }

    const ok = confirm('Mevcut doküman kayıtları tekrar chunklanıp RAG indeksine alınacak. Devam edilsin mi?');
    if (!ok) return;

    const btn = document.getElementById('rebuildDocsRagBtn');
    const originalText = btn ? btn.textContent : '';
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Yenileniyor...';
    }

    try {
        const response = await fetch(`${API_URL}/projects/${currentProjectId}/docs/rebuild-rag`, {
            method: 'POST',
        });
        const result = await response.json().catch(() => ({}));

        if (response.ok) {
            const processed = result.documents_processed || 0;
            const chunks = result.chunks_created || 0;
            const skipped = result.documents_skipped || 0;
            showSuccess('Doküman RAG Yenileme', `${processed} doküman işlendi, ${chunks} chunk oluşturuldu, ${skipped} doküman atlandı`);
            loadFiles();
            updateDocumentsRagStatus();
        } else {
            showError('Doküman RAG Yenileme Hatası', result.error || `HTTP ${response.status}`);
        }
    } catch (error) {
        showError('Doküman RAG Yenileme Hatası', error.message || 'Bilinmeyen hata');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = originalText || '♻ Dokümanları RAG’e Yeniden Al';
        }
    }
}

async function analyzeFileById(fileId, fileName, btn) {
    if (!fileId || !currentProjectId) return;
    const original = btn.textContent;
    btn.disabled = true;
    btn.textContent = '⏳ Analiz ediliyor...';
    try {
        const resp = await fetch(
            `${API_URL}/analysis/project/${currentProjectId}/analyze-single-file/${fileId}`,
            { method: 'POST' }
        );
        if (resp.ok) {
            const result = await resp.json();
            const cnt = result.functions_found || 0;
            btn.textContent = `✓ ${cnt} fonksiyon`;
            loadFunctions();
            showSuccess('Analiz Tamamlandı', `${fileName}: ${cnt} fonksiyon çıkarıldı`);
        } else {
            const err = await resp.json().catch(() => ({}));
            btn.textContent = '❌ Hata';
            showError('Analiz Hatası', err.error || `HTTP ${resp.status}`);
        }
    } catch (e) {
        btn.textContent = '❌ Hata';
        showError('Analiz Hatası', e.message || 'Bilinmeyen hata');
    } finally {
        setTimeout(() => { btn.disabled = false; btn.textContent = original; }, 3000);
    }
}


// ============================================
// SECTION: Settings
// ============================================

async function loadSettings() {
    try {
        const apiUrlInput = document.getElementById('apiUrl');
        const providerSelect = document.getElementById('aiProvider');
        const queueLimitInput = document.getElementById('globalAiQueueLimit');
        let userApiUrl = '';
        let userModel = '';
        let userPreferences = {};

        // Load per-user settings first (includes ai_api_url)
        const userSettingsResp = await fetch(`${API_URL}/users/settings`);
        if (userSettingsResp.ok) {
            const userSettings = await userSettingsResp.json();
            userApiUrl = (userSettings.ai_api_url || '').trim();
            userModel = (userSettings.ai_model || '').trim();
            try {
                userPreferences = userSettings.preferences ? JSON.parse(userSettings.preferences) : {};
            } catch (_err) {
                userPreferences = {};
            }
            if (apiUrlInput && userApiUrl) {
                apiUrlInput.value = userApiUrl;
            }
            if (queueLimitInput) {
                queueLimitInput.value = userPreferences.ai_queue_limit || 2;
            }
            if (typeof setGlobalAiQueueLimit === 'function') {
                setGlobalAiQueueLimit(userPreferences.ai_queue_limit || 2);
            }
            // GELIS23: show whether a per-user API key already exists (never prefill it)
            const userKeyInput = document.getElementById('userApiKey');
            if (userKeyInput) {
                userKeyInput.value = '';
                userKeyInput.placeholder = userSettings.ai_api_key_set
                    ? 'Kayıtlı anahtar var — değişmez, doldurursanız değiştirilir'
                    : 'Boş bırakılırsa değişmez';
            }
        }

        // Load global AI parameters
        const response = await fetch(`${API_URL}/ai-settings/`);
        const settings = await response.json();

        // Fallback to global api_url if user-specific value is empty
        if (apiUrlInput && !userApiUrl && settings.api_url !== undefined) {
            apiUrlInput.value = settings.api_url;
        }

        if (providerSelect) {
            providerSelect.value = settings.provider || 'lmstudio';
        }

        // Load settings into form
        if (settings.temperature !== undefined) {
            const tempInput = document.getElementById('temperature');
            if (tempInput) {
                tempInput.value = settings.temperature;
                const tempValue = document.getElementById('temperatureValue');
                if (tempValue) tempValue.textContent = settings.temperature;
            }
        }

        if (settings.top_p !== undefined) {
            const topPInput = document.getElementById('topP');
            if (topPInput) {
                topPInput.value = settings.top_p;
                const topPValue = document.getElementById('topPValue');
                if (topPValue) topPValue.textContent = settings.top_p;
            }
        }

        if (settings.max_tokens !== undefined) {
            const maxTokensInput = document.getElementById('maxTokens');
            if (maxTokensInput) {
                maxTokensInput.value = settings.max_tokens;
            }
        }

        if (settings.timeout !== undefined) {
            const timeoutInput = document.getElementById('timeout');
            if (timeoutInput) {
                timeoutInput.value = settings.timeout;
            }
        }

        if (settings.frequency_penalty !== undefined) {
            const freqInput = document.getElementById('frequencyPenalty');
            if (freqInput) {
                freqInput.value = settings.frequency_penalty;
                const freqValue = document.getElementById('frequencyPenaltyValue');
                if (freqValue) freqValue.textContent = settings.frequency_penalty;
            }
        }

        if (settings.presence_penalty !== undefined) {
            const presInput = document.getElementById('presencePenalty');
            if (presInput) {
                presInput.value = settings.presence_penalty;
                const presValue = document.getElementById('presencePenaltyValue');
                if (presValue) presValue.textContent = settings.presence_penalty;
            }
        }

        if (settings.retry_count !== undefined) {
            const retryInput = document.getElementById('retryCount');
            if (retryInput) {
                retryInput.value = settings.retry_count;
            }
        }

        // GELIS23: Embedding (RAG) settings + API key placeholders (keys are never prefilled)
        const embeddingModelInput = document.getElementById('embeddingModel');
        if (embeddingModelInput) {
            embeddingModelInput.value = settings.embedding_model || '';
        }
        const embeddingUrlInput = document.getElementById('embeddingApiUrl');
        if (embeddingUrlInput) {
            embeddingUrlInput.value = settings.embedding_api_url || '';
        }
        const embeddingKeyInput = document.getElementById('embeddingApiKey');
        if (embeddingKeyInput) {
            embeddingKeyInput.value = '';
            embeddingKeyInput.placeholder = settings.embedding_api_key_set
                ? 'Kayıtlı anahtar var — değişmez, doldurursanız değiştirilir'
                : 'Boş bırakılırsa değişmez';
        }
        const globalKeyInput = document.getElementById('globalApiKey');
        if (globalKeyInput) {
            globalKeyInput.value = '';
            globalKeyInput.placeholder = settings.api_key_set
                ? 'Kayıtlı anahtar var — değişmez, doldurursanız değiştirilir'
                : 'Boş bırakılırsa değişmez';
        }

        // GELIS24: model selection (per-user, global fallback) + metadata
        const modelInput = document.getElementById('aiModel');
        const savedModel = userModel || settings.model_name || '';
        if (modelInput) {
            setModelSelectValue(savedModel);
        }
        window._aiModelMetadata = {};
        window._aiModelBaseline = {
            model: savedModel,
            maxTokens: settings.max_tokens
        };
        updateModelInfo();

        // Baseline for change detection in saveLMSettings (test-before-save only for changes)
        window._aiEmbeddingBaseline = {
            model: settings.embedding_model || '',
            url: settings.embedding_api_url || '',
            chatApiUrl: apiUrlInput ? apiUrlInput.value.trim() : ''
        };

        console.log('Settings loaded from database:', settings);

        // GELIS24: model listesini ayarlar açıldığında sessizce yükle
        bindModelAutoLoad();
        if (apiUrlInput && apiUrlInput.value.trim()) {
            loadModels(false);
        }
    } catch (error) {
        console.error('Ayarlar yükleme hatası:', error);
    }
}

// GELIS24: API URL veya anahtar değiştiğinde model listesini yenile
function bindModelAutoLoad() {
    if (window._aiModelListenersBound) return;
    window._aiModelListenersBound = true;
    ['userApiKey', 'apiUrl'].forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        el.addEventListener('change', () => loadModels(false));
        el.addEventListener('blur', () => loadModels(false));
    });
    const modelInput = document.getElementById('aiModel');
    if (modelInput) {
        modelInput.addEventListener('change', updateModelInfo);
    }
}

// Seçili modeli dropdown'da göster; kayıtlı model listede yoksa geçici
// bir seçenek olarak ekle (sunucu erişilemezken seçim kaybolmasın).
function setModelSelectValue(value) {
    const select = document.getElementById('aiModel');
    if (!select) return;
    const modelId = (value || '').trim();
    if (!modelId) {
        select.value = '';
        return;
    }
    let option = Array.from(select.options).find(opt => opt.value === modelId);
    if (!option) {
        option = document.createElement('option');
        option.value = modelId;
        option.textContent = `${modelId} (kayıtlı)`;
        select.appendChild(option);
    }
    select.value = modelId;
}

async function saveLMSettings() {
    const providerValue = (document.getElementById('aiProvider')?.value || 'lmstudio').trim();
    const apiUrlValue = document.getElementById('apiUrl').value.trim();
    const queueLimitValue = parseInt(document.getElementById('globalAiQueueLimit').value, 10);
    const tempValue = parseFloat(document.getElementById('temperature').value);
    const topPValue = parseFloat(document.getElementById('topP').value);
    const maxTokensValue = parseInt(document.getElementById('maxTokens').value);
    const timeoutValue = parseInt(document.getElementById('timeout').value);
    const frequencyPenaltyValue = parseFloat(document.getElementById('frequencyPenalty').value);
    const presencePenaltyValue = parseFloat(document.getElementById('presencePenalty').value);
    const retryCountValue = parseInt(document.getElementById('retryCount').value);

    // GELIS23: API keys + embedding fields
    const userKeyValue = (document.getElementById('userApiKey')?.value || '').trim();
    const globalKeyValue = (document.getElementById('globalApiKey')?.value || '').trim();
    const embeddingKeyValue = (document.getElementById('embeddingApiKey')?.value || '').trim();
    const clearKeys = document.getElementById('clearApiKeys')?.checked === true;
    const embeddingModelValue = (document.getElementById('embeddingModel')?.value || '').trim();
    const embeddingUrlValue = (document.getElementById('embeddingApiUrl')?.value || '').trim();
    const modelValue = (document.getElementById('aiModel')?.value || '').trim();

    const settings = {
        provider: { value: providerValue, type: 'string' },
        temperature: { value: tempValue, type: 'float' },
        top_p: { value: topPValue, type: 'float' },
        max_tokens: { value: maxTokensValue, type: 'integer' },
        timeout: { value: timeoutValue, type: 'integer' },
        frequency_penalty: { value: frequencyPenaltyValue, type: 'float' },
        presence_penalty: { value: presencePenaltyValue, type: 'float' },
        retry_count: { value: retryCountValue, type: 'integer' },
        embedding_model: { value: embeddingModelValue, type: 'string' },
        embedding_api_url: { value: embeddingUrlValue, type: 'string' }
    };

    // Model seçimi kullanıcı bazlıdır (user_settings.ai_model). Global
    // varsayılanı (ai_settings.model_name) yalnızca admin değiştirebilir;
    // normal kullanıcının seçimi diğer kullanıcıları etkilemez.
    if (currentUser && currentUser.role === 'admin') {
        settings.model_name = { value: modelValue, type: 'string' };
    }

    // API keys are only sent when typed or explicitly cleared (empty = unchanged)
    if (globalKeyValue) {
        settings.api_key = { value: globalKeyValue, type: 'string' };
    } else if (clearKeys) {
        settings.api_key = { value: '', type: 'string', clear: true };
    }
    if (embeddingKeyValue) {
        settings.embedding_api_key = { value: embeddingKeyValue, type: 'string' };
    } else if (clearKeys) {
        settings.embedding_api_key = { value: '', type: 'string', clear: true };
    }

    try {
        // Validate the AI server URL before saving
        if (!apiUrlValue) {
            throw new Error('Lütfen AI Sunucu URL’sini girin');
        }

        const testResult = await testLMConnection(apiUrlValue, providerValue, userKeyValue);
        if (testResult.status !== 'connected') {
            throw new Error(`Bağlantı testi başarısız: ${testResult.message || 'Bilinmeyen hata'}`);
        }

        // GELIS24: model seçiliyse gerçek bir yanıt testi de yap.
        // Uyarı niteliğindedir: test başarısız olsa da seçim kaydedilir.
        let generationWarning = '';
        if (modelValue) {
            const genResult = await testGeneration(false);
            if (genResult.status !== 'ok') {
                generationWarning = genResult.error || 'Bilinmeyen hata';
                console.warn('Yanıt testi başarısız (kayıt sürüyor):', generationWarning);
            }
        }

        // DZT-3: embedding testi yalnız embedding ile ilgili bir ayar değiştiyse koşulur
        const baseline = window._aiEmbeddingBaseline || {};
        const embeddingChanged =
            embeddingModelValue !== (baseline.model || '') ||
            embeddingUrlValue !== (baseline.url || '') ||
            embeddingKeyValue.length > 0 ||
            userKeyValue.length > 0 ||
            globalKeyValue.length > 0 ||
            clearKeys ||
            (!embeddingUrlValue && apiUrlValue !== (baseline.chatApiUrl || apiUrlValue));
        if (embeddingChanged) {
            const embResult = await testEmbedding(false);
            if (!embResult.available) {
                const detail = embResult.error || embResult.status_code || 'Bilinmeyen hata';
                throw new Error(`Embedding testi başarısız: ${detail}`);
            }
        }

        console.log('Saving settings:', settings);

        let existingPreferences = {};
        try {
            const currentUserSettingsResponse = await fetch(`${API_URL}/users/settings`);
            if (currentUserSettingsResponse.ok) {
                const currentUserSettings = await currentUserSettingsResponse.json();
                existingPreferences = currentUserSettings.preferences ? JSON.parse(currentUserSettings.preferences) : {};
            }
        } catch (_err) {
            existingPreferences = {};
        }

        const nextPreferences = {
            ...existingPreferences,
            ai_queue_limit: Math.max(1, Math.min(8, queueLimitValue || 2))
        };

        // Save per-user AI server URL (+ optional per-user API key/model)
        const userSettingsPayload = {
            ai_api_url: apiUrlValue,
            ai_model: modelValue,
            preferences: JSON.stringify(nextPreferences)
        };
        if (userKeyValue) {
            userSettingsPayload.ai_api_key = userKeyValue;
        } else if (clearKeys) {
            userSettingsPayload.ai_api_key = '';
        }
        const userSettingsResponse = await fetch(`${API_URL}/users/settings`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(userSettingsPayload)
        });

        if (!userSettingsResponse.ok) {
            const errData = await userSettingsResponse.json().catch(() => ({}));
            throw new Error(errData.error || 'Failed to save user AI server URL');
        }

        for (const [key, setting] of Object.entries(settings)) {
            const response = await fetch(`${API_URL}/ai-settings/${key}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    value: setting.value,
                    type: setting.type,
                    ...(setting.clear ? { clear: true } : {})
                })
            });

            if (!response.ok) {
                throw new Error(`Failed to save ${key}: ${response.statusText}`);
            }

            console.log(`Setting ${key} saved successfully`);
        }

        if (typeof setGlobalAiQueueLimit === 'function') {
            setGlobalAiQueueLimit(nextPreferences.ai_queue_limit);
        }

        // Reset key inputs + refresh baseline after successful save
        const keyInputs = ['userApiKey', 'globalApiKey', 'embeddingApiKey'];
        keyInputs.forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = '';
        });
        if (clearKeys) {
            const clearBox = document.getElementById('clearApiKeys');
            if (clearBox) clearBox.checked = false;
        }
        window._aiEmbeddingBaseline = {
            model: embeddingModelValue,
            url: embeddingUrlValue,
            chatApiUrl: apiUrlValue
        };
        loadSettings();

        if (generationWarning) {
            showWarning('Ayarlar kaydedildi', `Model seçimi kaydedildi ancak yanıt testi başarısız: ${generationWarning}`);
        } else {
            showSuccess('Başarılı', 'Ayarlar kaydedildi ve sisteme uygulandı');
        }
    } catch (error) {
        console.error('Ayarlar Kaydetme Hatası:', error);
        showError('Ayarlar Kaydetme Hatası', 'Ayarlar kaydedilirken hata oluştu: ' + error.message);
    }
}

async function testLMConnection(apiUrl, providerOverride, apiKey) {
    const provider = (providerOverride || document.getElementById('aiProvider')?.value || 'lmstudio').trim();
    const targetUrl = (typeof apiUrl === 'string' && apiUrl)
        ? apiUrl
        : (document.getElementById('apiUrl')?.value || '').trim();

    try {
        const body = { api_url: targetUrl, provider };
        if (apiKey) body.api_key = apiKey;
        const response = await fetch(`${API_URL}/ai-settings/provider/test`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        const result = await response.json();

        const resultDiv = document.getElementById('connectionResult');
        if (!resultDiv) return result;

        if (result.status === 'connected') {
            resultDiv.textContent = '✓ Bağlantı başarılı!';
            resultDiv.className = 'success';
        } else {
            resultDiv.textContent = '✗ Bağlantı başarısız: ' + result.message + _retryHint(result);
            resultDiv.className = 'error';
        }

        return result;
    } catch (error) {
        const resultDiv = document.getElementById('connectionResult');
        if (resultDiv) {
            resultDiv.textContent = 'Hata: ' + error;
            resultDiv.className = 'error';
        }
        return { status: 'error', message: error.message || String(error) };
    }
}

// GELIS25: rate-limit hatalarında kalan bekleme süresini metne ekler.
function _retryHint(result) {
    const raw = result ? (result.retry_after_seconds ?? result.retryAfter) : null;
    const seconds = Number(raw);
    if (!seconds || seconds <= 0) return '';
    return ` — yaklaşık ${Math.ceil(seconds)} sn sonra tekrar deneyin`;
}

// GELIS24: model listesi + meta veri istekleri için ortak gövde.
// Kayıtlı anahtarlar sunucuda zaten mevcut olduğundan yalnızca kullanıcının
// bu oturumda yazdığı anahtar gönderilir (global anahtar farklı URL'ye sızmaz).
function _modelRequestPayload() {
    const payload = {};
    const apiUrl = (document.getElementById('apiUrl')?.value || '').trim();
    const provider = (document.getElementById('aiProvider')?.value || 'lmstudio').trim();
    const userKey = (document.getElementById('userApiKey')?.value || '').trim();
    if (apiUrl) payload.api_url = apiUrl;
    if (provider) payload.provider = provider;
    if (userKey) payload.api_key = userKey;
    return payload;
}

async function loadModels(showUi = true) {
    const infoDiv = document.getElementById('modelInfo');
    if (showUi && infoDiv) {
        infoDiv.textContent = '⏳ Modeller yükleniyor...';
        infoDiv.className = '';
    }
    try {
        const response = await fetch(`${API_URL}/ai-settings/models`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(_modelRequestPayload())
        });
        const result = await response.json();
        const models = Array.isArray(result.models) ? result.models : [];

        const select = document.getElementById('aiModel');
        const previous = select ? select.value : '';
        if (select) {
            select.innerHTML = '';
            const placeholder = document.createElement('option');
            placeholder.value = '';
            placeholder.textContent = '— Model seçin —';
            select.appendChild(placeholder);
            models.forEach(model => {
                const option = document.createElement('option');
                option.value = model.id;
                const bits = [];
                if (model.context_length) bits.push(`ctx ${model.context_length}`);
                if (model.max_output_tokens) bits.push(`max çıktı ${model.max_output_tokens}`);
                if (model.quantization) bits.push(model.quantization);
                option.textContent = bits.length ? `${model.id} — ${bits.join(' · ')}` : model.id;
                select.appendChild(option);
            });
        }

        window._aiModelMetadata = {};
        models.forEach(model => { window._aiModelMetadata[model.id] = model; });

        // Mevcut seçimi koru. Kayıtlı model listede yoksa ilk gerçek modeli seç;
        // liste hiç yüklenemediyse kayıtlı değeri kaybetme.
        const baselineModel = (window._aiModelBaseline && window._aiModelBaseline.model) || '';
        const keep = previous || baselineModel;
        const keepExists = keep && models.some(model => model.id === keep);
        if (keepExists) {
            setModelSelectValue(keep);
        } else if (models.length) {
            setModelSelectValue(models[0].id);
        } else if (keep) {
            setModelSelectValue(keep);
        }
        updateModelInfo();

        if (showUi && infoDiv) {
            if (result.error) {
                infoDiv.textContent = `✗ Modeller yüklenemedi: ${result.error}${_retryHint(result)}`;
                infoDiv.className = 'error';
            } else {
                infoDiv.textContent = `✓ ${models.length} model bulundu (${result.api_url || ''})`;
                infoDiv.className = 'success';
            }
        }
        return result;
    } catch (error) {
        const result = { models: [], error: error.message || String(error) };
        if (showUi && infoDiv) {
            infoDiv.textContent = 'Hata: ' + result.error;
            infoDiv.className = 'error';
        }
        return result;
    }
}

// Seçili modelin meta verisini göster ve maxTokens üst sınırını uyarla.
function updateModelInfo() {
    const infoDiv = document.getElementById('modelInfo');
    const modelInput = document.getElementById('aiModel');
    const maxTokensInput = document.getElementById('maxTokens');
    if (!infoDiv || !modelInput) return;

    const modelId = (modelInput.value || '').trim();
    if (!modelId) {
        infoDiv.textContent = '';
        return;
    }
    const meta = (window._aiModelMetadata || {})[modelId];
    if (!meta) {
        infoDiv.textContent = 'Model bilgisi yok — "Modelleri Yükle" ile meta verileri getirebilirsiniz.';
        return;
    }

    const bits = [];
    if (meta.context_length) bits.push(`Bağlam: ${meta.context_length}`);
    if (meta.max_output_tokens) bits.push(`Maks. çıktı: ${meta.max_output_tokens}`);
    if (meta.suggested_max_tokens) bits.push(`Önerilen max_tokens: ${meta.suggested_max_tokens}`);
    if (meta.quantization) bits.push(`Kuantizasyon: ${meta.quantization}`);
    if (meta.state) bits.push(`Durum: ${meta.state}`);
    infoDiv.textContent = bits.join(' · ');

    if (maxTokensInput && meta.suggested_max_tokens) {
        maxTokensInput.max = String(meta.suggested_max_tokens);
        if (parseInt(maxTokensInput.value, 10) > meta.suggested_max_tokens) {
            maxTokensInput.value = meta.suggested_max_tokens;
        }
    }
}

// GELIS24: gerçek bir sohbet tamamlama isteği ile modeli doğrula.
async function testGeneration(showUi = true) {
    const resultDiv = document.getElementById('generationTestResult');
    if (showUi && resultDiv) {
        resultDiv.textContent = '⏳ Yanıt testi çalışıyor...';
        resultDiv.className = '';
    }

    const payload = _modelRequestPayload();
    const model = (document.getElementById('aiModel')?.value || '').trim();
    if (model) payload.model = model;
    payload.max_tokens = 256;

    try {
        const response = await fetch(`${API_URL}/ai-settings/generation/test`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const result = await response.json();

        if (showUi && resultDiv) {
            if (result.status === 'ok') {
                const note = result.reasoning_only ? ' (yanıt reasoning alanında)' : '';
                resultDiv.textContent = `✓ Yanıt alındı (${result.model}, ${result.latency_ms} ms)${note}: ${result.reply}`;
                resultDiv.className = 'success';
            } else {
                resultDiv.textContent = `✗ Yanıt testi başarısız (${result.model || model || 'model yok'}): ${result.error || 'bilinmeyen hata'}${_retryHint(result)}`;
                resultDiv.className = 'error';
            }
        }
        return result;
    } catch (error) {
        const result = { status: 'error', error: error.message || String(error) };
        if (showUi && resultDiv) {
            resultDiv.textContent = 'Hata: ' + result.error;
            resultDiv.className = 'error';
        }
        return result;
    }
}

// GELIS23: Embedding endpoint testi (model/URL/anahtar kombinasyonu).
// showUi=false modu saveLMSettings test akışı için sessiz çalışır.
async function testEmbedding(showUi = true) {
    const payload = {};
    const model = (document.getElementById('embeddingModel')?.value || '').trim();
    const url = (document.getElementById('embeddingApiUrl')?.value || '').trim();
    const embKey = (document.getElementById('embeddingApiKey')?.value || '').trim();
    const userKey = (document.getElementById('userApiKey')?.value || '').trim();
    const globalKey = (document.getElementById('globalApiKey')?.value || '').trim();

    if (model) payload.embedding_model = model;
    if (url) payload.embedding_api_url = url;
    if (embKey) payload.embedding_api_key = embKey;
    const chatKey = userKey || globalKey;
    if (chatKey) payload.api_key = chatKey;

    const resultDiv = document.getElementById('embeddingTestResult');
    if (showUi && resultDiv) {
        resultDiv.textContent = '⏳ Embedding test ediliyor...';
        resultDiv.className = '';
    }

    try {
        const response = await fetch(`${API_URL}/ai-settings/embedding/test`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const result = await response.json();

        if (showUi && resultDiv) {
            if (result.available) {
                resultDiv.textContent = `✓ Embedding hazır: ${result.model} · boyut ${result.dim} · ${result.latency_ms} ms`;
                resultDiv.className = 'success';
            } else {
                resultDiv.textContent = `✗ Embedding kullanılamıyor (${result.api_url}): ${result.error || result.status_code || 'bilinmeyen hata'}`;
                resultDiv.className = 'error';
            }
        }
        return result;
    } catch (error) {
        const result = { available: false, error: error.message || String(error) };
        if (showUi && resultDiv) {
            resultDiv.textContent = 'Hata: ' + result.error;
            resultDiv.className = 'error';
        }
        return result;
    }
}

async function changePassword() {
    const currentPasswordInput = document.getElementById('currentPassword');
    const newPasswordInput = document.getElementById('newPassword');
    const confirmNewPasswordInput = document.getElementById('confirmNewPassword');

    if (!currentPasswordInput || !newPasswordInput || !confirmNewPasswordInput) {
        showError('Hata', 'Şifre alanları bulunamadı');
        return;
    }

    const currentPassword = currentPasswordInput.value;
    const newPassword = newPasswordInput.value;
    const confirmNewPassword = confirmNewPasswordInput.value;

    if (!currentPassword || !newPassword || !confirmNewPassword) {
        showError('Hata', 'Lütfen tüm şifre alanlarını doldurun');
        return;
    }

    if (newPassword.length < 4) {
        showError('Hata', 'Yeni şifre en az 4 karakter olmalı');
        return;
    }

    if (newPassword !== confirmNewPassword) {
        showError('Hata', 'Yeni şifreler eşleşmiyor');
        return;
    }

    if (newPassword === currentPassword) {
        showError('Hata', 'Yeni şifre mevcut şifreyle aynı olamaz');
        return;
    }

    try {
        const response = await fetch(`${API_URL}/users/change-password`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                current_password: currentPassword,
                new_password: newPassword
            })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || 'Şifre güncellenemedi');
        }

        currentPasswordInput.value = '';
        newPasswordInput.value = '';
        confirmNewPasswordInput.value = '';

        showSuccess('Başarılı', 'Şifreniz güncellendi');
    } catch (error) {
        showError('Hata', error.message || 'Şifre güncellenirken hata oluştu');
    }
}

// ============================================
// SECTION: Event Listeners
// ============================================

document.getElementById('temperature')?.addEventListener('input', (e) => {
    document.getElementById('temperatureValue').textContent = e.target.value;
});

document.getElementById('topP')?.addEventListener('input', (e) => {
    document.getElementById('topPValue').textContent = e.target.value;
});

document.getElementById('frequencyPenalty')?.addEventListener('input', (e) => {
    document.getElementById('frequencyPenaltyValue').textContent = e.target.value;
});

document.getElementById('presencePenalty')?.addEventListener('input', (e) => {
    document.getElementById('presencePenaltyValue').textContent = e.target.value;
});

// ============================================
// SECTION: Authentication
// ============================================

function checkSession() {
    const user = localStorage.getItem('currentUser');
    const loginSection = document.getElementById('loginSection');
    const navbar = document.getElementById('navbar');
    const mainContent = document.getElementById('mainContent');

    if (user) {
        currentUser = JSON.parse(user);
        // Show main UI, hide login
        if (loginSection) loginSection.style.display = 'none';
        if (navbar) navbar.style.display = 'flex';
        if (mainContent) mainContent.style.display = 'block';
        document.getElementById('userInfo').textContent = `👤 ${currentUser.username} (${currentUser.role})`;

        // GELIS42: aktif organizasyon bilgisi + secici
        if (typeof loadOrgContext === 'function') loadOrgContext();

        // Show admin/developer links based on role
        const adminLink = document.getElementById('adminLink');
        const permissionsLink = document.getElementById('permissionsLink');
        const uploadLink = document.getElementById('uploadLink');
        const teamsLink = document.getElementById('teamsLink');

        if (teamsLink) teamsLink.style.display = 'inline-block';

        if (currentUser.role === 'admin' || currentUser.is_superadmin) {
            if (adminLink) adminLink.style.display = 'inline-block';
            if (permissionsLink) permissionsLink.style.display = 'inline-block';
            if (uploadLink) uploadLink.style.display = 'inline-block';
        } else if (currentUser.role === 'developer') {
            if (adminLink) adminLink.style.display = 'none';
            if (permissionsLink) permissionsLink.style.display = 'inline-block';
            if (uploadLink) uploadLink.style.display = 'inline-block';
        } else {
            if (adminLink) adminLink.style.display = 'none';
            if (permissionsLink) permissionsLink.style.display = 'none';
            if (uploadLink) uploadLink.style.display = 'none';
        }

        return true;
    } else {
        // Show login, hide main UI
        if (loginSection) loginSection.style.display = 'block';
        if (navbar) navbar.style.display = 'none';
        if (mainContent) mainContent.style.display = 'none';
        return false;
    }
}

async function handleLogin(e) {
    e.preventDefault();

    const username = document.getElementById('loginUsername').value.trim();
    const password = document.getElementById('loginPassword').value;
    const errorDiv = document.getElementById('loginError');

    try {
        const response = await fetch(`${API_URL}/users/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        const data = await response.json();

        if (response.ok && data.user) {
            // Store user info
            localStorage.setItem('currentUser', JSON.stringify(data.user));
            currentUser = data.user;

            // Update UI
            errorDiv.style.display = 'none';
            document.getElementById('loginForm').reset();
            checkSession();

            // Load projects
            loadProjects();
        } else {
            const serverMessage = data.error || 'Giriş başarısız';
            if (response.status === 401) {
                errorDiv.textContent = `${serverMessage}. Demo: admin/admin123, developer/developer123 veya analyzer/analyzer123`;
            } else {
                errorDiv.textContent = serverMessage;
            }
            errorDiv.style.display = 'block';
        }
    } catch (error) {
        errorDiv.textContent = 'Sunucuya bağlanılamadı. Backend çalışıyor mu kontrol edin.';
        errorDiv.style.display = 'block';
    }
}

function logout() {
    // Call server logout
    fetch(`${API_URL}/users/logout`, {
        method: 'POST'
    }).then(() => {
        localStorage.removeItem('currentUser');
        currentUser = null;
        checkSession();
    }).catch(err => {
        // Even if server fails, still logout locally
        localStorage.removeItem('currentUser');
        currentUser = null;
        checkSession();
    });
}

// ============================================
// SECTION: Initialization
// ============================================

// Fetch Git repository info and populate branch list
async function fetchGitInfo() {
    const urlInput = document.getElementById('gitRepoUrl');
    const branchSelect = document.getElementById('gitBranch');
    const nameInput = document.getElementById('gitProjectName');
    const loader = document.getElementById('gitUrlLoader');

    const url = urlInput.value.trim();

    if (!url) {
        return;
    }

    // Show loader
    loader.style.display = 'block';
    branchSelect.innerHTML = '<option value="">Branch seçin...</option>';
    branchSelect.disabled = true;

    try {
        const response = await fetch(`${API_URL}/projects/git-info`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url })
        });

        if (!response.ok) {
            throw new Error('Repository bilgileri alınamadı');
        }

        const data = await response.json();

        // Populate branch dropdown
        branchSelect.innerHTML = '';
        data.branches.forEach(branch => {
            const option = document.createElement('option');
            option.value = branch;
            option.textContent = branch;
            if (branch === data.default_branch) {
                option.selected = true;
            }
            branchSelect.appendChild(option);
        });
        branchSelect.disabled = false;

        // Auto-fill project name if empty
        if (!nameInput.value && data.repo_name) {
            nameInput.value = data.repo_name;
        }

        // Show warning if any
        if (data.warning) {
            console.warn('Git info warning:', data.warning);
        }

    } catch (error) {
        console.error('Git info fetch error:', error);
        // Fallback to default branches
        branchSelect.innerHTML = `
            <option value="main">main</option>
            <option value="master">master</option>
            <option value="develop">develop</option>
        `;
        branchSelect.disabled = false;
    } finally {
        loader.style.display = 'none';
    }
}

document.addEventListener('DOMContentLoaded', async () => {
    // Setup login form
    const loginForm = document.getElementById('loginForm');
    if (loginForm) {
        loginForm.addEventListener('submit', handleLogin);
    }

    // Setup Git URL autocomplete
    const gitUrlInput = document.getElementById('gitRepoUrl');
    if (gitUrlInput) {
        // Debounce function to avoid too many requests
        let gitUrlTimeout;
        gitUrlInput.addEventListener('input', () => {
            clearTimeout(gitUrlTimeout);
            gitUrlTimeout = setTimeout(() => {
                const url = gitUrlInput.value.trim();
                // Check if it looks like a valid Git URL
                if (url && (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('git@'))) {
                    fetchGitInfo();
                }
            }, 1000); // Wait 1 second after user stops typing
        });

        // Also fetch on blur
        gitUrlInput.addEventListener('blur', () => {
            const url = gitUrlInput.value.trim();
            if (url && (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('git@'))) {
                fetchGitInfo();
            }
        });
    }

    // Global ESC key handler to close modals
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' || e.keyCode === 27) {
            // Close function modal if visible
            const functionModal = document.getElementById('functionModal');
            if (functionModal && functionModal.classList.contains('visible')) {
                closeFunctionModal();
                return;
            }

            // Close message modal if visible
            const messageModal = document.getElementById('messageModal');
            if (messageModal && messageModal.classList.contains('visible')) {
                closeMessageModal();
                return;
            }
        }
    });

    // Source code search - Enter key support
    const searchInput = document.getElementById('sourceCodeSearch');
    if (searchInput) {
        searchInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                searchInSourceCode();
            }
        });
    }

    // GELIS35: global search — Enter key support
    const globalSearchInput = document.getElementById('globalSearchInput');
    if (globalSearchInput) {
        globalSearchInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                runGlobalSearch();
            }
        });
    }

    // GELIS35: hash-based deep links (#/search?q=..., #/project/<id>/chat, ...)
    window.addEventListener('hashchange', () => {
        handleHashRoute();
    });

    // Check session on page load
    if (checkSession()) {
        const routed = await handleHashRoute();
        if (!routed) {
            loadProjects();
        }
    }
});

// ----------------------------------------------------
// GELIS3: Call Graph Modal Functions
// ----------------------------------------------------
let cyCallGraph = null;

async function showCallGraph(functionId) {
    if (!functionId) return;

    const modal = document.getElementById('callGraphModal');
    const loading = document.getElementById('cgLoadingIndicator');

    // Close the details modal to prevent overlay stacking issues
    const detailsModal = document.getElementById('functionModal');
    if (detailsModal) detailsModal.classList.remove('visible');

    modal.classList.add('visible');
    loading.style.display = 'block';

    if (cyCallGraph) {
        cyCallGraph.destroy();
        cyCallGraph = null;
    }

    try {
        const response = await fetch(`${API_URL}/diagram/function/${functionId}/callgraph`);
        if (!response.ok) throw new Error('Ağ bağlantı hatası veya fonksiyon bulunamadı');
        const data = await response.json();

        // Check if cytoscape is already loaded, similar to loadDiagramData()
        if (typeof cytoscape === 'undefined') {
            await new Promise(resolve => {
                const interval = setInterval(() => {
                    if (typeof cytoscape !== 'undefined') {
                        clearInterval(interval);
                        resolve();
                    }
                }, 100);
            });
        }

        const container = document.getElementById('callGraphContainer');

        cyCallGraph = cytoscape({
            container: container,
            elements: [
                ...data.nodes.map(node => ({
                    data: {
                        id: node.id.toString(),
                        label: node.label,
                        title: node.title,
                        is_target: node.is_target_node,
                        is_external: !!node.is_external,
                        external_source: node.external_source || ''
                    },
                    classes: node.is_target_node
                        ? 'target-node'
                        : (node.is_external ? 'external-node' : 'dependent-node')
                })),
                ...data.edges.map(edge => ({
                    data: {
                        source: edge.from.toString(),
                        target: edge.to.toString(),
                        call_type: edge.call_type || ''
                    },
                    classes: edge.call_type === 'external_call' ? 'external-edge' : ''
                }))
            ],
            style: [
                {
                    selector: 'node',
                    style: {
                        'content': 'data(label)',
                        'text-valign': 'center',
                        'text-halign': 'center',
                        'color': '#fff',
                        'padding': '10px',
                        'font-size': '12px',
                        'width': '140px',
                        'height': '60px',
                        'text-wrap': 'wrap',
                        'text-max-width': '130px',
                        'border-width': '2px',
                        'border-color': '#2c3e50'
                    }
                },
                {
                    selector: 'node.target-node',
                    style: {
                        'background-color': '#f39c12',
                        'border-width': '4px',
                        'border-color': '#d35400'
                    }
                },
                {
                    selector: 'node.dependent-node',
                    style: {
                        'background-color': '#3498db'
                    }
                },
                {
                    selector: 'node.external-node',
                    style: {
                        'background-color': '#8e44ad',
                        'border-style': 'dashed',
                        'border-color': '#6c3483'
                    }
                },
                {
                    selector: 'edge',
                    style: {
                        'line-color': '#95a5a6',
                        'target-arrow-color': '#95a5a6',
                        'target-arrow-shape': 'triangle',
                        'curve-style': 'bezier',
                        'width': 2,
                        'arrow-scale': 1.2
                    }
                },
                {
                    selector: 'edge.external-edge',
                    style: {
                        'line-color': '#8e44ad',
                        'target-arrow-color': '#8e44ad',
                        'line-style': 'dashed'
                    }
                }
            ],
            layout: {
                name: 'cose',
                directed: true,
                padding: 50,
                componentSpacing: 100,
                nodeRepulsion: function (node) { return 2000000; }, // Massive repulsion to prevent overlaps
                nodeOverlap: 50, // Extra padding around nodes
                idealEdgeLength: function (edge) { return 150; }, // Longer edges
                edgeElasticity: function (edge) { return 100; },
                nestingFactor: 5,
                gravity: 80, // Lower gravity so they can spread out
                numIter: 2500, // More iterations for the engine to settle
                initialTemp: 200,
                coolingFactor: 0.95,
                minTemp: 1.0,
                animate: true
            }
        });

        // Event handler for clicking a node in the call graph opens its details
        cyCallGraph.on('tap', 'node', function (evt) {
            const node = evt.target;
            closeCallGraphModal();
            showFunctionDetails(node.data('id'));
        });

    } catch (err) {
        console.error('Call Graph yükleme hatası:', err);
        showError('Hata', 'Call Graph yüklenirken bir sorun oluştu: ' + err.message);
        closeCallGraphModal();
    } finally {
        loading.style.display = 'none';
        if (cyCallGraph) {
            setTimeout(() => cyCallGraph.fit(), 300);
        }
    }
}

function closeCallGraphModal() {
    const modal = document.getElementById('callGraphModal');
    if (modal) {
        modal.classList.remove('visible');
    }
    if (cyCallGraph) {
        cyCallGraph.destroy();
        cyCallGraph = null;
    }
}

function resetCallGraphZoom() {
    if (cyCallGraph) {
        cyCallGraph.fit();
        cyCallGraph.center();
    }
}

function toggleCallGraphFullscreen() {
    const modalContent = document.querySelector('#callGraphModal .modal-content');
    const graphContainer = document.getElementById('callGraphContainer');

    if (!document.fullscreenElement) {
        modalContent.requestFullscreen().catch(err => {
            console.error(`Tam ekran hatası: ${err.message}`);
        });
        graphContainer.style.height = 'calc(100vh - 100px)';
    } else {
        document.exitFullscreen();
        graphContainer.style.height = 'auto';
    }

    setTimeout(() => {
        if (cyCallGraph) cyCallGraph.resize().fit();
    }, 200);
}

// ============================================
// SECTION: Export / Import
// ============================================

async function exportProjectWeb(projectId) {
    try {
        showMessage('Dışa Aktarılıyor', '📤 Proje dışa aktarılıyor, lütfen bekleyin...', 'info');

        const response = await fetch(`${API_URL}/projects/${projectId}/export`, {
            method: 'POST'
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Dışa aktarma başarısız');
        }

        // Get filename from Content-Disposition header
        const filename = response.headers
            .get('Content-Disposition')
            .split('filename=')[1]
            .split(';')[0]
            .replace(/"/g, '') || 'project.aikodanaliz';

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);

        showSuccess('Başarılı', `📤 Proje dışa aktarıldı: ${filename}`);
    } catch (error) {
        showError('Dışa Aktarma Hatası', error.message);
    }
}

async function importProject(event) {
    const file = event.target.files[0];
    if (!file) return;

    try {
        showMessage('İçe Aktarılıyor', '📥 Proje içe aktarılıyor, lütfen bekleyin...', 'info');

        const formData = new FormData();
        formData.append('file', file);

        const response = await fetch(`${API_URL}/projects/import`, {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'İçe aktarma başarısız');
        }

        const result = await response.json();
        showSuccess('Başarılı', `📥 Proje başarıyla içe aktarıldı: ${result.project.name}`);

        // Clear file input
        event.target.value = '';

        // Reload projects
        loadProjects();
    } catch (error) {
        showError('İçe Aktarma Hatası', error.message);
        // Clear file input
        event.target.value = '';
    }
}
