// ============================================
// GELIS42: Organizasyon / Ekip / Davet arayüzü
// ============================================

let orgCache = [];
let teamCache = [];

function _esc(s) {
    return String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

async function loadOrgContext() {
    try {
        const resp = await fetch(`${API_URL}/orgs`);
        if (!resp.ok) return;
        orgCache = await resp.json();
        if (!Array.isArray(orgCache)) orgCache = [];

        const orgInfo = document.getElementById('orgInfo');
        const selector = document.getElementById('orgSelector');
        const activeOrgId = (currentUser && currentUser.active_org_id) || (currentUser && currentUser.org_id);
        const active = orgCache.find(o => o.id === activeOrgId) || orgCache[0];

        if (orgInfo) {
            orgInfo.textContent = active ? `🏢 ${active.name}` : '';
        }

        if (selector) {
            if (currentUser && currentUser.is_superadmin && orgCache.length > 1) {
                selector.style.display = 'inline-block';
                selector.innerHTML = orgCache.map(o =>
                    `<option value="${o.id}" ${active && o.id === active.id ? 'selected' : ''}>${_esc(o.name)}</option>`
                ).join('');
            } else {
                selector.style.display = 'none';
            }
        }
    } catch (e) {
        console.warn('loadOrgContext:', e);
    }
}

async function switchOrg(orgId) {
    try {
        const resp = await fetch(`${API_URL}/orgs/${orgId}/select`, { method: 'POST' });
        if (!resp.ok) {
            const d = await resp.json().catch(() => ({}));
            showError('Hata', d.error || 'Organizasyon değiştirilemedi');
            return;
        }
        if (currentUser) currentUser.active_org_id = Number(orgId);
        localStorage.setItem('currentUser', JSON.stringify(currentUser));
        await loadOrgContext();
        await loadProjects();
        showSuccess('Başarılı', 'Aktif organizasyon değiştirildi');
    } catch (e) {
        showError('Hata', String(e));
    }
}

// ---------------- Teams panel ----------------
function showTeamsPanel() {
    showSection('teamsPanel');
    loadTeams();
}

async function loadTeams() {
    const container = document.getElementById('teamsList');
    if (!container) return;
    try {
        const resp = await fetch(`${API_URL}/teams`);
        const teams = await resp.json();
        if (!resp.ok) throw new Error(teams.error || `HTTP ${resp.status}`);
        teamCache = Array.isArray(teams) ? teams : [];
        renderTeams(teamCache);
        populateTeamSelects();
    } catch (e) {
        container.innerHTML = `<p style="color:#c0392b;">Ekipler yüklenemedi: ${_esc(e.message || e)}</p>`;
    }
}

function renderTeams(teams) {
    const container = document.getElementById('teamsList');
    if (!container) return;
    if (!teams.length) {
        container.innerHTML = '<p style="color:#999;">Henüz ekip yok.</p>';
        return;
    }
    container.innerHTML = teams.map(t => `
        <div class="team-card" style="border:1px solid #e0e0e0; border-radius:8px; padding:14px; margin-bottom:10px; background:#fff;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div>
                    <h4 style="margin:0;">👥 ${_esc(t.name)}</h4>
                    <p style="margin:4px 0; color:#666; font-size:0.9rem;">${_esc(t.description || 'Açıklama yok')}</p>
                </div>
                <div>
                    <button class="btn btn-secondary btn-sm" onclick="viewTeamMembers(${t.id})">Üyeler</button>
                </div>
            </div>
            <div id="teamMembers-${t.id}" style="margin-top:10px;"></div>
        </div>
    `).join('');
}

async function viewTeamMembers(teamId) {
    const box = document.getElementById(`teamMembers-${teamId}`);
    if (!box) return;
    if (box.dataset.loaded === '1') { box.innerHTML = ''; box.dataset.loaded = '0'; return; }
    try {
        const resp = await fetch(`${API_URL}/teams/${teamId}/members`);
        const members = await resp.json();
        if (!resp.ok) throw new Error(members.error || `HTTP ${resp.status}`);
        box.dataset.loaded = '1';
        if (!members.length) {
            box.innerHTML = '<p style="color:#999; font-size:0.9rem;">Üye yok.</p>';
            return;
        }
        box.innerHTML = '<table style="width:100%; font-size:0.9rem; border-collapse:collapse;">' +
            members.map(m => `
                <tr style="border-bottom:1px solid #eee;">
                    <td style="padding:6px;">${_esc(m.username)}</td>
                    <td style="padding:6px;">${_esc(m.full_name || '-')}</td>
                    <td style="padding:6px;">${_esc(m.team_role)}</td>
                    <td style="padding:6px; text-align:right;">
                        <button class="btn btn-sm" style="background:#e74c3c; padding:3px 8px;"
                            onclick="removeTeamMember(${teamId}, ${m.user_id})">Çıkar</button>
                    </td>
                </tr>`).join('') + '</table>';
    } catch (e) {
        box.innerHTML = `<p style="color:#c0392b;">${_esc(e.message || e)}</p>`;
    }
}

async function removeTeamMember(teamId, userId) {
    if (!confirm('Üye ekipten çıkarılsın mı?')) return;
    try {
        const resp = await fetch(`${API_URL}/teams/${teamId}/members/${userId}`, { method: 'DELETE' });
        if (!resp.ok) {
            const d = await resp.json().catch(() => ({}));
            throw new Error(d.error || `HTTP ${resp.status}`);
        }
        const box = document.getElementById(`teamMembers-${teamId}`);
        if (box) box.dataset.loaded = '0';
        viewTeamMembers(teamId);
    } catch (e) {
        showError('Hata', String(e.message || e));
    }
}

function showCreateTeamForm() {
    document.getElementById('createTeamModal').classList.add('visible');
}
function hideCreateTeamForm() {
    document.getElementById('createTeamModal').classList.remove('visible');
    const n = document.getElementById('newTeamName'); if (n) n.value = '';
    const d = document.getElementById('newTeamDesc'); if (d) d.value = '';
}

async function createTeam() {
    const name = document.getElementById('newTeamName').value.trim();
    const description = document.getElementById('newTeamDesc').value.trim();
    if (!name) { showError('Hata', 'Ekip adı zorunlu'); return; }
    try {
        const resp = await fetch(`${API_URL}/teams`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, description })
        });
        const d = await resp.json();
        if (!resp.ok) throw new Error(d.error || `HTTP ${resp.status}`);
        hideCreateTeamForm();
        showSuccess('Başarılı', 'Ekip oluşturuldu');
        loadTeams();
        if (document.getElementById('adminTeamsList')) loadAdminTeams();
    } catch (e) {
        showError('Hata', String(e.message || e));
    }
}

