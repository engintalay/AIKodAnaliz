// ============================================
// SECTION: Report Functions
// ============================================

const analysisJobs = new Map();
let latestReportData = null;
const globalAiQueue = {
    active: 0,
    maxConcurrent: 2,
    pending: [],
    succeeded: 0,
    failed: 0,
};

function setGlobalAiQueueLimit(limit) {
    const parsed = Math.max(1, Math.min(8, parseInt(limit, 10) || 2));
    globalAiQueue.maxConcurrent = parsed;
    renderAnalysisMonitor();
    processGlobalAiQueue();
    return parsed;
}

function cancelQueuedAiJobs() {
    const queuedJobs = Array.from(analysisJobs.values()).filter(job => job.status === 'queued');
    if (queuedJobs.length === 0) {
        showInfo('Bilgi', 'İptal edilecek bekleyen AI işi yok.');
        return;
    }

    globalAiQueue.pending = [];
    queuedJobs.forEach(job => {
        job.status = 'failed';
        job.current_step = 'Kullanıcı tarafından kuyruktan çıkarıldı.';
        if (typeof job.resolveStarted === 'function') {
            job.resolveStarted(Promise.resolve(new Response(JSON.stringify({ error: 'Kuyruktan iptal edildi' }), { status: 499, headers: { 'Content-Type': 'application/json' } })));
            job.resolveStarted = null;
        }
        setTimeout(() => removeAnalysisJob(job.taskId), job.retentionMs || 10000);
    });
    renderAnalysisMonitor();
    showWarning('Kuyruk Temizlendi', `${queuedJobs.length} bekleyen AI işi iptal edildi.`);
}

function renderAnalysisMonitorTarget(monitorId, statsId, listId, emptyId) {
    const monitor = document.getElementById(monitorId);
    const list = document.getElementById(listId);
    const stats = document.getElementById(statsId);
    const empty = emptyId ? document.getElementById(emptyId) : null;
    
    console.log(`[DEBUG] renderAnalysisMonitorTarget: ${monitorId}`, { monitor: !!monitor, list: !!list, stats: !!stats, empty: !!empty });
    
    if (!monitor || !list || !stats) {
        console.log('[DEBUG] renderAnalysisMonitorTarget: Elements not found, returning');
        return;
    }

    const jobs = Array.from(analysisJobs.values());
    console.log(`[DEBUG] renderAnalysisMonitorTarget: ${monitorId}, jobs count =`, jobs.length);
    
    if (jobs.length === 0) {
        monitor.style.display = 'none';
        list.innerHTML = '';
        stats.textContent = '';
        if (empty) empty.style.display = 'block';
        return;
    }

    monitor.style.display = 'block';
    if (empty) empty.style.display = 'none';

    let totalFunctions = 0;
    let completedFunctions = 0;
    let remainingFunctions = 0;
    let etaTotal = 0;
    let etaCount = 0;
    let aiTotalTokens = 0;
    let aiTotalDuration = 0;
    let aiTotalCalls = 0;

    jobs.forEach(job => {
        const m = job.metrics || {};
        totalFunctions += m.total_functions || 0;
        completedFunctions += m.completed_functions || 0;
        remainingFunctions += m.remaining_functions || 0;
        aiTotalTokens += m.ai_total_tokens || 0;
        aiTotalDuration += m.ai_total_duration_seconds || 0;
        aiTotalCalls += m.ai_calls || 0;
        if (typeof m.estimated_remaining_seconds === 'number' && job.status === 'started') {
            etaTotal += m.estimated_remaining_seconds;
            etaCount += 1;
        }
    });

    const combinedEta = etaCount > 0 ? Math.round(etaTotal / etaCount) : null;
    stats.innerHTML = `
        <strong>Aktif İş:</strong> ${jobs.filter(j => j.status === 'started').length} |
        <strong>Kuyrukta:</strong> ${jobs.filter(j => j.status === 'queued').length} |
        <strong>Global Limit:</strong> ${globalAiQueue.maxConcurrent} |
        <strong>Toplam Fonksiyon:</strong> ${totalFunctions} |
        <strong>Biten:</strong> ${completedFunctions} |
        <strong>Kalan:</strong> ${remainingFunctions} |
        <strong>Tahmini Süre:</strong> ${formatEta(combinedEta)} |
        <strong>AI Cagri:</strong> ${aiTotalCalls} |
        <strong>Toplam Token:</strong> ${aiTotalTokens} |
        <strong>Toplam AI Suresi:</strong> ${formatDuration(aiTotalDuration)}
    `;

    list.innerHTML = jobs.map(job => {
        const m = job.metrics || {};
        const progress = job.progress || 0;
        const color = job.status === 'completed' ? '#27ae60' : job.status === 'failed' ? '#e74c3c' : job.status === 'queued' ? '#f39c12' : '#3498db';
        const threadName = m.active_thread || '-';
        return `
            <div style="background:white; border:1px solid #e4ecf5; border-left:4px solid ${color}; border-radius:4px; padding:8px; margin-bottom:8px;">
                <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                    <div><strong>${job.label}</strong> <span style="color:#7f8c8d; font-size:12px;">(${job.taskId})</span></div>
                    <div style="font-size:12px; color:${color}; font-weight:bold;">${job.status.toUpperCase()} - ${progress}%</div>
                </div>
                <div style="height:8px; background:#ecf0f1; border-radius:4px; overflow:hidden; margin:6px 0;">
                    <div style="width:${progress}%; height:100%; background:${color};"></div>
                </div>
                <div style="font-size:12px; color:#2c3e50;">
                    Thread: <strong>${threadName}</strong> |
                    Başlayan: <strong>${m.total_functions || 0}</strong> |
                    Biten: <strong>${m.completed_functions || 0}</strong> |
                    Kalan: <strong>${m.remaining_functions || 0}</strong> |
                    ETA: <strong>${formatEta(m.estimated_remaining_seconds)}</strong> |
                    Token: <strong>${m.ai_total_tokens || 0}</strong> |
                    AI Süre: <strong>${formatDuration(m.ai_total_duration_seconds || 0)}</strong>
                </div>
                <div style="font-size:12px; color:#2c3e50; margin-top:3px;">
                    Prompt: <strong>${m.ai_prompt_tokens || 0}</strong> |
                    Completion: <strong>${m.ai_completion_tokens || 0}</strong> |
                    Çağrı: <strong>${m.ai_calls || 0}</strong> |
                    Ort. Çağrı Süresi: <strong>${formatDuration(m.ai_avg_duration_seconds || 0)}</strong>
                </div>
                <div style="font-size:12px; color:#555; margin-top:4px;">${job.current_step || '-'}</div>
            </div>
        `;
    }).join('');
}

