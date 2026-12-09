// GELIS43: Proje duzenleme kilidi, presence ve cakisma yonetimi.
// main.js'teki API_URL ve showError/showSuccess kullanilir.

let currentProjectVersion = null;
let _lockProjectId = null;
let _lockHeartbeatTimer = null;
let _lockPresenceSource = null;
let _lockOwned = false;

function _lockBanner() {
    return document.getElementById('projectLockBanner');
}

function showProjectLockBanner(text, type) {
    const el = _lockBanner();
    if (!el) return;
    if (!text) {
        el.style.display = 'none';
        el.textContent = '';
        return;
    }
    el.style.display = 'block';
    el.textContent = text;
    el.style.background = type === 'danger' ? '#fdecea' : (type === 'success' ? '#eafaf1' : '#fff8e1');
    el.style.color = type === 'danger' ? '#b03a2e' : (type === 'success' ? '#1e8449' : '#8a6d3b');
    el.style.border = '1px solid ' + (type === 'danger' ? '#f5b7b1' : (type === 'success' ? '#abebc6' : '#f9e79f'));
}

function _setSaveEnabled(enabled) {
    const btn = document.querySelector('#overviewTab .btn-primary');
    const input = document.getElementById('projectDescriptionInput');
    if (btn) btn.disabled = !enabled;
    if (input) input.readOnly = !enabled;
}

function _stopLockTimers() {
    if (_lockHeartbeatTimer) {
        clearInterval(_lockHeartbeatTimer);
        _lockHeartbeatTimer = null;
    }
    if (_lockPresenceSource) {
        try { _lockPresenceSource.close(); } catch (e) { /* ignore */ }
        _lockPresenceSource = null;
    }
}

async function releaseProjectLock() {
    const projectId = _lockProjectId;
    _stopLockTimers();
    _lockProjectId = null;
    _lockOwned = false;
    showProjectLockBanner('', null);
    if (!projectId) return;
    try {
        await fetch(`${API_URL}/projects/${projectId}/lock`, { method: 'DELETE' });
    } catch (e) {
        // Kilit TTL ile kendiliginden duser.
    }
}

function _startLockHeartbeat(projectId) {
    if (_lockHeartbeatTimer) clearInterval(_lockHeartbeatTimer);
    _lockHeartbeatTimer = setInterval(async () => {
        try {
            const resp = await fetch(`${API_URL}/projects/${projectId}/lock/heartbeat`, { method: 'POST' });
            if (resp.status === 409 || resp.status === 404) {
                _lockOwned = false;
                _setSaveEnabled(false);
                showProjectLockBanner('Kilit artık size ait değil. Sayfayı yenileyin.', 'danger');
                _stopLockTimers();
            }
        } catch (e) {
            // Gecici ag hatasi; sonraki denemede duzelir.
        }
    }, 45000);
}

function _startPresence(projectId) {
    if (_lockPresenceSource) {
        try { _lockPresenceSource.close(); } catch (e) { /* ignore */ }
    }
    if (typeof EventSource === 'undefined') return;
    _lockPresenceSource = new EventSource(`${API_URL}/projects/${projectId}/presence`);
    _lockPresenceSource.onmessage = (ev) => {
        let data;
        try { data = JSON.parse(ev.data); } catch (e) { return; }
        const lock = data.lock;
        if (!lock) {
            if (_lockOwned) showProjectLockBanner('🔓 Bu projeyi siz düzenliyorsunuz.', 'success');
            else showProjectLockBanner('', null);
            return;
        }
        const me = _currentUserId();
        if (me && Number(lock.user_id) === Number(me)) {
            _lockOwned = true;
            _setSaveEnabled(true);
            showProjectLockBanner('🔓 Bu projeyi siz düzenliyorsunuz.', 'success');
        } else {
            _lockOwned = false;
            _setSaveEnabled(false);
            showProjectLockBanner(`🔒 ${lock.username || 'Başka bir kullanıcı'} bu projeyi düzenliyor.`, 'danger');
        }
    };
    _lockPresenceSource.onerror = () => {
        // Tarayici otomatik yeniden baglanir.
    };
}

function _currentUserId() {
    try {
        const raw = localStorage.getItem('currentUser');
        if (!raw) return null;
        return JSON.parse(raw).id;
    } catch (e) {
        return null;
    }
}

async function initProjectLock(projectId, version) {
    await releaseProjectLock();
    _lockProjectId = projectId;
    currentProjectVersion = version == null ? 1 : Number(version);
    _setSaveEnabled(true);
    showProjectLockBanner('Kilit alınıyor...', 'info');
    try {
        const resp = await fetch(`${API_URL}/projects/${projectId}/lock`, { method: 'POST' });
        const data = await resp.json().catch(() => ({}));
        if (resp.status === 409) {
            _lockOwned = false;
            _setSaveEnabled(false);
            const who = data.lock && data.lock.username ? data.lock.username : 'Başka bir kullanıcı';
            showProjectLockBanner(`🔒 ${who} bu projeyi düzenliyor. Şu an salt okunur.`, 'danger');
        } else if (!resp.ok) {
            showProjectLockBanner('Kilit alınamadı; yine de görüntüleyebilirsiniz.', 'info');
        } else {
            _lockOwned = true;
            showProjectLockBanner('🔓 Bu projeyi siz düzenliyorsunuz.', 'success');
            _startLockHeartbeat(projectId);
        }
    } catch (e) {
        showProjectLockBanner('Kilit servisine ulaşılamadı.', 'info');
    }
    _startPresence(projectId);
}

function showProjectConflict(payload) {
    const modal = document.getElementById('projectConflictModal');
    const msg = document.getElementById('projectConflictMessage');
    if (msg) {
        msg.textContent = 'Bu proje siz düzenlerken başka bir kullanıcı tarafından güncellendi. ' +
            'En son sürümü yükleyip değişikliklerinizi tekrar uygulayın.';
    }
    if (modal) modal.classList.add('visible');
    if (payload && payload.current_version != null) {
        currentProjectVersion = Number(payload.current_version);
    }
}

function closeProjectConflict() {
    const modal = document.getElementById('projectConflictModal');
    if (modal) modal.classList.remove('visible');
}

async function reloadProjectAfterConflict() {
    closeProjectConflict();
    if (currentProjectId) {
        await viewProject(currentProjectId);
    }
}

window.addEventListener('beforeunload', () => {
    if (_lockProjectId) {
        // best effort: keepalive DELETE ile kilidi birak.
        try {
            fetch(`${API_URL}/projects/${_lockProjectId}/lock`, {
                method: 'DELETE',
                keepalive: true,
            });
        } catch (e) { /* ignore */ }
    }
});