// ---------------- Invitations ----------------
function populateTeamSelects() {
    const opts = '<option value="">Ekip yok</option>' +
        teamCache.map(t => `<option value="${t.id}">${_esc(t.name)}</option>`).join('');
    const inv = document.getElementById('inviteTeam');
    if (inv) inv.innerHTML = opts;
    const proj = document.getElementById('teamSelectForProject');
    if (proj) {
        const cur = proj.value;
        proj.innerHTML = '<option value="">Ekip atanmamış</option>' +
            teamCache.map(t => `<option value="${t.id}">${_esc(t.name)}</option>`).join('');
        proj.value = cur;
    }
}

async function showInviteModal() {
    if (!teamCache.length) { try { await loadTeams(); } catch (e) {} }
    populateTeamSelects();
    const r = document.getElementById('inviteResult'); if (r) r.innerHTML = '';
    document.getElementById('inviteModal').classList.add('visible');
}
function hideInviteModal() {
    document.getElementById('inviteModal').classList.remove('visible');
}

async function sendInvitation() {
    const username = document.getElementById('inviteUsername').value.trim();
    const email = document.getElementById('inviteEmail').value.trim();
    const role = document.getElementById('inviteRole').value;
    const team_id = document.getElementById('inviteTeam').value || null;
    const result = document.getElementById('inviteResult');
    if (!username && !email) {
        result.innerHTML = '<span style="color:#c0392b;">Kullanıcı adı veya e-posta gerekli</span>';
        return;
    }
    try {
        const resp = await fetch(`${API_URL}/invitations`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: username || null, email: email || null, role, team_id })
        });
        const d = await resp.json();
        if (!resp.ok) throw new Error(d.error || `HTTP ${resp.status}`);
        let html = '<span style="color:#27ae60;">Davet oluşturuldu.</span>';
        if (d.mattermost_sent) {
            html += '<br>Mattermost ile gönderildi.';
        } else if (d.invite_link) {
            html += `<br>Mattermost: ${_esc(d.mattermost_detail || 'gönderilemedi')}<br>
                     Link: <a href="${_esc(d.invite_link)}" target="_blank">${_esc(d.invite_link)}</a>`;
        }
        result.innerHTML = html;
        if (document.getElementById('adminInvitationsList')) loadAdminInvitations();
    } catch (e) {
        result.innerHTML = `<span style="color:#c0392b;">${_esc(e.message || e)}</span>`;
    }
}