function formatEta(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '-';
    const s = Math.max(0, parseInt(seconds, 10));
    if (s < 60) return `${s} sn`;
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m} dk ${r} sn`;
}

function formatDuration(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '-';
    const value = Number(seconds);
    if (value < 60) return `${value.toFixed(1)} sn`;
    const minutes = Math.floor(value / 60);
    const remaining = Math.round(value % 60);
    return `${minutes} dk ${remaining} sn`;
}

function renderAnalysisMonitor() {
    console.log('[DEBUG] renderAnalysisMonitor called, analysisJobs size =', analysisJobs.size);
    renderAnalysisMonitorTarget('analysisMonitor', 'analysisGlobalStats', 'analysisTaskList');
    renderAnalysisMonitorTarget('globalAiJobsMonitor', 'globalAiJobsStats', 'globalAiJobsList', 'globalAiJobsEmpty');
    const queueLabel = document.getElementById('aiQueueLimitLabel');
    if (queueLabel) queueLabel.textContent = String(globalAiQueue.maxConcurrent);
}

function removeAnalysisJob(taskId) {
    console.log('[DEBUG] removeAnalysisJob called for', taskId);
    const job = analysisJobs.get(taskId);
    if (job && job.pollTimer) {
        clearInterval(job.pollTimer);
    }
    analysisJobs.delete(taskId);
    console.log('[DEBUG] removeAnalysisJob: analysisJobs size after delete =', analysisJobs.size);
    renderAnalysisMonitor();
    processGlobalAiQueue();
}

function pollAnalysisTask(taskId) {
    const job = analysisJobs.get(taskId);
    if (!job) {
        console.log('[DEBUG] pollAnalysisTask: job not found for', taskId);
        return;
    }
    console.log('[DEBUG] pollAnalysisTask: polling', taskId);

    const tick = async () => {
        try {
            const response = await fetch(`${API_URL}/projects/progress/${taskId}`);
            if (!response.ok) {
                if (response.status === 404) {
                    job.notFoundCount = (job.notFoundCount || 0) + 1;
                    const ageMs = Date.now() - (job.createdAt || Date.now());

                    // A short initial 404 window is tolerated while backend task is being created.
                    if (ageMs < 10000 && job.notFoundCount < 8) {
                        return;
                    }

                    job.status = 'failed';
                    job.current_step = 'İlerleme görevi bulunamadı (task timeout/yeniden başlatma).';
                    renderAnalysisMonitor();
                    clearInterval(job.pollTimer);
                    job.pollTimer = null;
                    setTimeout(() => removeAnalysisJob(taskId), job.retentionMs || 45000);
                    return;
                }
                throw new Error(`Progress endpoint error: ${response.status}`);
            }

            const progress = await response.json();

            if (progress && progress.task_exists === false) {
                job.notFoundCount = (job.notFoundCount || 0) + 1;
                const ageMs = Date.now() - (job.createdAt || Date.now());

                // The backend may not have created the tracker entry yet.
                if (ageMs < 10000 && job.notFoundCount < 8) {
                    job.current_step = 'Backend görevi hazırlanıyor...';
                    renderAnalysisMonitor();
                    return;
                }
            }

            job.notFoundCount = 0;
            job.progress = progress.progress || 0;
            job.status = progress.status || 'started';
            job.current_step = progress.current_step || '';
            job.metrics = progress.metrics || {};
            renderAnalysisMonitor();

            if (job.status === 'completed' || job.status === 'failed') {
                clearInterval(job.pollTimer);
                job.pollTimer = null;
                if (job.status === 'completed') {
                    setTimeout(() => loadReport(), 500);
                }
                setTimeout(() => removeAnalysisJob(taskId), job.retentionMs || 45000);
            }
        } catch (err) {
            job.errorCount = (job.errorCount || 0) + 1;
            job.current_step = `Polling hatası: ${err}`;

            if (job.errorCount >= 5) {
                job.status = 'failed';
                clearInterval(job.pollTimer);
                job.pollTimer = null;
                setTimeout(() => removeAnalysisJob(taskId), job.retentionMs || 45000);
            }

            renderAnalysisMonitor();
        }
    };

    tick();
    job.pollTimer = setInterval(tick, 1500);
}

function processGlobalAiQueue() {
    console.log('[DEBUG] processGlobalAiQueue: active =', globalAiQueue.active, 'pending =', globalAiQueue.pending.length, 'maxConcurrent =', globalAiQueue.maxConcurrent);
    // Self-heal: if there are queued jobs in the map but missing from pending queue,
    // enqueue them so previously stuck jobs can start.
    if (globalAiQueue.pending.length === 0) {
        const queuedJobs = Array.from(analysisJobs.values()).filter(job => job.status === 'queued');
        console.log('[DEBUG] processGlobalAiQueue: self-heal found', queuedJobs.length, 'queued jobs');
        if (queuedJobs.length > 0) {
            queuedJobs.forEach(job => {
                if (!globalAiQueue.pending.some(p => p.taskId === job.taskId)) {
                    globalAiQueue.pending.push(job);
                }
            });
        }
    }

    while (globalAiQueue.active < globalAiQueue.maxConcurrent && globalAiQueue.pending.length > 0) {
        const nextJob = globalAiQueue.pending.shift();
        console.log('[DEBUG] processGlobalAiQueue: starting job', nextJob.taskId);
        globalAiQueue.active += 1;
        nextJob.status = 'started';
        nextJob.current_step = 'İstek başlatıldı, backend görevi oluşturuluyor...';
        renderAnalysisMonitor();

        console.log('[DEBUG] processGlobalAiQueue: calling requestFactory for', nextJob.taskId);
        const requestPromise = nextJob.requestFactory();
        nextJob.requestPromise = requestPromise;
        nextJob.resolveStarted(requestPromise);
        pollAnalysisTask(nextJob.taskId);

        requestPromise
            .then(async (response) => {
                const data = await response.clone().json().catch(() => ({}));
                const job = analysisJobs.get(nextJob.taskId);
                if (!job) return response;

                if (!response.ok) {
                    globalAiQueue.failed += 1;
                    job.status = 'failed';
                    job.current_step = data.error || `Analiz başarısız (${response.status})`;
                    renderAnalysisMonitor();
                    return response;
                }

                globalAiQueue.succeeded += 1;
                if (data.error) {
                    job.status = 'failed';
                    job.current_step = data.error;
                    renderAnalysisMonitor();
                    return response;
                }

                if (job.status !== 'completed') {
                    job.current_step = data.message || 'Analiz tamamlandı';
                    renderAnalysisMonitor();
                }

                return response;
            })
            .catch((err) => {
                const job = analysisJobs.get(nextJob.taskId);
                if (!job) return;
                globalAiQueue.failed += 1;
                job.status = 'failed';
                job.current_step = `İstek hatası: ${err}`;
                renderAnalysisMonitor();
            })
            .finally(() => {
                globalAiQueue.active = Math.max(0, globalAiQueue.active - 1);
                processGlobalAiQueue();
            });
    }
}

function startTrackedAnalysis(taskId, label, requestFactory, options = {}) {
    console.log('[DEBUG] startTrackedAnalysis called:', taskId, label);
    let resolveStarted;
    const startedPromise = new Promise((resolve) => {
        resolveStarted = resolve;
    });
    const retentionMs = Math.max(5000, parseInt(options.retentionMs, 10) || 45000);

    const job = {
        taskId,
        label,
        status: 'queued',
        progress: 0,
        current_step: 'Analiz işi global kuyruğa alındı...',
        metrics: {
            total_functions: 0,
            completed_functions: 0,
            remaining_functions: 0,
            active_thread: null,
            estimated_remaining_seconds: null,
            ai_calls: 0,
            ai_prompt_tokens: 0,
            ai_completion_tokens: 0,
            ai_total_tokens: 0,
            ai_total_duration_seconds: 0,
            ai_avg_duration_seconds: 0,
        },
        createdAt: Date.now(),
        retentionMs,
        notFoundCount: 0,
        errorCount: 0,
        pollTimer: null,
        requestFactory,
        requestPromise: null,
        resolveStarted,
    };

    analysisJobs.set(taskId, job);
    globalAiQueue.pending.push(job);

    console.log('[DEBUG] startTrackedAnalysis: Added job', taskId, 'analysisJobs size =', analysisJobs.size);
    
    renderAnalysisMonitor();
    processGlobalAiQueue();
    return startedPromise;
}

// Export startTrackedAnalysis to window for use in main.js
window.startTrackedAnalysis = startTrackedAnalysis;
window.pollAnalysisTask = pollAnalysisTask;

function loadReport() {
    Promise.all([
        fetch(`${API_URL}/report`).then(r => r.json()),
        fetch(`${API_URL}/analysis/errors`).then(r => r.json())
    ])
        .then(([reportData, errorData]) => {
            latestReportData = reportData;
            renderReport(reportData, errorData);
        })
        .catch(err => showError('Hata', `Rapor yüklenirken hata: ${err}`));
}

function collectMissingFileTargets(reportData) {
    if (!reportData || !Array.isArray(reportData.projects)) {
        return [];
    }

    const targets = [];
    reportData.projects.forEach(project => {
        const files = project.files || {};
        Object.entries(files).forEach(([fileName, fileData]) => {
            const missingCount = Array.isArray(fileData.missing_functions)
                ? fileData.missing_functions.length
                : 0;

            if (missingCount > 0 && fileData.file_id) {
                targets.push({
                    projectId: project.id,
                    projectName: project.name,
                    fileId: fileData.file_id,
                    fileName,
                    missingCount,
                });
            }
        });
    });

    return targets;
}

function analyzeAllMissingFiles() {
    const reportData = latestReportData;

    if (!reportData) {
        showWarning('Rapor Gerekli', 'Lütfen önce raporu oluşturun.');
        return;
    }

    const targets = collectMissingFileTargets(reportData);
    if (targets.length === 0) {
        showInfo('Bilgi', 'Analiz bekleyen dosya bulunmuyor.');
        return;
    }

    const missingFunctionsTotal = targets.reduce((sum, t) => sum + t.missingCount, 0);
    const message = `${targets.length} dosyada toplam ${missingFunctionsTotal} eksik özet analiz edilecek. Devam edilsin mi?`;
    if (!confirm(message)) {
        return;
    }

    globalAiQueue.succeeded = 0;
    globalAiQueue.failed = 0;
    console.log('[DEBUG] analyzeAllMissingFiles: Starting loop for', targets.length, 'targets');
    targets.forEach((target) => {
        const taskId = `ai-file-${target.fileId}-${Date.now()}-${Math.floor(Math.random() * 1000)}`;
        console.log('[DEBUG] analyzeAllMissingFiles: Calling startTrackedAnalysis for', target.fileName);
        startTrackedAnalysis(
            taskId,
            `Toplu Dosya Analizi: ${target.projectName} / ${target.fileName}`,
            () => fetch(
                `${API_URL}/analysis/file/${target.fileId}?missing_only=true&task_id=${encodeURIComponent(taskId)}`,
                { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ force: true }) }
            )
        );
    });
    console.log('[DEBUG] analyzeAllMissingFiles: After loop, analysisJobs size =', analysisJobs.size);

    showSuccess(
        'Toplu Analiz Başlatıldı',
        `${targets.length} dosya global kuyruğa alındı. Aynı anda en fazla ${globalAiQueue.maxConcurrent} AI işi başlatılacak.`
    );

    // Debug: Log job count
    console.log('[DEBUG] analyzeAllMissingFiles: analysisJobs size =', analysisJobs.size);
    console.log('[DEBUG] analyzeAllMissingFiles: globalAiQueue.pending size =', globalAiQueue.pending.length);

    // Switch to AI Jobs section to show the running jobs
    if (typeof showAiJobs === 'function') {
        console.log('[DEBUG] Calling showAiJobs()');
        showAiJobs();
    } else {
        console.log('[DEBUG] showAiJobs not found!');
    }
}

function clearErrorSummary(functionId) {
    fetch(`${API_URL}/analysis/errors/clear`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ function_ids: [functionId] })
    })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                showSuccess('Başarılı', 'Error özeti temizlendi');
                loadReport();
            } else {
                showError('Hata', data.error || 'Temizleme başarısız');
            }
        })
        .catch(err => showError('Hata', `Temizleme sırasında hata: ${err}`));
}

function clearAllErrorSummaries() {
    if (!confirm('Tüm Error: özetleri temizlemek istiyor musunuz?')) return;

    fetch(`${API_URL}/analysis/errors/clear`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({})
    })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                showSuccess('Başarılı', `${data.cleared} adet Error özeti temizlendi`);
                loadReport();
            } else {
                showError('Hata', data.error || 'Toplu temizleme başarısız');
            }
        })
        .catch(err => showError('Hata', `Toplu temizleme sırasında hata: ${err}`));
}

function reanalyzeErrorSummary(functionId) {
    const taskId = `ai-error-func-${functionId}-${Date.now()}`;
    startTrackedAnalysis(
        taskId,
        `Error Re-Analyze: #${functionId}`,
        () => fetch(`${API_URL}/analysis/errors/reanalyze?task_id=${encodeURIComponent(taskId)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ function_ids: [functionId], force: true })
        })
    );
}

function reanalyzeAllErrorSummaries() {
    if (!confirm('Tüm Error: özetler tekrar AI analizine sokulacak. Devam edilsin mi?')) return;
    const taskId = `ai-error-all-${Date.now()}`;
    startTrackedAnalysis(
        taskId,
        'Error Re-Analyze: Tümü',
        () => fetch(`${API_URL}/analysis/errors/reanalyze?task_id=${encodeURIComponent(taskId)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force: true })
        })
    );
}