// ---------------- Admin: Organizations ----------------
async function loadAdminOrgs() {
    const container = document.getElementById('adminOrgsList');
    if (!container) return;
    try {
        const resp = await fetch(`${API_URL}/orgs`);
        const orgs = await resp.json();
        if (!resp.ok) throw new Error(orgs.error || `HTTP ${resp.status}`);
        if (!orgs.length) { container.innerHTML = '<p style="color:#999;">Organizasyon yok.</p>'; return; }
        container.innerHTML = '<table style="width:100%; border-collapse:collapse;">' +
            '<tr style="background:#f5f5f5;"><th style="padding:8px;text-align:left;">Ad</th>' +
            '<th style="padding:8px;text-align:left;">Slug</th><th style="padding:8px;text-align:left;">Durum</th></tr>' +
            orgs.map(o => `<tr style="border-bottom:1px solid #eee;">
                <td style="padding:8px;">${_esc(o.name)}</td>
                <td style="padding:8px;">${_esc(o.slug)}</td>
                <td style="padding:8px;">${o.is_active ? '✅ Aktif' : '❌ Pasif'}</td>
            </tr>`).join('') + '</table>';
    } catch (e) {
        container.innerHTML = `<p style="color:#c0392b;">${_esc(e.message || e)}</p>`;
    }
}

function showCreateOrgForm() { document.getElementById('createOrgModal').classList.add('visible'); }
function hideCreateOrgForm() {
    document.getElementById('createOrgModal').classList.remove('visible');
    const n = document.getElementById('newOrgName'); if (n) n.value = '';
    const s = document.getElementById('newOrgSlug'); if (s) s.value = '';
}

async function createOrg() {
    const name = document.getElementById('newOrgName').value.trim();
    const slug = document.getElementById('newOrgSlug').value.trim().toLowerCase();
    if (!name || !slug) { showError('Hata', 'Ad ve slug zorunlu'); return; }
    try {
        const resp = await fetch(`${API_URL}/orgs`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, slug })
        });
        const d = await resp.json();
        if (!resp.ok) throw new Error(d.error || `HTTP ${resp.status}`);
        hideCreateOrgForm();
        showSuccess('Başarılı', 'Organizasyon oluşturuldu');
        loadAdminOrgs();
        loadOrgContext();
    } catch (e) {
        showError('Hata', String(e.message || e));
    }
}

// ---------------- Admin: Teams ----------------
async function loadAdminTeams() {
    const container = document.getElementById('adminTeamsList');
    if (!container) return;
    try {
        const resp = await fetch(`${API_URL}/teams`);
        const teams = await resp.json();
        if (!resp.ok) throw new Error(teams.error || `HTTP ${resp.status}`);
        teamCache = Array.isArray(teams) ? teams : [];
        if (!teams.length) { container.innerHTML = '<p style="color:#999;">Ekip yok.</p>'; return; }
        container.innerHTML = '<table style="width:100%; border-collapse:collapse;">' +
            '<tr style="background:#f5f5f5;"><th style="padding:8px;text-align:left;">Ad</th>' +
            '<th style="padding:8px;text-align:left;">Açıklama</th><th style="padding:8px;text-align:center;">İşlem</th></tr>' +
            teams.map(t => `<tr style="border-bottom:1px solid #eee;">
                <td style="padding:8px;">${_esc(t.name)}</td>
                <td style="padding:8px;">${_esc(t.description || '-')}</td>
                <td style="padding:8px;text-align:center;">
                    <button class="btn btn-sm" style="background:#e74c3c;padding:3px 8px;"
                        onclick="deleteTeam(${t.id})">Sil</button>
                </td>
            </tr>`).join('') + '</table>';
    } catch (e) {
        container.innerHTML = `<p style="color:#c0392b;">${_esc(e.message || e)}</p>`;
    }
}

async function deleteTeam(teamId) {
    if (!confirm('Ekip silinsin mi?')) return;
    try {
        const resp = await fetch(`${API_URL}/teams/${teamId}`, { method: 'DELETE' });
        if (!resp.ok) {
            const d = await resp.json().catch(() => ({}));
            throw new Error(d.error || `HTTP ${resp.status}`);
        }
        loadAdminTeams();
        loadTeams();
    } catch (e) {
        showError('Hata', String(e.message || e));
    }
}