function toggleFileDetails(button, fileId) {
    const detailsDiv = document.querySelector(`[data-file-id="${fileId}"]`);
    if (detailsDiv) {
        const isHidden = detailsDiv.style.display === 'none';
        detailsDiv.style.display = isHidden ? 'block' : 'none';
        button.textContent = isHidden ? '📋 Gizle' : '📋 Detaylar';
    } else {
        console.error(`Detaylar div bulunamadı. File ID: ${fileId}`);
    }
}

function analyzeMissingFunctions(projectId, fileName, fileId) {
    if (confirm(`"${fileName}" dosyasındaki tüm eksik özetler oluşturulacak. Devam etmek istiyor musunuz?`)) {
        const taskId = `ai-file-${fileId}-${Date.now()}`;
        showSuccess('Bilgi', `"${fileName}" için AI işi global kuyruğa alındı`);
        startTrackedAnalysis(
            taskId,
            `Dosya Analizi: ${fileName}`,
            () => fetch(`${API_URL}/analysis/file/${fileId}?missing_only=true&task_id=${encodeURIComponent(taskId)}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ force: true })
            })
        );
    }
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
    const style = getTokenBadgeStyle(value);
    return `<span style="display:inline-block; margin-left:6px; padding:1px 6px; border-radius:999px; font-size:11px; ${style}">~${value} token${codeMode ? `, ${codeMode}` : ''}</span>`;
}

function analyzeSingleFunction(functionId) {
    // Generate AI summary for single function
    const taskId = `ai-func-${functionId}-${Date.now()}`;
    startTrackedAnalysis(
        taskId,
        `Fonksiyon Analizi: #${functionId}`,
        () => fetch(`${API_URL}/analysis/function/${functionId}/ai-summary?task_id=${encodeURIComponent(taskId)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force: true })
        })
    );
}

function renderReport(reportData, errorData) {
    const container = document.getElementById('reportContainer');
    const missingTargets = collectMissingFileTargets(reportData);
    const missingFilesCount = missingTargets.length;
    const missingFunctionsTotal = missingTargets.reduce((sum, t) => sum + t.missingCount, 0);

    const stats = reportData.statistics;
    const canAnalyze = currentUser && (currentUser.role === 'admin' || currentUser.role === 'developer');

    let html = `
        <div style="background: white; padding: 20px; border-radius: 4px; margin-bottom: 20px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:12px;">
                <h3 style="margin:0;">📊 Genel İstatistikler</h3>
                ${canAnalyze ? `
                <button
                    class="btn btn-sm"
                    onclick="analyzeAllMissingFiles()"
                    ${missingFilesCount === 0 ? 'disabled' : ''}
                    style="background:${missingFilesCount === 0 ? '#bdc3c7' : '#16a085'}; color:white; border:none; border-radius:4px; padding:8px 12px; cursor:${missingFilesCount === 0 ? 'not-allowed' : 'pointer'};">
                    🤖 Analiz Edilmeyen Tum Dosyalari Analiz Et (${missingFilesCount})
                </button>
                ` : ''}
            </div>
            <div style="font-size:13px; color:#7f8c8d; margin-bottom:10px;">
                Bekleyen dosya: <strong>${missingFilesCount}</strong> | Bekleyen fonksiyon: <strong>${missingFunctionsTotal}</strong>
            </div>
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px;">
                <div style="background: #f0f8ff; padding: 15px; border-radius: 4px;">
                    <div style="font-size: 24px; font-weight: bold; color: #3498db;">${stats.total}</div>
                    <div style="color: #7f8c8d; font-size: 14px;">Toplam Fonksiyon</div>
                </div>
                <div style="background: #f0fff4; padding: 15px; border-radius: 4px;">
                    <div style="font-size: 24px; font-weight: bold; color: #27ae60;">${stats.with_summary}</div>
                    <div style="color: #7f8c8d; font-size: 14px;">✅ Özetlenmiş</div>
                </div>
                <div style="background: #fff5f5; padding: 15px; border-radius: 4px;">
                    <div style="font-size: 24px; font-weight: bold; color: #e74c3c;">${stats.without_summary}</div>
                    <div style="color: #7f8c8d; font-size: 14px;">❌ Özetlenmeyen</div>
                </div>
                <div style="background: #fdf8f0; padding: 15px; border-radius: 4px;">
                    <div style="font-size: 24px; font-weight: bold; color: #f39c12;">${stats.coverage}</div>
                    <div style="color: #7f8c8d; font-size: 14px;">Kapsama Oranı</div>
                </div>
            </div>
        </div>
    `;

    const errorItems = (errorData && Array.isArray(errorData.items)) ? errorData.items : [];
    html += `
        <div style="background: #fff8f8; padding: 16px; border-radius: 6px; margin-bottom: 18px; border: 1px solid #ffd9d9;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px;">
                <h3 style="margin:0; color:#c0392b;">🚨 Error: Özetleri</h3>
                ${canAnalyze ? `
                <div style="display:flex; gap:8px;">
                    <button class="btn btn-sm" onclick="reanalyzeAllErrorSummaries()" style="background:#3498db; color:white; border:none; border-radius:4px; padding:6px 10px; cursor:pointer;">🤖 Tümünü Tekrar Analiz Et</button>
                    <button class="btn btn-sm" onclick="clearAllErrorSummaries()" style="background:#e67e22; color:white; border:none; border-radius:4px; padding:6px 10px; cursor:pointer;">🧹 Tüm Error Özetlerini Temizle</button>
                </div>
                ` : ''}
            </div>
            <div style="font-size:13px; color:#7f8c8d; margin-bottom:8px;">Toplam Error özeti: <strong>${errorItems.length}</strong></div>
            ${errorItems.length === 0 ? `
                <div style="color:#27ae60; font-size:13px;">✅ Error: ile başlayan özet bulunamadı</div>
            ` : `
                <div style="max-height:320px; overflow:auto; border-top:1px solid #f0cfcf; padding-top:8px;">
                    ${errorItems.map(item => `
                        <div style="background:white; border:1px solid #f2dede; border-left:4px solid #e74c3c; border-radius:4px; padding:8px; margin-bottom:8px;">
                            <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                                <div>
                                    <strong>${item.qualified_name}</strong>
                                    <div style="font-size:12px; color:#7f8c8d;">${item.project_name || '-'} • ${item.file_path || '-'}</div>
                                </div>
                                ${canAnalyze ? `
                                <div style="display:flex; gap:6px;">
                                    <button onclick="reanalyzeErrorSummary(${item.function_id})" style="background:#3498db; color:white; border:none; border-radius:3px; padding:4px 8px; cursor:pointer;">🤖 Tekrar AI Analiz</button>
                                    <button onclick="clearErrorSummary(${item.function_id})" style="background:#e67e22; color:white; border:none; border-radius:3px; padding:4px 8px; cursor:pointer;">🧹 Temizle</button>
                                </div>
                                ` : ''}
                            </div>
                            <div style="font-size:12px; color:#c0392b; margin-top:6px; white-space:pre-wrap;">${(item.ai_summary || '').slice(0, 260)}</div>
                        </div>
                    `).join('')}
                </div>
            `}
        </div>
    `;

    // Proje detayları
    if (reportData.projects && reportData.projects.length > 0) {
        html += '<h3>📁 Proje Bazlı Detaylar</h3>';

        reportData.projects.forEach(project => {
            const pStats = project.statistics;
            const fileEntries = project.files ? Object.entries(project.files) : [];
            const pendingFiles = fileEntries.filter(([, fileData]) => (fileData.total - fileData.with_summary) > 0);
            const completedFiles = fileEntries.filter(([, fileData]) => fileData.total > 0 && fileData.with_summary === fileData.total);

            const renderFileCard = ([fileName, fileData]) => {
                const coverage = fileData.total > 0 ? Math.round((fileData.with_summary / fileData.total) * 100) : 0;
                const isComplete = coverage === 100;
                const progressColor = coverage === 100 ? '#27ae60' : coverage >= 80 ? '#f39c12' : '#e74c3c';
                const fileNameArg = JSON.stringify(fileName).replace(/"/g, '&quot;');
                const missingFunctions = Array.isArray(fileData.missing_functions)
                    ? fileData.missing_functions
                    : (fileData.functions || []).filter(f => !f.has_summary);
                const summarizedFunctions = Array.isArray(fileData.functions)
                    ? fileData.functions.filter(f => f.has_summary)
                    : [];
                const allFunctions = Array.isArray(fileData.functions) ? fileData.functions : [];
                const tokenValues = allFunctions
                    .map(f => Number(f.ai_estimated_input_tokens || 0))
                    .filter(v => v > 0);
                const minTokens = tokenValues.length > 0 ? Math.min(...tokenValues) : 0;
                const maxTokens = tokenValues.length > 0 ? Math.max(...tokenValues) : 0;
                const rangeStyle = getTokenBadgeStyle(maxTokens);

                return `
                    <div style="background: ${isComplete ? '#f0fff4' : '#fff5f5'}; margin-top: 10px; padding: 10px; border-radius: 4px; border-left: 3px solid ${progressColor};">
                        <div style="display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;">
                            <div style="flex: 1; min-width: 220px;">
                                <strong>${fileName}</strong>
                                <div style="font-size: 14px; color: #7f8c8d; margin-top: 5px;">
                                    İlerleme: <strong style="color: ${progressColor};">${coverage}%</strong> (${fileData.with_summary}/${fileData.total})
                                </div>
                                <div style="font-size: 12px; color: #7f8c8d; margin-top: 4px;">
                                    Eksik: <strong>${missingFunctions.length}</strong> | Tamamlanan: <strong>${summarizedFunctions.length}</strong>
                                </div>
                                <div style="font-size: 12px; color: #7f8c8d; margin-top: 4px;">
                                    AI Tahmini Token Araligi:
                                    <span style="display:inline-block; margin-left:6px; padding:1px 6px; border-radius:999px; font-size:11px; ${rangeStyle}">
                                        ${minTokens} - ${maxTokens} token
                                    </span>
                                </div>
                                <div style="width: 200px; height: 8px; background: #e0e0e0; border-radius: 4px; margin-top: 5px; overflow: hidden;">
                                    <div style="width: ${coverage}%; height: 100%; background: ${progressColor};"></div>
                                </div>
                            </div>
                            <div style="display: flex; gap: 5px; flex-wrap: wrap;">
                                ${coverage < 100 ? (canAnalyze ? `
                                    <button class="btn btn-sm" onclick="analyzeMissingFunctions(${project.id}, ${fileNameArg}, ${fileData.file_id})" 
                                            style="padding: 6px 12px; background: #3498db; color: white; border: none; border-radius: 3px; cursor: pointer;">
                                        🤖 Analiz Et (${missingFunctions.length})
                                    </button>
                                ` : `<span style="color: #7f8c8d; font-weight: bold;">Eksik Özetler Var</span>`) : `
                                    <span style="color: #27ae60; font-weight: bold;">✅ Tamamlandı</span>
                                `}
                                <button class="btn btn-sm" onclick="toggleFileDetails(this, ${fileData.file_id})" 
                                        style="padding: 6px 12px; background: #95a5a6; color: white; border: none; border-radius: 3px; cursor: pointer;">
                                    📋 Detaylar
                                </button>
                            </div>
                        </div>
                        
                        <div data-file-id="${fileData.file_id}" style="display: none; margin-top: 10px; padding-top: 10px; border-top: 1px solid #ddd;">
                            <details ${missingFunctions.length > 0 ? 'open' : ''} style="background:white; border:1px solid #f1d2d2; border-radius:4px; padding:8px 10px; margin-bottom:10px;">
                                <summary style="cursor:pointer; font-weight:bold; color:#c0392b;">
                                    ❌ Eksik Özetler (${missingFunctions.length})
                                </summary>
                                ${missingFunctions.length > 0 ? `
                                    <ul style="margin: 8px 0 0 20px; font-size: 13px;">
                                        ${missingFunctions.map(f => `
                                            <li style="margin: 5px 0;">
                                                <span style="color: #e74c3c;">❌</span>
                                                <strong>${f.qualified_name}</strong> (${f.type})
                                                ${renderTokenBadge(f.ai_estimated_input_tokens, f.ai_code_mode || 'full')}
                                                ${canAnalyze ? `
                                                <button onclick="analyzeSingleFunction(${f.function_id})" 
                                                        style="margin-left: 10px; padding: 2px 6px; background: #3498db; color: white; border: none; border-radius: 2px; cursor: pointer; font-size: 11px;">
                                                    🤖 Analiz
                                                </button>
                                                ` : ''}
                                            </li>
                                        `).join('')}
                                    </ul>
                                ` : `
                                    <p style="margin-top: 8px; color: #27ae60; font-size: 13px;">✅ Eksik özet yok</p>
                                `}
                            </details>

                            <details style="background:white; border:1px solid #d8eadc; border-radius:4px; padding:8px 10px;">
                                <summary style="cursor:pointer; font-weight:bold; color:#1e8449;">
                                    ✅ Özetlenmiş Fonksiyonlar (${summarizedFunctions.length})
                                </summary>
                                ${summarizedFunctions.length > 0 ? `
                                    <ul style="margin: 8px 0 0 20px; font-size: 13px;">
                                        ${summarizedFunctions.map(f => `
                                            <li style="margin: 5px 0; color:#1e8449;">
                                                <span>✅</span>
                                                <strong>${f.qualified_name}</strong> (${f.type})
                                                ${renderTokenBadge(f.ai_estimated_input_tokens, f.ai_code_mode || 'full')}
                                            </li>
                                        `).join('')}
                                    </ul>
                                ` : `
                                    <p style="margin-top: 8px; color: #7f8c8d; font-size: 13px;">Özetlenmiş fonksiyon yok</p>
                                `}
                            </details>
                        </div>
                    </div>
                `;
            };

            html += `
                <div style="background: white; padding: 15px; margin-bottom: 15px; border-left: 4px solid #3498db; border-radius: 4px;">
                    <h4 style="margin-top: 0;">${project.name}</h4>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 10px;">
                        <div><strong>Fonksiyonlar:</strong> ${pStats.total}</div>
                        <div><strong>Özetlendi:</strong> ${pStats.with_summary} (${pStats.coverage})</div>
                        <div><strong>Beklemede:</strong> ${pStats.without_summary}</div>
                    </div>
            `;

            if (fileEntries.length > 0) {
                const pendingFunctionsTotal = pendingFiles.reduce((sum, [, fileData]) => sum + ((fileData.total || 0) - (fileData.with_summary || 0)), 0);
                const completedFunctionsTotal = completedFiles.reduce((sum, [, fileData]) => sum + (fileData.with_summary || 0), 0);

                html += '<div style="margin-top: 15px;"><strong>Dosyalar:</strong>';
                html += `
                    <details open style="margin-top:10px; background:#fff8f8; border:1px solid #f2d1d1; border-radius:6px; padding:10px 12px;">
                        <summary style="cursor:pointer; font-weight:bold; color:#c0392b;">
                            ❌ Analiz Edilmemiş / Eksik Özetli Dosyalar (${pendingFiles.length} dosya, ${pendingFunctionsTotal} fonksiyon)
                        </summary>
                        ${pendingFiles.length > 0
                            ? pendingFiles.map(renderFileCard).join('')
                            : '<p style="margin:10px 0 0 0; color:#27ae60; font-size:13px;">✅ Eksik özetli dosya yok</p>'}
                    </details>
                `;

                html += `
                    <details style="margin-top:10px; background:#f5fff7; border:1px solid #d6eadb; border-radius:6px; padding:10px 12px;">
                        <summary style="cursor:pointer; font-weight:bold; color:#1e8449;">
                            ✅ Analiz Edilmiş / Tamamlanan Dosyalar (${completedFiles.length} dosya, ${completedFunctionsTotal} fonksiyon)
                        </summary>
                        ${completedFiles.length > 0
                            ? completedFiles.map(renderFileCard).join('')
                            : '<p style="margin:10px 0 0 0; color:#7f8c8d; font-size:13px;">Tamamlanan dosya yok</p>'}
                    </details>
                `;

                html += '</div>';
            }

            html += '</div>';
        });
    }

    container.innerHTML = html;
}

// ============================================
// SECTION: Admin Panel Functions
// ============================================

function showAdminPanel() {
    if (currentUser && (currentUser.role === 'admin' || currentUser.is_superadmin)) {
        showSection('adminPanel');
        loadAllUsers();
    } else {
        showError('Erişim Hatası', 'Sadece admin kullanıcılar erişebilir');
    }
}

function switchAdminTab(tabName) {
    // Hide all tabs
    ['usersTab', 'rolesTab', 'auditTab', 'orgsTab', 'teamsTab', 'invitationsTab'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    });

    // Show selected tab
    const target = document.getElementById(tabName + 'Tab');
    if (target) target.style.display = 'block';

    // Update button styles
    document.querySelectorAll('#adminPanel .tabs .tab-btn').forEach(btn => {
        btn.classList.remove('active');
    });
    if (event && event.target) event.target.classList.add('active');
}

function loadAllUsers() {
    fetch(`${API_URL}/users/admin/all`)
        .then(response => response.json())
        .then(data => {
            if (Array.isArray(data)) {
                renderUsersList(data);
            } else {
                showError('Hata', 'Kullanıcı listesi alınamadı');
            }
        })
        .catch(err => showError('Hata', `Kullanıcılar yüklenirken hata: ${err}`));
}

function renderUsersList(users) {
    const container = document.getElementById('usersList');

    if (users.length === 0) {
        container.innerHTML = '<p style="text-align: center; color: #999;">Kullanıcı bulunamadı</p>';
        return;
    }

    let html = '<table style="width:100%; border-collapse: collapse;">';
    html += '<tr style="background: #f5f5f5; border-bottom: 2px solid #ccc;">';
    html += '<th style="padding: 10px; text-align: left;">Kullanıcı Adı</th>';
    html += '<th style="padding: 10px; text-align: left;">Ad Soyad</th>';
    html += '<th style="padding: 10px; text-align: left;">Email</th>';
    html += '<th style="padding: 10px; text-align: left;">Rol</th>';
    html += '<th style="padding: 10px; text-align: left;">Durum</th>';
    html += '<th style="padding: 10px; text-align: center;">İşlemler</th>';
    html += '</tr>';

    users.forEach(user => {
        const roleBadge = {
            'admin': '👑 Admin',
            'developer': '👨‍💻 Geliştirici',
            'analyzer': '🔍 Analizci'
        }[user.role] || user.role;

        const statusBadge = user.is_active ? '✅ Aktif' : '❌ Pasif';

        html += '<tr style="border-bottom: 1px solid #eee;">';
        html += `<td style="padding: 10px;">${user.username}</td>`;
        html += `<td style="padding: 10px;">${user.full_name || '-'}</td>`;
        html += `<td style="padding: 10px;">${user.email || '-'}</td>`;
        html += `<td style="padding: 10px;">${roleBadge}</td>`;
        html += `<td style="padding: 10px;">${statusBadge}</td>`;
        html += `<td style="padding: 10px; text-align: center;">`;
        html += `<button class="btn btn-sm" onclick="editUser(${user.id})" style="padding: 5px 10px; margin: 0 2px;">✏️ Düzenle</button>`;
        html += `<button class="btn btn-sm" onclick="deleteUser(${user.id})" style="padding: 5px 10px; margin: 0 2px; background: #e74c3c;">🗑️ Sil</button>`;
        html += '</td>';
        html += '</tr>';
    });

    html += '</table>';
    container.innerHTML = html;
}

function showCreateUserForm() {
    document.getElementById('createUserModal').classList.add('visible');
    hideEditUserForm(); // Ensure edit is closed
}

function hideCreateUserForm() {
    document.getElementById('createUserModal').classList.remove('visible');
    document.getElementById('adminNewUsername').value = '';
    document.getElementById('adminNewPassword').value = '';
    document.getElementById('adminNewUserFullName').value = '';
    document.getElementById('adminNewUserEmail').value = '';
}

function createNewUser() {
    const username = document.getElementById('adminNewUsername').value.trim();
    const password = document.getElementById('adminNewPassword').value.trim();
    const role = document.getElementById('adminNewUserRole').value;
    const fullName = document.getElementById('adminNewUserFullName').value.trim();
    const email = document.getElementById('adminNewUserEmail').value.trim();

    if (!username || !password) {
        showError('Hata', 'Kullanıcı adı ve şifre gerekli');
        return;
    }

    if (password.length < 4) {
        showError('Hata', 'Şifre en az 4 karakter olmalıdır');
        return;
    }

    fetch(`${API_URL}/users/admin/create`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, role, full_name: fullName, email })
    })
        .then(response => response.json())
        .then(data => {
            if (data.user_id) {
                showSuccess('Başarılı', 'Kullanıcı oluşturuldu');
                hideCreateUserForm();
                loadAllUsers();
            } else {
                showError('Hata', data.error || 'Kullanıcı oluşturulamadı');
            }
        })
        .catch(err => showError('Hata', `Hata: ${err}`));
}

function editUser(userId) {
    fetch(`${API_URL}/users/admin/${userId}`)
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                showError('Hata', data.error);
                return;
            }

            document.getElementById('editUserId').value = data.id;
            document.getElementById('editUsername').value = data.username || '';
            document.getElementById('editUserFullName').value = data.full_name || '';
            document.getElementById('editUserEmail').value = data.email || '';
            document.getElementById('editUserRole').value = data.role || 'analyzer';
            document.getElementById('editUserStatus').value = data.is_active ? '1' : '0';
            document.getElementById('editUserPassword').value = '';

            document.getElementById('editUserModal').classList.add('visible');
            hideCreateUserForm(); // Ensure create is closed
        })
        .catch(err => showError('Hata', `Kullanıcı bilgileri alınırken hata: ${err}`));
}

function hideEditUserForm() {
    document.getElementById('editUserModal').classList.remove('visible');
}

function updateUser() {
    const userId = document.getElementById('editUserId').value;
    const fullName = document.getElementById('editUserFullName').value.trim();
    const email = document.getElementById('editUserEmail').value.trim();
    const role = document.getElementById('editUserRole').value;
    const isActive = parseInt(document.getElementById('editUserStatus').value);
    const password = document.getElementById('editUserPassword').value.trim();

    if (!userId) return;

    const payload = {
        full_name: fullName,
        email: email,
        role: role,
        is_active: isActive
    };

    if (password) {
        if (password.length < 4) {
            showError('Hata', 'Şifre en az 4 karakter olmalıdır');
            return;
        }
        payload.password = password;
    }

    fetch(`${API_URL}/users/admin/${userId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
        .then(response => response.json())
        .then(data => {
            if (data.message) {
                showSuccess('Başarılı', 'Kullanıcı güncellendi');
                hideEditUserForm();
                loadAllUsers();
            } else {
                showError('Hata', data.error || 'Kullanıcı güncellenemedi');
            }
        })
        .catch(err => showError('Hata', `Güncelleme sırasında hata: ${err}`));
}

function deleteUser(userId) {
    if (confirm('Bu kullanıcıyı silmek istediğinizden emin misiniz?')) {
        fetch(`${API_URL}/users/admin/${userId}/delete`, {
            method: 'DELETE'
        })
            .then(response => response.json())
            .then(data => {
                if (data.message) {
                    showSuccess('Başarılı', 'Kullanıcı silindi');
                    loadAllUsers();
                } else {
                    showError('Hata', data.error || 'Kullanıcı silinemedi');
                }
            })
            .catch(err => showError('Hata', `Hata: ${err}`));
    }
}

// ============================================
// SECTION: Permissions Panel Functions
// ============================================

function showPermissionsPanel() {
    if (currentUser && (currentUser.role === 'admin' || currentUser.role === 'developer')) {
        showSection('permissionsPanel');
        loadProjectsForPermissions();
    } else {
        showError('Erişim Hatası', 'Sadece admin ve geliştirici erişebilir');
    }
}

function loadProjectsForPermissions() {
    fetch(`${API_URL}/projects`)
        .then(response => response.json())
        .then(data => {
            const select = document.getElementById('projectSelectForPermissions');
            select.innerHTML = '<option value="">Proje seçin...</option>';

            if (Array.isArray(data)) {
                data.forEach(proj => {
                    const option = document.createElement('option');
                    option.value = proj.id;
                    option.textContent = proj.name;
                    select.appendChild(option);
                });
            }
        })
        .catch(err => console.error('Projeler yüklenirken hata:', err));
}

function loadProjectPermissions() {
    const projectId = document.getElementById('projectSelectForPermissions').value;
    if (!projectId) {
        document.getElementById('permissionsContent').style.display = 'none';
        return;
    }

    // GELIS42: proje-ekip atamasini hazirla
    currentProjectId = Number(projectId);
    if (typeof populateTeamSelects === 'function') populateTeamSelects();
    const proj = (typeof allProjects !== 'undefined' ? allProjects : []).find(p => p.id === Number(projectId));
    const teamSel = document.getElementById('teamSelectForProject');
    if (teamSel) teamSel.value = proj && proj.team_id ? String(proj.team_id) : '';
    if (typeof loadProjectTeamMembers === 'function') {
        loadProjectTeamMembers(currentProjectId, proj ? proj.team_id : null);
    }

    // First load project users (assigned users)
    fetch(`${API_URL}/users/projects/${projectId}/permissions`)
        .then(response => response.json().then(data => ({ status: response.status, ok: response.ok, body: data })))
        .then(result => {
            if (!result.ok) {
                renderProjectUsers({ error: result.body.error || 'Bu projenin izinlerini görme yetkiniz yok.' });
                document.getElementById('userSelectForPermission').innerHTML = '<option value="">Yetki yok...</option>';
                return;
            }

            const assignedUsers = Array.isArray(result.body) ? result.body : [];
            renderProjectUsers(assignedUsers);

            // Now load available users for dropdown safely
            loadAvailableUsersForProjectRole(assignedUsers);
        })
        .catch(err => showError('Hata', `Kullanıcılar yüklenirken hata: ${err}`));

    document.getElementById('permissionsContent').style.display = 'block';
}

function loadAvailableUsersForProjectRole(assignedUsers) {
    fetch(`${API_URL}/users/list`)
        .then(response => {
            if (!response.ok) return null;
            return response.json();
        })
        .then(allUsers => {
            const userSelect = document.getElementById('userSelectForPermission');
            if (!allUsers) {
                userSelect.innerHTML = '<option value="">Kullanıcılar alınamadı...</option>';
                return;
            }

            const currentUsers = new Set();
            assignedUsers.forEach(u => currentUsers.add(u.id));

            userSelect.innerHTML = '<option value="">Kullanıcı seçin...</option>';
            allUsers.forEach(user => {
                if (!currentUsers.has(user.id)) {
                    const option = document.createElement('option');
                    option.value = user.id;
                    option.textContent = `${user.username} (${user.role})`;
                    userSelect.appendChild(option);
                }
            });
        })
        .catch(err => console.error('Hata:', err));
}

function renderProjectUsers(users) {
    const container = document.getElementById('projectUsersList');

    if (users && users.error) {
        container.innerHTML = `<p style="text-align: center; color: #e74c3c;">${users.error}</p>`;
        return;
    }

    if (!Array.isArray(users) || users.length === 0) {
        container.innerHTML = '<p style="text-align: center; color: #999;">Bu projeye erişim hakkı olan kimse yok</p>';
        return;
    }

    let html = '<table style="width:100%; border-collapse: collapse;">';

    users.forEach(user => {
        const ownerBadge = user.is_owner ? '👤 Sahip' : '📤 Paylaşım';
        const accessBadge = user.read_only ? '🔒 Salt Okuma' : '✏️ Tam Erişim';

        html += '<tr style="border-bottom: 1px solid #eee; padding: 10px;">';
        html += `<td style="padding: 10px; width: 20%;">${user.username}</td>`;
        html += `<td style="padding: 10px; width: 20%;">${user.role}</td>`;
        html += `<td style="padding: 10px; width: 30%;">${ownerBadge}</td>`;
        html += `<td style="padding: 10px; width: 30%;">${accessBadge}</td>`;

        if (!user.is_owner) {
            html += `<td style="padding: 10px;"><button class="btn btn-sm" onclick="revokePermission(${user.id})" style="padding: 5px 10px; background: #e74c3c;">🗑️ Kaldır</button></td>`;
        } else {
            html += '<td></td>';
        }
        html += '</tr>';
    });

    html += '</table>';
    container.innerHTML = html;
}

function grantPermission() {
    const projectId = document.getElementById('projectSelectForPermissions').value;
    const userId = document.getElementById('userSelectForPermission').value;
    const readOnly = document.getElementById('readOnlyToggle').checked;

    if (!projectId || !userId) {
        showError('Hata', 'Proje ve kullanıcı seçin');
        return;
    }

    fetch(`${API_URL}/users/projects/${projectId}/permissions/grant`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            user_id: parseInt(userId),
            permission_level: 'read',
            read_only: readOnly
        })
    })
        .then(response => response.json())
        .then(data => {
            if (data.message) {
                showSuccess('Başarılı', 'İzin verildi');
                loadProjectPermissions();
            } else {
                showError('Hata', data.error || 'İzin verilemedi');
            }
        })
        .catch(err => showError('Hata', `Hata: ${err}`));
}

function revokePermission(userId) {
    const projectId = document.getElementById('projectSelectForPermissions').value;

    if (confirm('Bu kullanıcının proje erişimini kaldırmak istediğinizden emin misiniz?')) {
        fetch(`${API_URL}/users/projects/${projectId}/permissions/revoke`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ user_id: userId })
        })
            .then(response => response.json())
            .then(data => {
                if (data.message) {
                    showSuccess('Başarılı', 'İzin kaldırıldı');
                    loadProjectPermissions();
                } else {
                    showError('Hata', data.error || 'İzin kaldırılamadı');
                }
            })
            .catch(err => showError('Hata', `Hata: ${err}`));
    }
}