// ---------------- Admin: Invitations ----------------
async function loadAdminInvitations() {
    const container = document.getElementById('adminInvitationsList');
    if (!container) return;
    try {
        const resp = await fetch(`${API_URL}/invitations`);
        const invs = await resp.json();
        if (!resp.ok) throw new Error(invs.error || `HTTP ${resp.status}`);
        if (!invs.length) { container.innerHTML = '<p style="color:#999;">Davet yok.</p>'; return; }
        container.innerHTML = '<table style="width:100%; border-collapse:collapse;">' +
            '<tr style="background:#f5f5f5;"><th style="padding:8px;text-align:left;">Kullanıcı/E-posta</th>' +
            '<th style="padding:8px;text-align:left;">Rol</th><th style="padding:8px;text-align:left;">Durum</th>' +
            '<th style="padding:8px;text-align:left;">Bitiş</th><th style="padding:8px;text-align:center;">İşlem</th></tr>' +
            invs.map(i => {
                const who = i.username || i.email || '-';
                const status = i.accepted_at ? '✅ Kabul edildi' : '⏳ Bekliyor';
                return `<tr style="border-bottom:1px solid #eee;">
                    <td style="padding:8px;">${_esc(who)}</td>
                    <td style="padding:8px;">${_esc(i.role)}</td>
                    <td style="padding:8px;">${status}</td>
                    <td style="padding:8px;">${_esc(i.expires_at || '-')}</td>
                    <td style="padding:8px;text-align:center;">
                        <button class="btn btn-sm" style="background:#e74c3c;padding:3px 8px;"
                            onclick="revokeInvitation(${i.id})">İptal</button>
                    </td>
                </tr>`;
            }).join('') + '</table>';
    } catch (e) {
        container.innerHTML = `<p style="color:#c0392b;">${_esc(e.message || e)}</p>`;
    }
}

async function revokeInvitation(id) {
    if (!confirm('Davet iptal edilsin mi?')) return;
    try {
        const resp = await fetch(`${API_URL}/invitations/${id}`, { method: 'DELETE' });
        if (!resp.ok) {
            const d = await resp.json().catch(() => ({}));
            throw new Error(d.error || `HTTP ${resp.status}`);
        }
        loadAdminInvitations();
    } catch (e) {
        showError('Hata', String(e.message || e));
    }
}

// ---------------- Project team assignment ----------------
async function assignProjectTeam() {
    if (!currentProjectId) { showError('Hata', 'Önce bir proje seçin'); return; }
    const sel = document.getElementById('teamSelectForProject');
    const teamId = sel && sel.value ? Number(sel.value) : null;
    try {
        const resp = await fetch(`${API_URL}/projects/${currentProjectId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ team_id: teamId })
        });
        const d = await resp.json();
        if (!resp.ok) throw new Error(d.error || `HTTP ${resp.status}`);
        showSuccess('Başarılı', 'Proje ekibi güncellendi');
        loadProjectTeamMembers(currentProjectId, teamId);
        loadProjects();
    } catch (e) {
        showError('Hata', String(e.message || e));
    }
}

async function loadProjectTeamMembers(projectId, teamId) {
    const box = document.getElementById('projectTeamMembers');
    if (!box) return;
    if (!teamId) { box.innerHTML = ''; return; }
    try {
        const resp = await fetch(`${API_URL}/teams/${teamId}/members`);
        const members = await resp.json();
        if (!resp.ok) throw new Error(members.error || `HTTP ${resp.status}`);
        box.innerHTML = members.length
            ? 'Üyeler: ' + members.map(m => `${_esc(m.username)} (${_esc(m.team_role)})`).join(', ')
            : 'Bu ekipte üye yok.';
    } catch (e) {
        box.innerHTML = '';
    }
}

// ---------------- Invite acceptance (public) ----------------
function _inviteToken() {
    const params = new URLSearchParams(window.location.search);
    return params.get('token');
}

function showInviteSection(token) {
    const loginSection = document.getElementById('loginSection');
    const navbar = document.getElementById('navbar');
    const mainContent = document.getElementById('mainContent');
    const inviteSection = document.getElementById('inviteSection');
    if (loginSection) loginSection.style.display = 'none';
    if (navbar) navbar.style.display = 'none';
    if (mainContent) mainContent.style.display = 'none';
    if (inviteSection) inviteSection.classList.add('visible');

    const info = document.getElementById('inviteInfo');
    if (info) info.textContent = 'Davet bağlantınız doğrulandı. Hesabınız yoksa kullanıcı adı ve parola belirleyerek katılabilirsiniz.';

    const form = document.getElementById('inviteAcceptForm');
    if (form) {
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('inviteAcceptUsername').value.trim();
            const password = document.getElementById('inviteAcceptPassword').value;
            const errBox = document.getElementById('inviteAcceptError');
            const okBox = document.getElementById('inviteAcceptSuccess');
            errBox.style.display = 'none';
            okBox.style.display = 'none';
            try {
                const resp = await fetch(`${API_URL}/invitations/accept`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ token, username, password })
                });
                const d = await resp.json();
                if (!resp.ok) throw new Error(d.error || `HTTP ${resp.status}`);
                okBox.textContent = 'Davet kabul edildi. Giriş sayfasına yönlendiriliyorsunuz...';
                okBox.style.display = 'block';
                setTimeout(() => { window.location.href = '/'; }, 1500);
            } catch (err) {
                errBox.textContent = err.message || String(err);
                errBox.style.display = 'block';
            }
        });
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const token = _inviteToken();
    if (token && window.location.pathname === '/invite') {
        showInviteSection(token);
    }
});