async function loadAuditLogs() {
    const listEl = document.getElementById('auditLogsList');
    if (!listEl) return;

    listEl.innerHTML = '<p style="color:#999;">Yükleniyor...</p>';

    const user = document.getElementById('auditFilterUser')?.value?.trim() || '';
    const action = document.getElementById('auditFilterAction')?.value?.trim() || '';
    const from = document.getElementById('auditFilterFrom')?.value || '';
    const to = document.getElementById('auditFilterTo')?.value || '';

    const params = new URLSearchParams({ limit: 200 });
    if (user) params.append('username', user);
    if (action) params.append('action', action);
    if (from) params.append('from', from);
    if (to) params.append('to', to);

    try {
        const response = await fetch(`${API_URL}/admin/audit-logs?${params}`);
        if (!response.ok) {
            const err = await response.json();
            listEl.innerHTML = `<p style="color:red;">Hata: ${err.error || 'Bilinmeyen hata'}</p>`;
            return;
        }
        const data = await response.json();
        const logs = data.logs || [];

        if (logs.length === 0) {
            listEl.innerHTML = '<p style="color:#999;">Bu filtreye ait log kaydı bulunamadı.</p>';
            return;
        }

        const ACTION_LABELS = {
            'login': '🔑 Giriş',
            'logout': '🔓 Çıkış',
            'project_view': '👁️ Proje Görüntüleme',
            'project_upload': '⬆️ Proje Yükleme',
            'project_delete': '🗑️ Proje Silme',
            'project_update': '✏️ Proje Güncelleme',
            'project_reanalyze': '🔄 Tekrar Analiz',
            'ai_summary_generated': '🤖 AI Özeti',
            'bulk_ai_summary_started': '🤖🔄 Toplu AI Analizi',
        };

        let html = `
            <p style="color:#666; font-size:13px; margin-bottom:10px;">Gösterilen: ${logs.length} / Toplam: ${data.total}</p>
            <div style="overflow-x:auto;">
            <table style="width:100%; border-collapse:collapse; font-size:13px;">
                <thead>
                    <tr style="background:#f5f5f5; text-align:left;">
                        <th style="padding:8px 12px; border-bottom:2px solid #ddd;">Tarih</th>
                        <th style="padding:8px 12px; border-bottom:2px solid #ddd;">Kullanıcı</th>
                        <th style="padding:8px 12px; border-bottom:2px solid #ddd;">Aksiyon</th>
                        <th style="padding:8px 12px; border-bottom:2px solid #ddd;">Kaynak</th>
                        <th style="padding:8px 12px; border-bottom:2px solid #ddd;">IP Adresi</th>
                        <th style="padding:8px 12px; border-bottom:2px solid #ddd;">Detay</th>
                    </tr>
                </thead>
                <tbody>
        `;

        logs.forEach((log, idx) => {
            const label = ACTION_LABELS[log.action] || log.action;
            const resource = log.resource_type ? `${log.resource_type} #${log.resource_id || ''}` : '-';
            const rowBg = idx % 2 === 0 ? '#fff' : '#fafafa';
            html += `
                <tr style="background:${rowBg};">
                    <td style="padding:7px 12px; border-bottom:1px solid #eee; color:#555;">${log.created_at ? log.created_at.replace('T', ' ').substring(0, 19) : '-'}</td>
                    <td style="padding:7px 12px; border-bottom:1px solid #eee;"><strong>${log.username || '-'}</strong></td>
                    <td style="padding:7px 12px; border-bottom:1px solid #eee;">${label}</td>
                    <td style="padding:7px 12px; border-bottom:1px solid #eee; color:#666;">${resource}</td>
                    <td style="padding:7px 12px; border-bottom:1px solid #eee; color:#888; font-size:12px;">${log.ip_address || '-'}</td>
                    <td style="padding:7px 12px; border-bottom:1px solid #eee; color:#888; font-size:12px;">${log.details || ''}</td>
                </tr>
            `;
        });

        html += '</tbody></table></div>';
        listEl.innerHTML = html;

    } catch (err) {
        listEl.innerHTML = `<p style="color:red;">Hata: ${err}</p>`;
    }
}
