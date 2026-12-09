from flask import Blueprint, request, jsonify
from backend.ai_client import LocalAIClient
from backend.database import db
from backend.analyzers.advanced_analyzer import AdvancedCodeAnalyzer
from backend.progress_tracker import progress_tracker, TaskCancelled
from backend.external_resolver import (
    parse_imports, resolve_external_call, MAX_EXTERNAL_FUNCTIONS,
)
from backend.logger import logger, log_analysis, log_ai_call, log_error, log_audit, log_file_analysis_start, log_file_analysis_complete
from backend.permission_manager import (
    get_user_from_session, login_required, admin_required,
    check_permission, check_project_access,
)
from config.config import AI_SUMMARY_WORKERS, AI_SUMMARY_MAX_TOKENS, UPLOAD_DIR
import json
import os
import uuid
import re
import threading
import math
import time
from concurrent.futures import ThreadPoolExecutor

CALL_NAME_PATTERN = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\(')
QUALIFIED_CALL_PATTERN = re.compile(r'([A-Za-z_][\w.]*)\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(')  # receiver.method() (noktalı alıcı dahil)
PY_IMPORT_PATTERN = re.compile(r'^\s*(?:from\s+[\w\.]+\s+import\s+([\w\s,\*]+)|import\s+([\w\.,\s]+))', re.MULTILINE)
JS_IMPORT_PATTERN = re.compile(r'^\s*import\s+(?:([\w\{\}\s,\*]+)\s+from\s+)?[\"\'][^\"\']+[\"\']', re.MULTILINE)
JAVA_IMPORT_PATTERN = re.compile(r'^\s*import\s+(?:static\s+)?([\w\.\*]+)\s*;', re.MULTILINE)
CALL_KEYWORDS = {
    'if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'super', 'this',
    'else', 'try', 'throw', 'typeof', 'sizeof'
}
COMMON_EXTERNAL_CALLS = {
    'print', 'len', 'str', 'int', 'float', 'dict', 'list', 'set', 'tuple',
    'fetch', 'setTimeout', 'setInterval', 'require', 'console', 'log',
    'System', 'Math', 'String', 'Integer', 'Long', 'Double'
}

MAX_AI_CODE_LINES = 360
CLASS_HEADER_PREVIEW_LINES = 40
MAX_CLASS_METHOD_SIGNATURES = 180


def _is_ai_error_response(summary_text):
    """True when model output is an error payload, not a valid summary."""
    if not summary_text:
        return True
    text = str(summary_text).strip()
    return (
        text.startswith('Error:')
        or 'returned 400' in text
        or text.startswith('⚠️ AI Analiz Hatası:')
    )


# Paralel özetlemede aynı fonksiyonun iki kez üretilmesini engelleyen
# süreç geneli sahiplenme (claim) kümesi.
_summary_claims = set()
_summary_claims_lock = threading.Lock()


def _claim_summary(function_id):
    """Fonksiyon özeti üretim hakkını alır; başka thread'de ise False döner."""
    with _summary_claims_lock:
        if function_id in _summary_claims:
            return False
        _summary_claims.add(function_id)
        return True


def _release_summary(function_id):
    """Sahiplenilen özet üretim hakkını bırakır."""
    with _summary_claims_lock:
        _summary_claims.discard(function_id)


def _load_ai_runtime_settings():
    """Load runtime AI generation parameters from ai_settings table."""
    ai_settings = {}
    settings_rows = db.execute_query(
        'SELECT setting_name, setting_value, data_type FROM ai_settings'
    )
    for row in settings_rows:
        setting = dict(row)
        name = setting['setting_name']
        value = setting['setting_value']
        data_type = setting['data_type']

        if data_type == 'integer':
            ai_settings[name] = int(value)
        elif data_type == 'float':
            ai_settings[name] = float(value)
        else:
            ai_settings[name] = value

    return {
        'temperature': ai_settings.get('temperature'),
        'top_p': ai_settings.get('top_p'),
        'max_tokens': ai_settings.get('max_tokens'),
        'summary_max_tokens': ai_settings.get('summary_max_tokens') or AI_SUMMARY_MAX_TOKENS,
    }


def _accumulate_ai_metrics(task_id, call_stats):
    """Accumulate AI token/time stats into progress tracker metrics (task + global)."""
    if not task_id or not call_stats:
        return

    task_progress = progress_tracker.get_progress(task_id) or {}
    existing = task_progress.get('metrics', {}) if isinstance(task_progress, dict) else {}

    prev_calls = int(existing.get('ai_calls') or 0)
    prev_prompt = int(existing.get('ai_prompt_tokens') or 0)
    prev_completion = int(existing.get('ai_completion_tokens') or 0)
    prev_total = int(existing.get('ai_total_tokens') or 0)
    prev_duration = float(existing.get('ai_total_duration_seconds') or 0.0)

    prompt_tokens = int(call_stats.get('prompt_tokens') or 0)
    completion_tokens = int(call_stats.get('completion_tokens') or 0)
    total_tokens = int(call_stats.get('total_tokens') or 0)
    duration_seconds = float(call_stats.get('duration_seconds') or 0.0)

    progress_tracker.set_metrics(
        task_id,
        ai_calls=prev_calls + 1,
        ai_prompt_tokens=prev_prompt + prompt_tokens,
        ai_completion_tokens=prev_completion + completion_tokens,
        ai_total_tokens=prev_total + total_tokens,
        ai_total_duration_seconds=round(prev_duration + duration_seconds, 3),
    )
    
    # Update global AI statistics
    progress_tracker.update_global_ai_stats(prompt_tokens, completion_tokens, duration_seconds)


def _prepare_function_code_for_ai(func):
    """Prepare code sent to AI with safeguards for very large class/function bodies."""
    content = func.get('content') or ''
    lines = content.split('\n')
    start_line = max(0, (func.get('start_line') or 1) - 1)
    end_line = min(len(lines), func.get('end_line') or len(lines))
    snippet_lines = lines[start_line:end_line]
    snippet_len = len(snippet_lines)

    function_type = (func.get('function_type') or '').lower()
    class_name = func.get('class_name')

    # For class-level records, avoid sending the full body to model context.
    if function_type == 'class' and snippet_len > MAX_AI_CODE_LINES:
        class_header_preview = snippet_lines[:CLASS_HEADER_PREVIEW_LINES]
        method_rows = db.execute_query(
            '''SELECT function_name, signature, start_line, end_line, function_type
               FROM functions
               WHERE project_id = ? AND file_id = ?
                 AND COALESCE(class_name, '') = COALESCE(?, '')
                 AND id != ?
               ORDER BY start_line''',
            (func.get('project_id'), func.get('file_id'), class_name, func.get('id'))
        )

        method_lines = []
        for idx, row in enumerate(method_rows or []):
            if idx >= MAX_CLASS_METHOD_SIGNATURES:
                break
            r = dict(row)
            sig = (r.get('signature') or '').strip() or r.get('function_name') or '<unknown>'
            m_start = r.get('start_line') or '-'
            m_end = r.get('end_line') or '-'
            m_type = r.get('function_type') or '-'
            method_lines.append(f"- [{m_type}] {sig}  (lines {m_start}-{m_end})")

        truncated_count = max(0, len(method_rows or []) - MAX_CLASS_METHOD_SIGNATURES)
        header = [
            '/* COMPACT_CLASS_MODE */',
            f"Class: {func.get('function_name')}",
            f"Original class size: {snippet_len} lines",
            f"Method/function entries in class: {len(method_rows or [])}",
            '',
            'Class header preview:',
            *class_header_preview,
            '',
            'Class members (signature list):',
            *(method_lines or ['- (no method signatures found)'])
        ]
        if truncated_count > 0:
            header.append(f"- ... and {truncated_count} more signatures not listed")

        compact_code = '\n'.join(header)
        return compact_code, len(compact_code.split('\n')), 'class-compact'

    # Generic safeguard for huge non-class snippets: keep head+tail.
    if snippet_len > MAX_AI_CODE_LINES:
        head_count = 220
        tail_count = 120
        compact_lines = (
            snippet_lines[:head_count]
            + ['/* ... middle section omitted to fit model context ... */']
            + snippet_lines[-tail_count:]
        )
        compact_code = '\n'.join(compact_lines)
        return compact_code, len(compact_lines), 'trimmed'

    return '\n'.join(snippet_lines), snippet_len, 'full'


def _estimate_text_tokens(text):
    """Approximate token count without model-specific tokenizer."""
    if not text:
        return 0
    # Practical heuristic for GPT-like tokenizers: ~4 chars/token in mixed code/text.
    return int(math.ceil(len(text) / 4.0))


def _estimate_ai_input_tokens(func, dependency_summaries):
    """Estimate how many input tokens a single-function AI summary call would consume."""
    func_code, _, code_mode = _prepare_function_code_for_ai(func)

    dep_block = []
    for dep in dependency_summaries or []:
        dep_name = dep.get('name') or ''
        dep_summary = dep.get('summary') or ''
        dep_block.append(f"{dep_name}: {dep_summary}")

    signature = func.get('signature') or ''
    estimated_payload = (
        f"SIGNATURE:\n{signature}\n\n"
        f"CODE_MODE:{code_mode}\n"
        f"CODE:\n{func_code}\n\n"
        f"DEPENDENCIES:\n" + '\n'.join(dep_block)
    )

    # Add a small fixed overhead for system/user instruction scaffold.
    return _estimate_text_tokens(estimated_payload) + 180, code_mode


def extract_imported_symbols(content, language):
    """Return imported/external symbol names so they are not mapped as project-internal calls."""
    symbols = set()
    lang = (language or '').lower()

    if lang == 'python':
        for match in PY_IMPORT_PATTERN.finditer(content or ''):
            from_imports = match.group(1)
            direct_imports = match.group(2)

            if from_imports:
                for item in from_imports.split(','):
                    token = item.strip().split(' as ')[-1].strip()
                    if token and token != '*':
                        symbols.add(token)

            if direct_imports:
                for item in direct_imports.split(','):
                    module_name = item.strip().split(' as ')[-1].strip().split('.')[-1]
                    if module_name:
                        symbols.add(module_name)

    elif lang in ('javascript', 'typescript'):
        for match in JS_IMPORT_PATTERN.finditer(content or ''):
            imported = (match.group(1) or '').strip()
            if not imported:
                continue
            imported = imported.replace('{', '').replace('}', '')
            for item in imported.split(','):
                token = item.strip().split(' as ')[-1].strip()
                if token and token != '*':
                    symbols.add(token)

    elif lang == 'java':
        for match in JAVA_IMPORT_PATTERN.finditer(content or ''):
            imported_path = match.group(1)
            if not imported_path:
                continue
            leaf = imported_path.split('.')[-1]
            if leaf and leaf != '*':
                symbols.add(leaf)

    return symbols


def _external_file_id(project_id, descriptor, file_cache):
    """Harici fonksiyon için sentetik source_files kaydı (yoksa oluştur)."""
    path = descriptor['file_path']
    if path in file_cache:
        return file_cache[path]
    row = db.execute_query(
        'SELECT id FROM source_files WHERE project_id = ? AND file_path = ?',
        (project_id, path),
    )
    if row:
        file_id = row[0]['id']
        # Eski/yanlış kayıtları harici olarak işaretle (yeniden analizde atlanır).
        db.execute_update(
            'UPDATE source_files SET is_external = 1 WHERE id = ? AND COALESCE(is_external, 0) = 0',
            (file_id,),
        )
    else:
        file_id = db.execute_insert(
            '''INSERT INTO source_files
               (project_id, file_path, file_name, language, content, is_external)
               VALUES (?, ?, ?, ?, ?, 1)''',
            (project_id, path, descriptor['file_name'],
             descriptor['language'], descriptor['content']),
        )
    file_cache[path] = file_id
    return file_id


def _get_or_create_external_function(project_id, descriptor, func_cache, file_cache):
    """Harici fonksiyonu functions tablosuna yaz (aynı kaynak için tekrar yazmaz)."""
    key = (
        descriptor['external_source'],
        descriptor.get('class_name') or '',
        descriptor['function_name'],
    )
    if key in func_cache:
        return func_cache[key]

    file_id = _external_file_id(project_id, descriptor, file_cache)
    func_id = db.execute_insert(
        '''INSERT INTO functions
           (project_id, file_id, function_name, function_type,
            start_line, end_line, signature, parameters, return_type,
            class_name, package_name, ai_summary,
            is_external, external_source, external_kind, summary_pending)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)''',
        (project_id, file_id, descriptor['function_name'],
         descriptor.get('function_type') or 'external',
         descriptor.get('start_line') or 1, descriptor.get('end_line') or 1,
         descriptor.get('signature') or descriptor['function_name'],
         json.dumps(descriptor.get('parameters') or []),
         descriptor.get('return_type') or '',
         descriptor.get('class_name'), descriptor.get('package_name'),
         descriptor.get('ai_summary'),
         descriptor['external_source'], descriptor['external_kind'],
         descriptor.get('summary_pending') or 0),
    )
    func_cache[key] = func_id
    return func_id

bp = Blueprint('analysis', __name__, url_prefix='/api/analysis')

@bp.route('/test-connection', methods=['GET'])
@login_required
def test_lmstudio_connection():
    """Test active AI provider connection."""
    try:
        user = get_user_from_session()
        client = LocalAIClient(user_id=user['id'] if user else None)
        status = client.test_connection()
        return jsonify(status), 200 if status['status'] == 'connected' else 503
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@bp.route('/project/<int:project_id>/analyze-single-file/<int:file_id>', methods=['POST'])
@check_project_access('write')
def analyze_single_file(project_id, file_id):
    """Analyze a single source file and extract functions (used when adding a file to an existing project)"""
    task_id = request.args.get('task_id', str(uuid.uuid4()))
    try:
        row = db.execute_query(
            'SELECT id, content, language, file_name FROM source_files WHERE id = ? AND project_id = ?',
            (file_id, project_id)
        )
        if not row:
            return jsonify({'error': 'File not found in project'}), 404

        file_row = dict(row[0])
        content = file_row['content']
        language = file_row['language']
        file_name = file_row['file_name']

        progress_tracker.start_task(task_id, total_steps=100)
        progress_tracker.update(task_id, progress=10, step=f'Analiz başlatılıyor: {file_name}', detail='')

        # Log file analysis start
        log_file_analysis_start(project_id, file_id, file_name, language)

        # Remove previous functions for this file only (don't touch the rest of the project)
        old_func_ids = db.execute_query('SELECT id FROM functions WHERE file_id = ?', (file_id,))
        for fr in (old_func_ids or []):
            fid = fr[0]
            db.execute_update('DELETE FROM function_calls WHERE caller_function_id = ? OR callee_function_id = ?', (fid, fid))
            db.execute_update('DELETE FROM entry_points WHERE function_id = ?', (fid,))
        db.execute_update('DELETE FROM functions WHERE file_id = ?', (file_id,))

        analyzer = AdvancedCodeAnalyzer()
        try:
            result = analyzer.analyze(file_name, content, language)
        except ValueError as e:
            progress_tracker.complete(task_id, success=False, message=f'Desteklenmeyen dil: {language}')
            return jsonify({'error': str(e)}), 422
        except Exception as e:
            progress_tracker.complete(task_id, success=False, message=f'Analiz hatası: {str(e)}')
            return jsonify({'error': str(e)}), 500

        functions = result.get('functions', [])
        progress_tracker.update(task_id, progress=50, step=f'{len(functions)} fonksiyon bulundu', detail='Veritabanına kaydediliyor')

        func_id_map = {}
        for func in functions:
            fid = db.execute_insert(
                '''INSERT INTO functions
                (project_id, file_id, function_name, function_type,
                start_line, end_line, signature, parameters, return_type,
                class_name, package_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (project_id, file_id, func['name'], func['type'],
                 func['start_line'], func['end_line'], func['signature'],
                 json.dumps(func['parameters']), func.get('return_type', ''),
                 func.get('class_name'), func.get('package_name'))
            )
            func_id_map[func['name']] = fid
            if func.get('is_entry', False):
                db.execute_insert(
                    'INSERT INTO entry_points (project_id, function_id, entry_type) VALUES (?, ?, ?)',
                    (project_id, fid, 'main')
                )

        progress_tracker.complete(task_id, success=True, message=f'{len(functions)} fonksiyon çıkarıldı')
        log_analysis(project_id, f"Single file analyzed: {file_name}", functions_found=len(functions))
        
        # Log file analysis complete
        log_file_analysis_complete(project_id, file_id, file_name, len(functions), language)

        return jsonify({
            'task_id': task_id,
            'file_id': file_id,
            'file_name': file_name,
            'functions_found': len(functions),
            'message': f'{len(functions)} fonksiyon başarıyla çıkarıldı'
        }), 200

    except Exception as e:
        log_error(f"analyze_single_file (file: {file_id})", e)
        progress_tracker.complete(task_id, success=False, message=f'Hata: {str(e)}')
        return jsonify({'error': str(e)}), 500


@bp.route('/project/<int:project_id>', methods=['POST'])
@check_project_access('write')
def analyze_project(project_id):
    """Analyze entire project"""
    task_id = request.args.get('task_id')
    try:
        logger.info(f"Starting analysis for project {project_id}")

        def _summary_key(file_path, file_name, class_name, function_name, signature, function_type):
            """Build stable key for restoring summaries after re-analysis."""
            return (
                (file_path or file_name or '').strip(),
                (class_name or '').strip(),
                (function_name or '').strip(),
                (signature or '').strip(),
                (function_type or '').strip(),
            )
        
        if task_id:
            progress_tracker.start_task(task_id, total_steps=100)
            progress_tracker.update(
                task_id,
                progress=2,
                step='Analiz hazırlanıyor...',
                detail=f'Proje {project_id} için analiz başlatıldı'
            )
        
        # Preserve existing AI summaries (by qualified name) so re-analysis doesn't wipe them.
        preserved_summaries = {}
        existing_rows = db.execute_query(
            'SELECT function_name, class_name, ai_summary FROM functions WHERE project_id = ?',
            (project_id,)
        )
        for row in existing_rows:
            r = dict(row)
            kval = f"{r['class_name']}.{r['function_name']}" if r.get('class_name') else r['function_name']
            if r.get('ai_summary'):
                preserved_summaries[kval] = r['ai_summary']

        # Snapshot existing summaries and restore by stable key after re-analysis.
        previous_summaries = {}
        summary_rows = db.execute_query(
            """SELECT f.function_name, f.function_type, f.signature, f.class_name, f.ai_summary,
                      s.file_path, s.file_name
               FROM functions f
               JOIN source_files s ON f.file_id = s.id
               WHERE f.project_id = ? AND f.ai_summary IS NOT NULL AND TRIM(f.ai_summary) != ''""",
            (project_id,)
        )
        for row in summary_rows:
            r = dict(row)
            key = _summary_key(
                r.get('file_path'),
                r.get('file_name'),
                r.get('class_name'),
                r.get('function_name'),
                r.get('signature'),
                r.get('function_type')
            )
            previous_summaries[key] = r.get('ai_summary')
        # Clear previous analysis data (allow re-analysis)
        db.execute_update('DELETE FROM function_calls WHERE project_id = ?', (project_id,))
        db.execute_update('DELETE FROM entry_points WHERE project_id = ?', (project_id,))
        db.execute_update('DELETE FROM functions WHERE project_id = ?', (project_id,))
        
        # Get all files in project (GELIS29: harici sentetik dosyalar yeniden analiz edilmez)
        rows = db.execute_query(
            '''SELECT id, content, language, file_name, file_path
               FROM source_files
               WHERE project_id = ? AND COALESCE(is_external, 0) = 0''',
            (project_id,)
        )
        
        if task_id:
            progress_tracker.update(
                task_id,
                progress=8,
                step='Kaynak dosyalar alındı',
                detail=f'Toplam {len(rows)} dosya analiz kuyruğunda'
            )
        
        log_analysis(project_id, "Retrieved source files", count=len(rows))
        
        analyzer = AdvancedCodeAnalyzer()
        all_functions = []
        all_entry_points = []
        skipped_unsupported = 0
        skipped_with_error = 0
        total_files = len(rows) if rows else 1
        
        for idx, row in enumerate(rows):
            if task_id:
                progress_tracker.raise_if_cancelled(task_id)
            file_id = row[0]
            content = row[1]
            language = row[2]
            file_name = row[3]
            file_path = row[4] if len(row) > 4 else None
            
            logger.debug(f"[Project {project_id}] Analyzing file {idx+1}/{len(rows)}: {file_name}")
            if task_id:
                file_progress = 10 + int(((idx + 1) / total_files) * 70)
                progress_tracker.update(
                    task_id,
                    progress=file_progress,
                    step=f'Analiz ediliyor: {file_name} ({idx+1}/{len(rows)})',
                    detail=f'Dosya işleniyor: {file_name}'
                )
            
            # Log file analysis start
            log_file_analysis_start(project_id, file_id, file_name, language)
            
            # Analyze file. Unsupported languages should not abort the whole project analysis.
            try:
                result = analyzer.analyze(file_name, content, language)
            except ValueError as e:
                skipped_unsupported += 1
                logger.debug(
                    f"[Project {project_id}] Skipped unsupported file: {file_name} "
                    f"(language={language}, reason={e})"
                )
                if task_id:
                    progress_tracker.update(
                        task_id,
                        detail=f'Atlandı (desteklenmeyen dil): {file_name} [{language}]'
                    )
                continue
            except Exception as e:
                skipped_with_error += 1
                logger.warning(
                    f"[Project {project_id}] File analysis failed: {file_name} "
                    f"(language={language}, error={e})"
                )
                if task_id:
                    progress_tracker.update(
                        task_id,
                        detail=f'Atlandı (analiz hatası): {file_name}'
                    )
                continue
            
            log_analysis(project_id, f"Analyzed {file_name}", 
                        functions_found=len(result.get('functions', [])),
                        language=language)
            
            # Log file analysis complete
            log_file_analysis_complete(project_id, file_id, file_name, len(result.get('functions', [])), language)
            
            if task_id:
                progress_tracker.update(
                    task_id,
                    detail=(
                        f'Analiz tamam: {file_name} | '
                        f"{len(result.get('functions', []))} fonksiyon"
                    )
                )
            
            # Store functions and entry points
            for func in result.get('functions', []):
                qualified = f"{func.get('class_name')}.{func.get('name')}" if func.get('class_name') else func.get('name')
                ai_summary = preserved_summaries.get(qualified)

                func_id = db.execute_insert(
                    '''INSERT INTO functions 
                    (project_id, file_id, function_name, function_type, 
                    start_line, end_line, signature, parameters, return_type,
                    class_name, package_name, ai_summary)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (project_id, file_id, func['name'], func['type'],
                    func['start_line'], func['end_line'], func['signature'],
                    json.dumps(func['parameters']), func.get('return_type', ''),
                    func.get('class_name'), func.get('package_name'), ai_summary)
                )

                restored_summary = previous_summaries.get(
                    _summary_key(
                        file_path,
                        file_name,
                        func.get('class_name'),
                        func.get('name'),
                        func.get('signature'),
                        func.get('type')
                    )
                )
                if restored_summary:
                    db.execute_update(
                        'UPDATE functions SET ai_summary = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                        (restored_summary, func_id)
                    )

                all_functions.append(func_id)
                logger.debug(f"[Project {project_id}] Stored function: {func['name']} (ID: {func_id})")
                
                # If this function is marked as entry point, add to entry_points table
                if func.get('is_entry', False):
                    entry_type = 'service' if func.get('type') == 'entry' else 'main'
                    db.execute_insert(
                        '''INSERT INTO entry_points 
                        (project_id, function_id, entry_type)
                        VALUES (?, ?, ?)''',
                        (project_id, func_id, entry_type)
                    )
                    all_entry_points.append(func_id)
                    logger.debug(f"[Project {project_id}] Marked as entry point: {func['name']} (type: {entry_type})")
                
        log_analysis(project_id, "Function extraction complete", total_functions=len(all_functions))
        if task_id:
            progress_tracker.update(
                task_id,
                progress=85,
                step='Fonksiyon çağrıları çıkarılıyor...',
                detail='Bağımlılık analizi başlatıldı'
            )
        log_analysis(
            project_id,
            "Files skipped during analysis",
            unsupported=skipped_unsupported,
            failed=skipped_with_error
        )
        
        # --- SECOND PASS: Detect Function Calls (OPTIMIZED) ---
        logger.debug(f"[Project {project_id}] Starting dependency detection")
        
        # Get all functions with their file contents again to scan for calls
        funcs_query = db.execute_query(
            '''SELECT f.id, f.file_id, f.function_name, f.class_name, f.start_line, f.end_line, s.content, s.language
               FROM functions f 
               JOIN source_files s ON f.file_id = s.id 
               WHERE f.project_id = ?''',
            (project_id,)
        )
        
        funcs_data = [dict(row) for row in funcs_query]
        dependencies_found = 0
        total_funcs = len(funcs_data)
        
        # ✅ Qualified Name Mapping: Build hash tables for O(1) lookup
        # Map 1: ClassName.FunctionName → function_id (primary lookup)
        qualified_map = {}
        # Map 2: FunctionName → [list of function_ids] (fallback for unqualified calls)
        func_name_list = {}
        # Map 3: ClassName → [list of function_ids] (for same-class matching)
        class_funcs_map = {}
        
        for func in funcs_data:
            func_id = func['id']
            func_name = func['function_name']
            class_name = func.get('class_name')
            
            # Map 2: Track all functions by name (for fallback)
            if func_name not in func_name_list:
                func_name_list[func_name] = []
            func_name_list[func_name].append({
                'id': func_id,
                'class': class_name,
                'func_data': func
            })
            
            # Map 1: Qualified name (ClassName.FunctionName)
            if class_name:
                qualified_key = f"{class_name}.{func_name}"
                qualified_map[qualified_key] = func_id
            
            # Map 3: Track functions by class (for same-class context matching)
            if class_name:
                if class_name not in class_funcs_map:
                    class_funcs_map[class_name] = {}
                class_funcs_map[class_name][func_name] = func_id
        
        imported_symbols_by_file = {}
        import_index_by_file = {}
        external_resolve_cache = {}
        external_func_cache = {}
        external_file_cache = {}
        external_count = 0
        project_root = os.path.join(UPLOAD_DIR, f'project_{project_id}')

        # GELIS29: proje bazlı harici analiz ayarları
        external_enabled = True
        external_limit = MAX_EXTERNAL_FUNCTIONS
        try:
            setting_rows = db.execute_query(
                '''SELECT external_analysis_enabled, external_max_functions
                   FROM projects WHERE id = ?''',
                (project_id,),
            )
            if setting_rows:
                sr = dict(setting_rows[0])
                external_enabled = bool(sr.get('external_analysis_enabled', 1))
                configured = sr.get('external_max_functions')
                if configured:
                    external_limit = max(0, min(int(configured), MAX_EXTERNAL_FUNCTIONS))
        except Exception as e:
            logger.warning(f"[Project {project_id}] External settings read failed: {e}")

        def _cancel_check():
            if task_id:
                progress_tracker.raise_if_cancelled(task_id)

        def _resolve_external(caller, receiver, name):
            """Harici çağrıyı çöz; limit aşılırsa None döner."""
            nonlocal external_count
            if not external_enabled or external_count >= external_limit:
                return None
            file_id = caller['file_id']
            if file_id not in import_index_by_file:
                import_index_by_file[file_id] = parse_imports(
                    caller.get('content', ''),
                    caller.get('language', ''),
                )
            descriptor = resolve_external_call(
                project_id,
                caller.get('language', ''),
                import_index_by_file[file_id],
                receiver,
                name,
                project_root,
                db,
                cache=external_resolve_cache,
                cancel_check=_cancel_check,
            )
            if not descriptor:
                return None
            callee_id = _get_or_create_external_function(
                project_id, descriptor, external_func_cache, external_file_cache
            )
            external_count += 1
            return callee_id

        # ✅ OPTIMIZATION 2: Collect all inserts for batch operation
        function_calls_batch = []
        inserted_pairs = set()
        
        for idx, caller in enumerate(funcs_data):
            if task_id:
                progress_tracker.raise_if_cancelled(task_id)
            # Extract caller's block
            lines = caller['content'].split('\n')
            start = max(0, caller['start_line'] - 1)
            end = min(len(lines), caller['end_line'])
            caller_code = '\n'.join(lines[start:end])

            # Determine file-level external/imported symbols once and cache by file_id
            file_id = caller['file_id']
            if file_id not in imported_symbols_by_file:
                imported_symbols_by_file[file_id] = extract_imported_symbols(
                    caller.get('content', ''),
                    caller.get('language', '')
                )
            file_imported_symbols = imported_symbols_by_file[file_id]

            caller_class = caller.get('class_name')
            caller_id = caller['id']
            
            # ✅ Extract QUALIFIED calls first: receiver.method()
            qualified_calls = set()
            for match in QUALIFIED_CALL_PATTERN.finditer(caller_code):
                receiver = match.group(1)
                method_name = match.group(2)
                if method_name not in CALL_KEYWORDS:
                    qualified_calls.add((receiver, method_name))
            
            # ✅ Extract UNQUALIFIED calls: foo()
            unqualified_calls = {
                match.group(1)
                for match in CALL_NAME_PATTERN.finditer(caller_code)
                if match.group(1) not in CALL_KEYWORDS
            }
            
            # Filter out external/imported symbols
            unqualified_local = {
                name for name in unqualified_calls
                if name not in COMMON_EXTERNAL_CALLS and name not in file_imported_symbols
            }
            
            # ✅ RESOLUTION STRATEGY:
            # 1. Try Qualified Calls: ONLY this/self.method() → same class method
            # 2. Try Unqualified in Same Class: method() inside ClassName
            # 3. Try Global Unqualified: method() anywhere (if unique)
            
            # 1. QUALIFIED CALLS: ONLY this/self receiver (safe, type-known)
            # Skip other receivers like selector.execute() - no type info available
            for receiver, method_name in qualified_calls:
                # ONLY match this/self (we know the type = current class)
                if receiver.lower() not in ('this', 'self'):
                    # Unknown receiver type: try resolving as an external/imported call.
                    callee_id = _resolve_external(caller, receiver, method_name)
                    if callee_id and callee_id != caller_id:
                        pair = (caller_id, callee_id)
                        if pair not in inserted_pairs:
                            function_calls_batch.append(
                                (project_id, caller_id, callee_id, 'external_call')
                            )
                            inserted_pairs.add(pair)
                            dependencies_found += 1
                    continue
                
                # this.method() or self.method() → look in same class
                if caller_class and caller_class in class_funcs_map:
                    if method_name in class_funcs_map[caller_class]:
                        callee_id = class_funcs_map[caller_class][method_name]
                        
                        if caller_id == callee_id:
                            continue
                        
                        pair = (caller_id, callee_id)
                        if pair in inserted_pairs:
                            continue
                        
                        function_calls_batch.append(
                            (project_id, caller_id, callee_id, 'qualified_call')
                        )
                        inserted_pairs.add(pair)
                        dependencies_found += 1
            
            # 2. UNQUALIFIED CALLS: foo()
            for called_name in unqualified_local:
                callee_candidates = func_name_list.get(called_name, [])
                
                if not callee_candidates:
                    continue
                
                # Priority: Same class > Single match > Skip
                same_class_candidates = [c for c in callee_candidates if c['class'] == caller_class]
                
                if same_class_candidates:
                    # Prefer same class
                    callee_id = same_class_candidates[0]['id']
                elif len(callee_candidates) == 1:
                    # Only one function with this name globally → use it
                    callee_id = callee_candidates[0]['id']
                else:
                    # Multiple candidates, ambiguous → skip
                    logger.debug(
                        f"[Project {project_id}] Ambiguous call '{called_name}' from "
                        f"{caller_class}.{caller['function_name']} - "
                        f"multiple targets found. Skipping."
                    )
                    continue
                
                if caller_id == callee_id:
                    continue
                
                pair = (caller_id, callee_id)
                if pair in inserted_pairs:
                    continue
                
                function_calls_batch.append(
                    (project_id, caller_id, callee_id, 'unqualified_call')
                )
                inserted_pairs.add(pair)
                dependencies_found += 1

            # 3. IMPORTED SYMBOLS: foo() where foo is imported from a dependency
            for called_name in unqualified_calls:
                if called_name not in file_imported_symbols:
                    continue
                callee_id = _resolve_external(caller, None, called_name)
                if not callee_id or callee_id == caller_id:
                    continue
                pair = (caller_id, callee_id)
                if pair in inserted_pairs:
                    continue
                function_calls_batch.append(
                    (project_id, caller_id, callee_id, 'external_call')
                )
                inserted_pairs.add(pair)
                dependencies_found += 1

            # ✅ OPTIMIZATION 3: Update progress during dependency detection
            if task_id and total_funcs > 0:
                progress_percent = (idx + 1) / total_funcs
                dep_progress = 82 + int(progress_percent * 18)  # 82%-100% range
                progress_tracker.update(
                    task_id,
                    progress=dep_progress,
                    step='Fonksiyon çağrıları tespit ediliyor...',
                    detail=f'Bağımlılık analizi: {idx+1}/{total_funcs} fonksiyon ({int(progress_percent*100)}%)'
                )
        
        # ✅ OPTIMIZATION 2: Batch insert all at once (single transaction)
        if function_calls_batch:
            try:
                db.execute_many(
                    '''INSERT INTO function_calls 
                    (project_id, caller_function_id, callee_function_id, call_type)
                    VALUES (?, ?, ?, ?)''',
                    function_calls_batch
                )
                logger.debug(f"[Project {project_id}] Batch inserted {len(function_calls_batch)} function calls")
            except Exception as e:
                logger.warning(f"[Project {project_id}] Batch insert failed: {e}, falling back to individual inserts")
                for insert_data in function_calls_batch:
                    db.execute_insert(
                        '''INSERT INTO function_calls 
                        (project_id, caller_function_id, callee_function_id, call_type)
                        VALUES (?, ?, ?, ?)''',
                        insert_data
                    )
        
        log_analysis(project_id, "Analysis complete", 
                    functions=len(all_functions), 
                    dependencies=dependencies_found)
        if task_id:
            progress_tracker.complete(
                task_id,
                success=True,
                message=(
                    f'Analiz tamamlandı: {len(all_functions)} fonksiyon, '
                    f'{dependencies_found} bağımlılık'
                )
            )
        
        logger.info(f"Analysis completed for project {project_id}: {len(all_functions)} functions, {dependencies_found} dependencies")
        
        return jsonify({
            'message': 'Project analyzed',
            'functions_found': len(all_functions),
            'entry_points_found': len(all_entry_points),
            'files_skipped_unsupported': skipped_unsupported,
            'files_skipped_failed': skipped_with_error
        }), 200
    
    except TaskCancelled:
        if task_id:
            progress_tracker.complete(task_id, success=False, message='İptal edildi')
        logger.info(f"Analysis cancelled for project {project_id}")
        return jsonify({'error': 'İptal edildi', 'cancelled': True, 'task_id': task_id}), 200

    except Exception as e:
        if task_id:
            progress_tracker.complete(task_id, success=False, message=f'Analiz hatası: {e}')
        log_error(f"analyze_project (project: {project_id})", e)
        return jsonify({'error': str(e)}), 500

def _generate_ai_summary_recursive(function_id, client, visited=None, depth=0, task_id=None, total_deps=0, processed=0, temperature=None, top_p=None, max_tokens=None, track_progress=True, extra_criteria=None, extra_question=None, force=False):
    """Özet üretimini tek seferlik sahiplenme (claim) ile sarar.

    Paralel toplu özetlemede aynı fonksiyonun iki thread tarafından aynı anda
    üretilmesini engeller. Claim alınamazsa bu dal atlanır; havuz sonunda
    kalanlar için ikinci bir süpürme yapılır.
    """
    if not _claim_summary(function_id):
        logger.debug(f"Function {function_id} is already being summarized by another worker, skipping")
        return None, processed
    try:
        return _generate_ai_summary_recursive_impl(
            function_id, client, visited, depth, task_id, total_deps, processed,
            temperature, top_p, max_tokens, track_progress,
            extra_criteria, extra_question, force,
        )
    finally:
        _release_summary(function_id)


def _generate_ai_summary_recursive_impl(function_id, client, visited=None, depth=0, task_id=None, total_deps=0, processed=0, temperature=None, top_p=None, max_tokens=None, track_progress=True, extra_criteria=None, extra_question=None, force=False):
    """Recursively generate AI summaries for function and its dependencies
    
    Args:
        function_id: Function ID to analyze
        client: LocalAIClient instance
        visited: Set of already processed function IDs (prevents infinite recursion)
        depth: Current recursion depth (limit to prevent stack overflow)
        task_id: Optional task ID for progress tracking
        total_deps: Total number of dependencies to process
        processed: Number of dependencies already processed
        temperature: Model temperature for AI
        top_p: Top-p sampling parameter
        max_tokens: Maximum tokens in response
        track_progress: Whether this call should update numeric progress percentage
    
    Returns:
        tuple: (str: Generated AI summary, int: updated processed count)
    """
    MAX_DEPTH = 3  # Limit recursion depth to prevent deep call chains
    
    if visited is None:
        visited = set()
    
    if function_id in visited or depth > MAX_DEPTH:
        return None, processed
    
    visited.add(function_id)

    if task_id:
        progress_tracker.raise_if_cancelled(task_id)
    
    # Get function details
    row = db.execute_query(
        'SELECT f.*, s.content FROM functions f JOIN source_files s ON f.file_id = s.id WHERE f.id = ?',
        (function_id,)
    )
    
    if not row:
        logger.warning(f"Function {function_id} not found")
        return None, processed
    
    func = dict(row[0])
    
    # Check if summary already exists (skip unless `force` is True)
    if not force and func.get('ai_summary') and func['ai_summary'].strip() and not func['ai_summary'].startswith('⚠️'):
        logger.debug(f"Function {function_id} ({func['function_name']}) already has summary, skipping")
        if task_id:
            processed += 1
            if track_progress:
                progress = int((processed / max(total_deps, 1)) * 100)
                progress_tracker.update(
                    task_id,
                    progress=progress,
                    detail=f"✓ Atlandı (özet var): {func['function_name']}"
                )
            else:
                progress_tracker.update(
                    task_id,
                    detail=f"✓ Atlandı (özet var): {func['function_name']}"
                )
        return func['ai_summary'], processed
    
    # If this is a class, analyze all its methods first, then generate class summary
    if func.get('function_type') == 'class':
        class_summary = _generate_class_summary(func, client, task_id, temperature, top_p, max_tokens, extra_criteria, extra_question)
        if class_summary:
            db.execute_update(
                'UPDATE functions SET ai_summary = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                (class_summary, function_id)
            )
            processed += 1
            if task_id:
                progress_tracker.set_metrics(
                    task_id,
                    total_functions=max(total_deps, 1),
                    completed_functions=processed,
                    active_thread=threading.current_thread().name,
                )
                progress = int((processed / max(total_deps, 1)) * 100)
                progress_tracker.update(
                    task_id,
                    progress=progress,
                    detail=f"✓ Class özet tamamlandı: {func['function_name']}"
                )
            return class_summary, processed
    
    # Get called functions (dependencies)
    called_rows = db.execute_query(
        '''SELECT f2.id, f2.function_name, f2.class_name, f2.ai_summary
           FROM function_calls fc
           JOIN functions f2 ON fc.callee_function_id = f2.id
           WHERE fc.caller_function_id = ?''',
        (function_id,)
    )
    
    # Recursively generate summaries for dependencies that don't have summaries yet
    dependency_summaries = []
    for dep_row in called_rows:
        dep = dict(dep_row)
        dep_id = dep['id']
        dep_name = dep['function_name']
        dep_class = dep.get('class_name')
        dep_summary = dep.get('ai_summary')
        
        qualified_name = f"{dep_class}.{dep_name}" if dep_class else dep_name
        
        # If dependency doesn't have summary, generate it recursively
        if not dep_summary or not dep_summary.strip() or dep_summary.startswith('⚠️') or dep_summary.startswith('Error:'):
            logger.info(f"Dependency {qualified_name} (ID: {dep_id}) has no summary, generating recursively...")
            if task_id:
                progress_tracker.update(
                    task_id,
                    step=f"Alt fonksiyon özeti üretiliyor: {qualified_name}",
                    detail=f"🔄 {qualified_name} (seviye {depth+1})"
                )
            dep_summary, processed = _generate_ai_summary_recursive(
                dep_id,
                client,
                visited,
                depth + 1,
                task_id,
                total_deps,
                processed,
                temperature,
                top_p,
                max_tokens,
                track_progress,
                extra_criteria,
                extra_question
            )
        
        if dep_summary:
            dependency_summaries.append({
                'name': qualified_name,
                'summary': dep_summary
            })
    
    # Prepare function code with context-safe limits
    func_code, code_line_count, code_mode = _prepare_function_code_for_ai(func)
    
    qualified_func_name = f"{func.get('class_name')}.{func['function_name']}" if func.get('class_name') else func['function_name']
    log_ai_call(
        function_id,
        f"Generating summary for {qualified_func_name}",
        code_lines=code_line_count,
        dependencies=len(dependency_summaries),
        code_mode=code_mode
    )
    
    if task_id:
        progress_tracker.set_metrics(
            task_id,
            total_functions=max(total_deps, 1),
            completed_functions=processed,
            active_thread=threading.current_thread().name,
        )
        progress_tracker.update(
            task_id,
            step=f"AI sunucusuna gönderiliyor: {qualified_func_name}",
            detail=(
                f"🤖 AI özeti üretiliyor: {qualified_func_name} "
                f"({len(dependency_summaries)} bağımlılık, kod modu: {code_mode})"
            )
        )
    
    # Generate AI summary with dependency context
    summary = client.analyze_function(func_code, func['signature'], dependency_summaries, 
                                     temperature=temperature, top_p=top_p, max_tokens=max_tokens,
                                     extra_criteria=extra_criteria, extra_question=extra_question)
    _accumulate_ai_metrics(task_id, getattr(client, 'last_call_stats', None))
    log_ai_call(function_id, "AI summary received", summary_length=len(summary))
    
    if _is_ai_error_response(summary):
        logger.warning(
            f"AI summary not saved for function {function_id} ({qualified_func_name}) due to AI error response: {summary[:120]}"
        )
        processed += 1
        if task_id:
            progress_tracker.set_metrics(
                task_id,
                total_functions=max(total_deps, 1),
                completed_functions=processed,
                active_thread=threading.current_thread().name,
            )
            if track_progress:
                progress = int((processed / max(total_deps, 1)) * 100)
                progress_tracker.update(
                    task_id,
                    progress=progress,
                    detail=f"⚠️ Hata alındı, kaydedilmedi: {qualified_func_name}"
                )
            else:
                progress_tracker.update(
                    task_id,
                    detail=f"⚠️ Hata alındı, kaydedilmedi: {qualified_func_name}"
                )
        return None, processed

    # Save only valid summaries
    db.execute_update(
        'UPDATE functions SET ai_summary = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (summary, function_id)
    )
    
    processed += 1
    if task_id:
        progress_tracker.set_metrics(
            task_id,
            total_functions=max(total_deps, 1),
            completed_functions=processed,
            active_thread=threading.current_thread().name,
        )
        if track_progress:
            progress = int((processed / max(total_deps, 1)) * 100)
            progress_tracker.update(
                task_id,
                progress=progress,
                detail=f"✓ Tamamlandı: {qualified_func_name} ({len(summary)} karakter)"
            )
        else:
            progress_tracker.update(
                task_id,
                detail=f"✓ Tamamlandı: {qualified_func_name} ({len(summary)} karakter)"
            )
    
    logger.info(f"AI summary generated and saved for function {function_id} ({qualified_func_name})")
    return summary, processed


def _generate_class_summary(class_func, client, task_id, temperature, top_p, max_tokens, extra_criteria, extra_question):
    """Generate AI summary for a class by analyzing all its methods first, then summarizing the class behavior.
    
    Args:
        class_func: Class function record from database
        client: LocalAIClient instance
        task_id: Optional task ID for progress tracking
        temperature: Model temperature
        top_p: Top-p sampling
        max_tokens: Max tokens in response
        extra_criteria: Extra analysis criteria
        extra_question: Extra question to ask AI
    
    Returns:
        str: Generated class summary
    """
    class_id = class_func['id']
    class_name = class_func['function_name']
    file_id = class_func['file_id']
    project_id = class_func['project_id']
    
    logger.info(f"Generating class summary for {class_name} (ID: {class_id})")
    
    if task_id:
        progress_tracker.update(
            task_id,
            step=f"Class analizi başlatılıyor: {class_name}",
            detail=f"🔄 {class_name} class'ının tüm metotları analiz ediliyor"
        )
    
    # Get all methods in this class
    methods_query = db.execute_query(
        '''SELECT f.id, f.function_name, f.signature, f.start_line, f.end_line, s.content
           FROM functions f
           JOIN source_files s ON f.file_id = s.id
           WHERE f.project_id = ? AND f.file_id = ? AND f.class_name = ?
             AND f.function_type IN ('function', 'method')
           ORDER BY f.start_line''',
        (project_id, file_id, class_name)
    )
    
    methods = [dict(row) for row in methods_query]

    # Class body (fields, constants, nested types) is used both as context and as
    # the sole input when the class has no methods of its own.
    class_code = class_func.get('content', '')
    lines = class_code.split('\n') if class_code else []
    start = max(0, class_func.get('start_line', 1) - 1)
    end = min(len(lines), class_func.get('end_line', len(lines)))
    class_code_snippet = '\n'.join(lines[start:end]) if lines else ''

    if not methods:
        logger.info(f"No methods found for class {class_name}, summarizing class body")
        if not class_code_snippet.strip():
            return f"⚠️ Class {class_name} için metot bulunamadı."

        body_context = f"""Class Name: {class_name}
Class Code:
{class_code_snippet[:4000]}

Bu class'ın kendine ait metodu yok. Alanları, sabitleri ve iç içe tipleri üzerinden bu class'ın neyi temsil ettiğini ve ne işe yaradığını özetle."""

        body_summary = client.analyze_function(
            body_context,
            f"class {class_name}",
            [],
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
            extra_criteria=extra_criteria,
            extra_question=extra_question
        )

        if task_id:
            progress_tracker.update(
                task_id,
                step=f"Class özet tamamlandı: {class_name}",
                detail=f"✓ {class_name} class'ı gövdesi üzerinden analiz edildi"
            )

        if body_summary and not _is_ai_error_response(body_summary):
            return body_summary

        return f"⚠️ Class {class_name} için özet oluşturulamadı."
    
    # First, analyze all methods (generate summaries for each)
    method_summaries = []
    for method in methods:
        method_id = method['id']
        method_name = method['function_name']
        
        # Check if method already has summary
        method_row = db.execute_query(
            'SELECT ai_summary FROM functions WHERE id = ?',
            (method_id,)
        )
        existing_summary = method_row[0]['ai_summary'] if method_row else None
        
        if existing_summary and existing_summary.strip() and not existing_summary.startswith('⚠️'):
            # Use existing summary
            method_summaries.append({
                'name': method_name,
                'summary': existing_summary
            })
            logger.debug(f"Using existing summary for method {method_name}")
        else:
            # Generate summary for this method
            method_code = method.get('content', '')
            if method_code:
                lines = method_code.split('\n')
                start = max(0, method.get('start_line', 1) - 1)
                end = min(len(lines), method.get('end_line', len(lines)))
                method_code = '\n'.join(lines[start:end])
            
            # Generate method summary
            method_summary = client.analyze_function(
                method_code,
                method.get('signature', ''),
                [],
                temperature=temperature,
                top_p=top_p,
                max_tokens=max_tokens,
                extra_criteria=extra_criteria,
                extra_question=extra_question
            )
            
            if method_summary and not _is_ai_error_response(method_summary):
                db.execute_update(
                    'UPDATE functions SET ai_summary = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                    (method_summary, method_id)
                )
                method_summaries.append({
                    'name': method_name,
                    'summary': method_summary
                })
                logger.info(f"Generated summary for method {method_name}")
            else:
                method_summaries.append({
                    'name': method_name,
                    'summary': '⚠️ Metot özeti oluşturulamadı'
                })
    
    # Now generate class summary based on all method summaries
    # Build method list for class context
    method_list = '\n'.join([
        f"- {m['name']}: {m['summary'][:200]}..." if len(m['summary']) > 200 else f"- {m['name']}: {m['summary']}"
        for m in method_summaries
    ])
    
    class_context = f"""Class Name: {class_name}
Class Code Preview:
{class_code_snippet[:500] if class_code_snippet else 'No code available'}

Methods in this class:
{method_list}

Based on the method summaries above, provide a brief summary of what this class does, its main purpose, and how the methods work together."""

    class_summary = client.analyze_function(
        class_context,
        f"class {class_name}",
        [],
        temperature=temperature,
        top_p=top_p,
        max_tokens=max_tokens,
        extra_criteria=extra_criteria,
        extra_question=extra_question
    )
    
    if task_id:
        progress_tracker.update(
            task_id,
            step=f"Class özet tamamlandı: {class_name}",
            detail=f"✓ {class_name} class'ı analiz edildi ({len(method_summaries)} metot)"
        )
    
    if class_summary and not _is_ai_error_response(class_summary):
        return class_summary
    
    return f"⚠️ Class {class_name} için özet oluşturulamadı."


@bp.route('/function/<int:function_id>/ai-summary', methods=['POST'])
@login_required
def get_ai_summary(function_id):
    """Get AI summary for function (with recursive dependency summary generation)"""
    task_id = request.args.get('task_id')
    
    try:
        logger.info(f"Requesting AI summary for function {function_id}")
        
        if task_id:
            progress_tracker.start_task(task_id, total_steps=100)
            progress_tracker.update(
                task_id,
                progress=5,
                step='Bağlantı kontrol ediliyor...',
                detail='AI sunucu bağlantısı test ediliyor'
            )
        
        # Check provider connection first
        user = get_user_from_session()
        client = LocalAIClient(user_id=user['id'] if user else None)
        connection_status = client.test_connection()
        
        if connection_status['status'] != 'connected':
            # Provider not available - return error immediately without timeout
            summary = (
                f"⚠️ AI Analiz Hatası: {connection_status['message']}\n\n"
                f"AI sunucusuna erişilemiyor. Lütfen sağlayıcıyı kontrol edin ({client.api_url})"
            )
            log_ai_call(function_id, "AI provider not connected", error=connection_status['message'])
            
            if task_id:
                progress_tracker.complete(
                    task_id,
                    success=False,
                    message=f"AI bağlantı hatası: {connection_status['message']}"
                )
            
            # Get function name for response
            row = db.execute_query(
                'SELECT function_name FROM functions WHERE id = ?',
                (function_id,)
            )
            func_name = dict(row[0])['function_name'] if row else 'Unknown'
            
            return jsonify({
                'function_id': function_id,
                'function_name': func_name,
                'summary': summary,
                'saved': False
            }), 503
        
        if task_id:
            progress_tracker.update(
                task_id,
                progress=10,
                step='Bağımlılıklar kontrol ediliyor...',
                detail='✓ AI sunucu bağlantısı başarılı'
            )
        
        # Count total dependencies to process
        dep_count_rows = db.execute_query(
            '''SELECT COUNT(DISTINCT fc.callee_function_id) as cnt
               FROM function_calls fc
               WHERE fc.caller_function_id = ?''',
            (function_id,)
        )
        total_deps = dict(dep_count_rows[0])['cnt'] + 1 if dep_count_rows else 1  # +1 for main function
        
        if task_id:
            progress_tracker.update(
                task_id,
                progress=15,
                step='AI özeti üretiliyor...',
                detail=f'Toplam {total_deps} fonksiyon özetlenecek'
            )
            progress_tracker.set_metrics(
                task_id,
                total_functions=max(total_deps, 1),
                completed_functions=0,
                active_thread=threading.current_thread().name,
            )
        
        settings = _load_ai_runtime_settings()
        temperature = settings['temperature']
        top_p = settings['top_p']
        max_tokens = settings['summary_max_tokens']
        payload = request.get_json(silent=True) or {}
        extra_criteria = (payload.get('extra_criteria') or '').strip()
        extra_question = (payload.get('extra_question') or '').strip()
        
        # Generate summary recursively (will handle dependencies automatically)
        force = bool(payload.get('force'))
        summary, _ = _generate_ai_summary_recursive(function_id, client, task_id=task_id, total_deps=total_deps,
                               temperature=temperature, top_p=top_p, max_tokens=max_tokens,
                       extra_criteria=extra_criteria, extra_question=extra_question, force=force)
        
        if not summary:
            # Distinguish missing function from failed AI generation
            row = db.execute_query(
                'SELECT function_name FROM functions WHERE id = ?',
                (function_id,)
            )
            if not row:
                if task_id:
                    progress_tracker.complete(task_id, success=False, message='Fonksiyon bulunamadı')
                return jsonify({'error': 'Function not found'}), 404

            if task_id:
                progress_tracker.complete(task_id, success=False, message='AI yanıtı geçersiz olduğu için kaydedilmedi')
            return jsonify({'error': 'AI response was invalid and not saved'}), 502
        
        # Get function name for response
        row = db.execute_query(
            'SELECT function_name FROM functions WHERE id = ?',
            (function_id,)
        )
        func_name = dict(row[0])['function_name'] if row else 'Unknown'
        
        if task_id:
            progress_tracker.complete(
                task_id,
                success=True,
                message=f'AI özeti başarıyla oluşturuldu: {func_name}'
            )
        
        log_audit(user, 'ai_summary_generated', 'function', function_id, details=func_name, request=request)
        return jsonify({
            'function_id': function_id,
            'function_name': func_name,
            'summary': summary
        }), 200
    
    except TaskCancelled:
        progress_tracker.complete(task_id, success=False, message='İptal edildi')
        return jsonify({'error': 'İptal edildi', 'cancelled': True, 'task_id': task_id}), 200

    except Exception as e:
        log_error(f"get_ai_summary (function: {function_id})", e)
        if task_id:
            progress_tracker.complete(task_id, success=False, message=f'Hata: {str(e)}')
        return jsonify({'error': str(e)}), 500

def _fetch_missing_summary_functions(project_id):
    """Özeti eksik/hatalı fonksiyonları döndürür."""
    rows = db.execute_query(
        '''
            SELECT id, function_name, class_name
            FROM functions 
            WHERE project_id = ? 
            AND (ai_summary IS NULL OR ai_summary = '' OR ai_summary LIKE '⚠️%' OR ai_summary LIKE 'Error:%')
            ORDER BY id
        ''',
        (project_id,)
    )
    return [dict(row) for row in rows]


def _bulk_generate_worker(project_id, task_id, user_id, temperature, top_p, max_tokens,
                          summary_max_tokens=None, extra_criteria=None, extra_question=None):
    """Background worker for generating AI summaries for all missing functions.

    Özetler ``AI_SUMMARY_WORKERS`` kadar thread ile paralel üretilir. Her thread
    kendi ``LocalAIClient`` örneğini kullanır (thread-local); aynı fonksiyonun
    iki kez üretilmesi claim mekanizmasıyla engellenir. Havuz bittikten sonra
    hâlâ eksik kalan fonksiyonlar için tek bir süpürme turu daha çalıştırılır.
    """
    try:
        missing_funcs = _fetch_missing_summary_functions(project_id)
        total_missing = len(missing_funcs)
        if total_missing == 0:
            progress_tracker.complete(task_id, success=True, message='Tüm fonksiyonların AI özeti zaten mevcut.')
            return

        progress_tracker.set_metrics(
            task_id,
            total_functions=total_missing,
            completed_functions=0,
            active_thread=threading.current_thread().name,
        )

        logger.info(
            f"Starting bulk AI generation for project {project_id} - {total_missing} functions "
            f"need summaries ({AI_SUMMARY_WORKERS} workers)."
        )

        summary_tokens = summary_max_tokens or max_tokens
        state = {'processed': 0, 'saved': 0}
        state_lock = threading.Lock()
        thread_local = threading.local()

        def _thread_client():
            client = getattr(thread_local, 'client', None)
            if client is None:
                client = LocalAIClient(user_id=user_id)
                thread_local.client = client
            return client

        def _process(func):
            if progress_tracker.is_cancelled(task_id):
                return None
            func_id = func['id']
            func_name = func['function_name']
            class_name = func.get('class_name')
            qualified_name = f"{class_name}.{func_name}" if class_name else func_name

            summary, _ = _generate_ai_summary_recursive(
                function_id=func_id,
                client=_thread_client(),
                task_id=task_id,
                total_deps=total_missing,
                processed=0,
                temperature=temperature,
                top_p=top_p,
                max_tokens=summary_tokens,
                track_progress=False,
                extra_criteria=extra_criteria,
                extra_question=extra_question,
            )

            with state_lock:
                state['processed'] += 1
                if summary and not _is_ai_error_response(summary):
                    state['saved'] += 1
                done = state['processed']
                saved = state['saved']

            progress_tracker.set_metrics(
                task_id,
                total_functions=total_missing,
                completed_functions=done,
                active_thread=threading.current_thread().name,
            )
            progress_tracker.update(
                task_id,
                progress=min(99, int((done / total_missing) * 100)),
                step=f"Bulk Analiz: {done}/{total_missing}",
                detail=f"✓ Tamamlandı: {qualified_name} ({saved} özet kaydedildi)"
            )
            return summary

        workers = max(1, min(AI_SUMMARY_WORKERS, total_missing))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f'BulkAI-{project_id}') as pool:
            list(pool.map(_process, missing_funcs))

        if progress_tracker.is_cancelled(task_id):
            progress_tracker.complete(task_id, success=False, message='İptal edildi')
            logger.info(f"Bulk AI generation cancelled for project {project_id}.")
            return

        # İkinci süpürme: paralel çalışmada claim nedeniyle atlanan veya hata
        # alan fonksiyonlar sırayla değil, aynı havuzla tekrar denenir.
        remaining = _fetch_missing_summary_functions(project_id)
        if remaining and not progress_tracker.is_cancelled(task_id):
            logger.info(
                f"Bulk AI generation sweep 2 for project {project_id} - "
                f"{len(remaining)} functions still missing summaries."
            )
            sweep_workers = max(1, min(AI_SUMMARY_WORKERS, len(remaining)))
            with ThreadPoolExecutor(max_workers=sweep_workers, thread_name_prefix=f'BulkAI2-{project_id}') as pool:
                list(pool.map(_process, remaining))

        progress_tracker.complete(
            task_id,
            success=True,
            message=(
                f'Toplu özetleme tamamlandı. {state["processed"]} fonksiyon işlendi, '
                f'{state["saved"]} özet kaydedildi.'
            )
        )
        logger.info(
            f"Bulk AI generation completed for project {project_id}: "
            f"{state['processed']} processed, {state['saved']} saved."
        )

    except TaskCancelled:
        progress_tracker.complete(task_id, success=False, message='İptal edildi')
        logger.info(f"Bulk AI generation cancelled for project {project_id}.")

    except Exception as e:
        logger.error(f"Error in _bulk_generate_worker for project {project_id}: {e}")
        progress_tracker.complete(task_id, success=False, message=f'Toplu işlem hatası: {str(e)}')


@bp.route('/project/<int:project_id>/bulk-ai-summary', methods=['POST'])
@check_project_access('write')
def bulk_generate_ai_summaries(project_id):
    """Start a background task to generate AI summaries for all missing functions in a project."""
    task_id = request.args.get('task_id')
    
    if not task_id:
        return jsonify({'error': 'task_id is required'}), 400

    try:
        progress_tracker.start_task(task_id, total_steps=100)
        progress_tracker.update(
            task_id,
            progress=5,
            step='Bağlantı kontrol ediliyor...',
            detail='AI sunucu bağlantısı test ediliyor'
        )
        
        user = get_user_from_session()
        client = LocalAIClient(user_id=user['id'] if user else None)
        connection_status = client.test_connection()
        
        if connection_status['status'] != 'connected':
            progress_tracker.complete(
                task_id,
                success=False,
                message=f"AI bağlantı hatası: {connection_status['message']}"
            )
            return jsonify({'error': 'AI provider is not connected'}), 503

        settings = _load_ai_runtime_settings()
        payload = request.get_json(silent=True) or {}
        extra_criteria = (payload.get('extra_criteria') or '').strip()
        extra_question = (payload.get('extra_question') or '').strip()
        
        # Start the background thread
        thread = threading.Thread(
            target=_bulk_generate_worker,
            args=(
                project_id, task_id, user['id'] if user else None,
                settings['temperature'], settings['top_p'], settings['max_tokens'],
                settings['summary_max_tokens'], extra_criteria, extra_question,
            ),
            daemon=True,
            name=f"BulkAI_{project_id}_{uuid.uuid4().hex[:6]}"
        )
        thread.start()
        
        log_audit(user, 'bulk_ai_summary_started', 'project', project_id, request=request)
        return jsonify({'message': 'Bulk AI generation started in background', 'task_id': task_id}), 202

    except Exception as e:
        log_error(f"bulk_generate_ai_summaries (project: {project_id})", e)
        progress_tracker.complete(task_id, success=False, message=f'Hata: {str(e)}')
        return jsonify({'error': str(e)}), 500

@bp.route('/file/<int:file_id>', methods=['POST'])
@login_required
def analyze_file_missing_functions(file_id):
    """Analyze all missing function summaries in a file"""
    try:
        task_id = request.args.get('task_id')

        # Get all functions in this file without summaries
        func_result = db.execute_query(
            '''SELECT f.id FROM functions f
               WHERE f.file_id = ? AND (
                   f.ai_summary IS NULL OR f.ai_summary = '' OR f.ai_summary LIKE '⚠️%' OR f.ai_summary LIKE 'Error:%'
               )
               ORDER BY f.id''',
            (file_id,)
        )
        
        if not func_result:
            return jsonify({
                'success': True,
                'message': 'Bu dosyanın tüm fonksiyonlarının özeti var',
                'functions_analyzed': 0,
                'task_id': task_id
            }), 200

        total_funcs = len(func_result)
        if task_id:
            progress_tracker.start_task(task_id, total_steps=100)
            progress_tracker.set_metrics(
                task_id,
                total_functions=total_funcs,
                completed_functions=0,
                active_thread=threading.current_thread().name,
            )
            progress_tracker.update(
                task_id,
                progress=5,
                step='Dosya analizi hazırlanıyor...',
                detail=f'Toplam {total_funcs} fonksiyon analiz edilecek'
            )
        
        # Create AI client
        user = get_user_from_session()
        client = LocalAIClient(user_id=user['id'] if user else None)
        connection_status = client.test_connection()
        
        if connection_status['status'] != 'connected':
            if task_id:
                progress_tracker.complete(task_id, success=False, message=f"AI bağlantı hatası: {connection_status['message']}")
            return jsonify({
                'success': False,
                'error': f"AI bağlantı hatası: {connection_status['message']}"
            }), 503
        
        settings = _load_ai_runtime_settings()
        temperature = settings['temperature']
        top_p = settings['top_p']
        max_tokens = settings['summary_max_tokens']
        
        # Analyze each function
        analyzed = 0
        for idx, func_row in enumerate(func_result):
            if task_id:
                progress_tracker.raise_if_cancelled(task_id)
            func_id = func_row[0]

            if task_id:
                progress_tracker.update(
                    task_id,
                    progress=min(95, 10 + int((idx / max(total_funcs, 1)) * 85)),
                    step=f'Fonksiyon analizi ({idx + 1}/{total_funcs})',
                    detail=f'Fonksiyon ID {func_id} analiz ediliyor'
                )
                progress_tracker.set_metrics(
                    task_id,
                    total_functions=total_funcs,
                    completed_functions=analyzed,
                    active_thread=threading.current_thread().name,
                )
            
            # Get total functions to set up progress tracking
            dep_count_rows = db.execute_query(
                '''SELECT COUNT(DISTINCT fc.callee_function_id) as cnt
                   FROM function_calls fc
                   WHERE fc.caller_function_id = ?''',
                (func_id,)
            )
            total_deps = dict(dep_count_rows[0])['cnt'] + 1 if dep_count_rows else 1
            
            # Generate summary
            summary, _ = _generate_ai_summary_recursive(
                func_id, client, 
                task_id=task_id,
                temperature=temperature, 
                top_p=top_p, 
                max_tokens=max_tokens,
                total_deps=total_deps,
                track_progress=False
            )
            
            if summary and not _is_ai_error_response(summary):
                analyzed += 1

            if task_id:
                progress_tracker.set_metrics(
                    task_id,
                    total_functions=total_funcs,
                    completed_functions=analyzed,
                    active_thread=threading.current_thread().name,
                )

        if task_id:
            progress_tracker.complete(task_id, success=True, message=f'Dosya analizi tamamlandı ({analyzed}/{total_funcs})')
        
        return jsonify({
            'success': True,
            'functions_analyzed': analyzed,
            'functions_total': total_funcs,
            'message': f'{analyzed} fonksiyon İncelendi',
            'task_id': task_id
        }), 200
    
    except TaskCancelled:
        progress_tracker.complete(task_id, success=False, message='İptal edildi')
        return jsonify({
            'success': False,
            'cancelled': True,
            'task_id': task_id,
            'message': 'Görev iptal edildi'
        }), 200

    except Exception as e:
        log_error(f"analyze_file_missing_functions (file: {file_id})", e)
        task_id = request.args.get('task_id')
        if task_id:
            progress_tracker.complete(task_id, success=False, message=f'Hata: {str(e)}')
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/errors', methods=['GET'])
@admin_required
def list_error_summaries():
    """List functions whose AI summary starts with Error:"""
    try:
        project_id = request.args.get('project_id')

        query = '''SELECT f.id as function_id, f.function_name, f.class_name, f.ai_summary,
                          f.project_id, p.name as project_name, s.file_path
                   FROM functions f
                   LEFT JOIN projects p ON f.project_id = p.id
                   LEFT JOIN source_files s ON f.file_id = s.id
                   WHERE f.ai_summary LIKE 'Error:%' '''
        params = []

        if project_id:
            query += ' AND f.project_id = ? '
            params.append(project_id)

        query += ' ORDER BY f.project_id, s.file_path, f.id '

        rows = db.execute_query(query, params)
        items = []
        for row in rows:
            item = dict(row)
            class_name = item.get('class_name')
            fn_name = item.get('function_name')
            item['qualified_name'] = f"{class_name}.{fn_name}" if class_name else fn_name
            items.append(item)

        return jsonify({'total': len(items), 'items': items}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/errors/clear', methods=['POST'])
@admin_required
def clear_error_summaries():
    """Clear Error: summaries (set ai_summary to NULL)."""
    try:
        data = request.json or {}
        function_ids = data.get('function_ids')
        project_id = data.get('project_id')

        if function_ids:
            placeholders = ','.join(['?'] * len(function_ids))
            params = list(function_ids)
            query = f"UPDATE functions SET ai_summary = NULL WHERE id IN ({placeholders}) AND ai_summary LIKE 'Error:%'"
            cleared = db.execute_update(query, params)
        elif project_id:
            cleared = db.execute_update(
                "UPDATE functions SET ai_summary = NULL WHERE project_id = ? AND ai_summary LIKE 'Error:%'",
                [project_id]
            )
        else:
            cleared = db.execute_update(
                "UPDATE functions SET ai_summary = NULL WHERE ai_summary LIKE 'Error:%'"
            )

        return jsonify({'success': True, 'cleared': cleared}), 200
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/errors/reanalyze', methods=['POST'])
@admin_required
def reanalyze_error_summaries():
    """Re-analyze functions with Error: summaries recursively (including errored dependencies)."""
    task_id = request.args.get('task_id')
    try:
        data = request.json or {}
        function_ids = data.get('function_ids')
        project_id = data.get('project_id')

        if function_ids:
            placeholders = ','.join(['?'] * len(function_ids))
            rows = db.execute_query(
                f"SELECT id FROM functions WHERE id IN ({placeholders})",
                list(function_ids)
            )
        elif project_id:
            rows = db.execute_query(
                "SELECT id FROM functions WHERE project_id = ? AND ai_summary LIKE 'Error:%' ORDER BY id",
                [project_id]
            )
        else:
            rows = db.execute_query(
                "SELECT id FROM functions WHERE ai_summary LIKE 'Error:%' ORDER BY id"
            )

        targets = [dict(r)['id'] for r in rows]
        total = len(targets)

        if total == 0:
            return jsonify({'success': True, 'message': 'Yeniden analiz gerektiren Error özeti bulunamadı', 'total': 0}), 200

        if task_id:
            progress_tracker.start_task(task_id, total_steps=100)
            progress_tracker.set_metrics(
                task_id,
                total_functions=total,
                completed_functions=0,
                active_thread=threading.current_thread().name,
            )
            progress_tracker.update(task_id, progress=5, step='Error özetleri yeniden analiz ediliyor...', detail=f'{total} fonksiyon işlenecek')

        user = get_user_from_session()
        client = LocalAIClient(user_id=user['id'] if user else None)
        connection_status = client.test_connection()
        if connection_status['status'] != 'connected':
            if task_id:
                progress_tracker.complete(task_id, success=False, message=f"AI bağlantı hatası: {connection_status['message']}")
            return jsonify({'success': False, 'error': connection_status['message']}), 503

        settings = _load_ai_runtime_settings()
        temperature = settings['temperature']
        top_p = settings['top_p']
        max_tokens = settings['summary_max_tokens']

        completed = 0
        success_count = 0
        failed_count = 0

        for idx, function_id in enumerate(targets):
            if task_id:
                progress_tracker.raise_if_cancelled(task_id)
                progress_tracker.update(
                    task_id,
                    progress=min(95, 10 + int((idx / max(total, 1)) * 85)),
                    step=f'Error özeti yeniden analiz ({idx + 1}/{total})',
                    detail=f'Fonksiyon ID {function_id}'
                )

            dep_count_rows = db.execute_query(
                '''SELECT COUNT(DISTINCT fc.callee_function_id) as cnt
                   FROM function_calls fc
                   WHERE fc.caller_function_id = ?''',
                (function_id,)
            )
            total_deps = dict(dep_count_rows[0])['cnt'] + 1 if dep_count_rows else 1

            summary, _ = _generate_ai_summary_recursive(
                function_id,
                client,
                task_id=task_id,
                total_deps=total_deps,
                temperature=temperature,
                top_p=top_p,
                max_tokens=max_tokens,
                track_progress=False
            )

            completed += 1
            if summary and not _is_ai_error_response(summary):
                success_count += 1
            else:
                failed_count += 1

            if task_id:
                progress_tracker.set_metrics(
                    task_id,
                    total_functions=total,
                    completed_functions=completed,
                    active_thread=threading.current_thread().name,
                )

        if task_id:
            progress_tracker.complete(
                task_id,
                success=True,
                message=f'Reanalyze tamamlandı ({success_count}/{total})'
            )

        return jsonify({
            'success': True,
            'total': total,
            'reanalyzed': success_count,
            'failed': failed_count,
            'task_id': task_id,
            'message': f'{success_count} fonksiyon başarıyla yeniden analiz edildi'
        }), 200
    except TaskCancelled:
        progress_tracker.complete(task_id, success=False, message='İptal edildi')
        return jsonify({
            'success': False,
            'cancelled': True,
            'task_id': task_id,
            'message': 'Görev iptal edildi'
        }), 200
    except Exception as e:
        if task_id:
            progress_tracker.complete(task_id, success=False, message=f'Hata: {str(e)}')
        return jsonify({'success': False, 'error': str(e)}), 500

@bp.route('/functions/source', methods=['POST'])
@login_required
def get_functions_source():
    """Return full source code for the given function ids (Markdown export).

    GELIS31: Sohbet Markdown çıktısında kaynak fonksiyonların tam gövdesini
    gösterebilmek için toplu kaynak kodu döndürür.
    """
    data = request.get_json(silent=True) or {}
    raw_ids = data.get('ids') or []
    try:
        ids = [int(i) for i in raw_ids][:200]
    except (TypeError, ValueError):
        return jsonify({'error': 'Geçersiz id listesi'}), 400

    if not ids:
        return jsonify({'functions': []}), 200

    try:
        placeholders = ','.join('?' * len(ids))
        rows = db.execute_query(
            f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                       f.signature, f.start_line, f.end_line,
                       sf.file_name, sf.language, sf.content
                FROM functions f
                LEFT JOIN source_files sf ON f.file_id = sf.id
                WHERE f.id IN ({placeholders})''',
            ids
        )

        result = []
        for row in rows:
            item = dict(row)
            content = item.pop('content', None) or ''
            start_line = item.pop('start_line', None)
            end_line = item.pop('end_line', None)

            source_code = ''
            if content and start_line and end_line:
                lines = content.split('\n')
                start = max(0, int(start_line) - 1)
                end = min(len(lines), int(end_line))
                source_code = '\n'.join(lines[start:end])

            qualified = item['function_name']
            if item.get('class_name'):
                qualified = f"{item['class_name']}.{qualified}"
            if item.get('package_name'):
                qualified = f"{item['package_name']}.{qualified}"

            result.append({
                'id': item['id'],
                'name': qualified,
                'file': item.get('file_name') or '',
                'language': item.get('language') or '',
                'signature': item.get('signature') or '',
                'source_code': source_code,
            })

        return jsonify({'functions': result}), 200
    except Exception as e:
        logger.error(f"Function source export failed: {e}")
        return jsonify({'error': str(e)}), 500


@bp.route('/function/<int:function_id>', methods=['GET'])
@login_required
def get_function_details(function_id):
    """Get single function details including source code"""
    try:
        row = db.execute_query(
            '''SELECT f.id, f.function_name, f.function_type, f.signature, f.parameters, 
                      f.return_type, f.ai_summary, f.start_line, f.end_line, s.content, 
                      f.class_name
               FROM functions f 
               LEFT JOIN source_files s ON f.file_id = s.id 
               WHERE f.id = ?''',
            (function_id,)
        )
        
        if not row:
            return jsonify({'error': 'Function not found'}), 404
        
        func = dict(row[0])
        
        # Extract the exact function code block
        if func.get('content') and func.get('start_line') and func.get('end_line'):
            lines = func['content'].split('\n')
            start = max(0, func['start_line'] - 1)
            end = min(len(lines), func['end_line'])
            func['source_code'] = '\n'.join(lines[start:end])
        else:
            func['source_code'] = 'Kaynak kod bulunamadı veya ayrıştırılamadı.'
            
        # Don't send the entire file content back
        func.pop('content', None)

        # Extract DB table/SP usage from source code (e.g. .from("table"), storedProcedure("SP"), insert(..., obj))
        try:
            import re
            src = func.get('source_code', '') or ''

            tables = set()
            for m in re.finditer(r"\.from\(\s*['\"]([^'\"]+)['\"]\s*\)", src):
                tables.add(m.group(1))

            procs = set()
            for m in re.finditer(r"DALDB\.storedProcedure\(\s*['\"]([^'\"]+)['\"]\s*\)", src):
                procs.add(m.group(1))

            dalmap_classes = set()
            for m in re.finditer(r"DALDB\.persistenceBroker\(\)\.insert\(\s*[^,]+,\s*([A-Za-z_][A-Za-z0-9_]*)", src):
                dalmap_classes.add(m.group(1))

            func['used_db_tables'] = sorted(tables)
            func['used_stored_procedures'] = sorted(procs)
            func['used_dalmap_classes'] = sorted(dalmap_classes)
        except Exception:
            func['used_db_tables'] = []
            func['used_stored_procedures'] = []
            func['used_dalmap_classes'] = []
        
        # Parse parameters from JSON string
        if func['parameters']:
            try:
                func['parameters'] = json.loads(func['parameters'])
            except:
                func['parameters'] = func['parameters'].split(',')
        
        # Build qualified name for display
        qualified_name = func['function_name']
        if func.get('class_name'):
            qualified_name = f"{func['class_name']}.{func['function_name']}"
        func['qualified_name'] = qualified_name

        # Add call graph neighbors with qualified names
        called_rows = db.execute_query(
            '''SELECT f2.id, f2.function_name, f2.class_name
               FROM function_calls fc
               JOIN functions f2 ON fc.callee_function_id = f2.id
               WHERE fc.caller_function_id = ?''',
            (function_id,)
        )
        caller_rows = db.execute_query(
            '''SELECT f1.id, f1.function_name, f1.class_name
               FROM function_calls fc
               JOIN functions f1 ON fc.caller_function_id = f1.id
               WHERE fc.callee_function_id = ?''',
            (function_id,)
        )
        
        # Format with qualified names
        func['called_functions'] = [
            {
                'id': dict(row)['id'],
                'function_name': dict(row)['function_name'],
                'class_name': dict(row).get('class_name'),
                'qualified_name': f"{dict(row)['class_name']}.{dict(row)['function_name']}" 
                                if dict(row).get('class_name') 
                                else dict(row)['function_name']
            }
            for row in called_rows
        ]
        func['called_by_functions'] = [
            {
                'id': dict(row)['id'],
                'function_name': dict(row)['function_name'],
                'class_name': dict(row).get('class_name'),
                'qualified_name': f"{dict(row)['class_name']}.{dict(row)['function_name']}" 
                                if dict(row).get('class_name') 
                                else dict(row)['function_name']
            }
            for row in caller_rows
        ]
        
        return jsonify(func), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/function/<int:function_id>/summary', methods=['PUT'])
@check_permission('modify_summaries')
def update_function_summary(function_id):
    """Manually update function summary"""
    try:
        data = request.json
        if not data or 'summary' not in data:
            return jsonify({'error': 'No summary provided'}), 400
            
        summary = data['summary']
        
        db.execute_update(
            'UPDATE functions SET ai_summary = ? WHERE id = ?',
            (summary, function_id)
        )
        
        return jsonify({
            'message': 'Summary updated successfully',
            'function_id': function_id
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/project/<int:project_id>/functions', methods=['GET'])
@check_project_access('read')
def get_project_functions(project_id):
    """Get all functions in project"""
    try:
        rows = db.execute_query(
            '''SELECT f.id, f.project_id, f.file_id, f.function_name, f.function_type,
                      f.start_line, f.end_line, f.signature, f.ai_summary,
                      f.class_name, f.package_name, s.file_path, s.content,
                      f.is_external, f.external_source, f.external_kind, f.summary_pending
               FROM functions f 
               LEFT JOIN source_files s ON f.file_id = s.id 
               WHERE f.project_id = ?''',
            (project_id,)
        )
        functions = []
        for row in rows:
            func_dict = dict(row)
            # Mark whether the underlying source file contains a @Service annotation
            src_content = func_dict.get('content') or ''
            func_dict['is_service_file'] = True if '@Service' in src_content else False
            # Add qualified name for disambiguation
            class_name = func_dict.get('class_name')
            func_name = func_dict['function_name']
            qualified_name = f"{class_name}.{func_name}" if class_name else func_name
            func_dict['qualified_name'] = qualified_name
            functions.append(func_dict)

        # Build caller/callee maps for function tab
        dep_rows = db.execute_query(
            '''SELECT fc.caller_function_id, fc.callee_function_id, fc.call_type,
                      caller.function_name AS caller_name,
                      callee.function_name AS callee_name,
                      caller.class_name AS caller_class,
                      callee.class_name AS callee_class
               FROM function_calls fc
               JOIN functions caller ON caller.id = fc.caller_function_id
               JOIN functions callee ON callee.id = fc.callee_function_id
               WHERE fc.project_id = ?''',
            (project_id,)
        )

        called_map = {}
        caller_map = {}
        for dep in dep_rows:
            caller_id = dep['caller_function_id']
            callee_id = dep['callee_function_id']
            callee_name = dep['callee_name']
            caller_name = dep['caller_name']
            callee_class = dep['callee_class']
            caller_class = dep['caller_class']
            
            # Build qualified names
            callee_qualified = f"{callee_class}.{callee_name}" if callee_class else callee_name
            caller_qualified = f"{caller_class}.{caller_name}" if caller_class else caller_name
            
            called_map.setdefault(caller_id, []).append({
                'id': callee_id,
                'function_name': callee_name,
                'class_name': callee_class,
                'qualified_name': callee_qualified,
                'call_type': dep['call_type']
            })
            caller_map.setdefault(callee_id, []).append({
                'id': caller_id,
                'function_name': caller_name,
                'class_name': caller_class,
                'qualified_name': caller_qualified
            })

        for func in functions:
            func_id = func['id']
            func['called_functions'] = called_map.get(func_id, [])
            func['called_by_functions'] = caller_map.get(func_id, [])

        # Estimate per-item AI input token cost for UI visibility.
        func_by_id = {f['id']: f for f in functions}
        for func in functions:
            dep_summaries = []
            for dep in func.get('called_functions', []):
                dep_func = func_by_id.get(dep.get('id'))
                if not dep_func:
                    continue
                dep_summary = (dep_func.get('ai_summary') or '').strip()
                if not dep_summary or dep_summary.startswith('⚠️') or dep_summary.startswith('Error:'):
                    continue
                dep_summaries.append({
                    'name': dep.get('qualified_name') or dep.get('function_name') or 'Unknown',
                    'summary': dep_summary
                })

            est_tokens, code_mode = _estimate_ai_input_tokens(func, dep_summaries)
            func['ai_estimated_input_tokens'] = est_tokens
            func['ai_code_mode'] = code_mode

            # Do not send full source content to the client.
            if 'content' in func:
                del func['content']

        return jsonify(functions), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/dependencies/<int:project_id>', methods=['GET'])
@check_project_access('read')
def get_dependencies(project_id):
    """Get function call dependencies"""
    try:
        rows = db.execute_query(
            '''SELECT fc.id, f1.function_name as caller, f2.function_name as callee
            FROM function_calls fc
            JOIN functions f1 ON fc.caller_function_id = f1.id
            JOIN functions f2 ON fc.callee_function_id = f2.id
            WHERE fc.project_id = ?''',
            (project_id,)
        )
        dependencies = [dict(row) for row in rows]
        return jsonify(dependencies), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/project/<int:project_id>/external-settings', methods=['GET'])
@check_project_access('read')
def get_external_settings(project_id):
    """GELIS29: proje bazlı harici analiz ayarlarını döndür."""
    try:
        rows = db.execute_query(
            '''SELECT external_analysis_enabled, external_max_functions
               FROM projects WHERE id = ?''',
            (project_id,),
        )
        if not rows:
            return jsonify({'error': 'Proje bulunamadı'}), 404
        row = dict(rows[0])
        return jsonify({
            'enabled': bool(row.get('external_analysis_enabled', 1)),
            'max_functions': row.get('external_max_functions') or MAX_EXTERNAL_FUNCTIONS,
            'hard_limit': MAX_EXTERNAL_FUNCTIONS,
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/project/<int:project_id>/external-settings', methods=['PUT'])
@check_project_access('write')
def update_external_settings(project_id):
    """GELIS29: harici analiz ayarlarını güncelle."""
    try:
        data = request.json or {}
        enabled = 1 if data.get('enabled', True) else 0
        try:
            max_functions = int(data.get('max_functions', MAX_EXTERNAL_FUNCTIONS))
        except (TypeError, ValueError):
            return jsonify({'error': 'Geçersiz limit değeri'}), 400
        max_functions = max(0, min(max_functions, MAX_EXTERNAL_FUNCTIONS))
        db.execute_update(
            '''UPDATE projects
               SET external_analysis_enabled = ?, external_max_functions = ?
               WHERE id = ?''',
            (enabled, max_functions, project_id),
        )
        return jsonify({
            'message': 'Ayarlar güncellendi',
            'enabled': bool(enabled),
            'max_functions': max_functions,
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/global-ai-stats', methods=['GET'])
@login_required
def get_global_ai_stats():
    """Get global AI statistics across all tasks"""
    try:
        stats = progress_tracker.get_global_ai_stats()
        return jsonify(stats), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/active-tasks', methods=['GET'])
@login_required
def get_active_tasks():
    """Get list of all active/running tasks"""
    try:
        tasks = progress_tracker.get_all_progress()
        active_tasks = []
        for task_id, task_data in tasks.items():
            if task_data.get('status') == 'started':
                active_tasks.append({
                    'task_id': task_id,
                    'progress': task_data.get('progress', 0),
                    'current_step': task_data.get('current_step', ''),
                    'details': task_data.get('details', []),
                    'metrics': task_data.get('metrics', {}),
                    'started_at': task_data.get('started_at', ''),
                    'updated_at': task_data.get('updated_at', '')
                })
        return jsonify({'total': len(active_tasks), 'tasks': active_tasks}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/recent-files', methods=['GET'])
@login_required
def get_recent_ai_files():
    """Get list of recently analyzed files"""
    try:
        limit = request.args.get('limit', 20, type=int)
        
        # Get files with AI summaries, ordered by most recent
        result = db.execute_query('''
            SELECT f.id, f.function_name, f.class_name, f.ai_summary, 
                   sf.file_name, p.name as project_name,
                   LENGTH(f.ai_summary) as summary_length,
                   COALESCE(f.updated_at, f.created_at) as analyzed_at
            FROM functions f
            JOIN source_files sf ON f.file_id = sf.id
            JOIN projects p ON sf.project_id = p.id
            WHERE f.ai_summary IS NOT NULL AND f.ai_summary != '' 
            AND f.ai_summary NOT LIKE 'Error:%'
            AND f.ai_summary NOT LIKE '⚠️%'
            ORDER BY COALESCE(f.updated_at, f.created_at) DESC, f.id DESC
            LIMIT ?
        ''', (limit,))
        
        files = []
        for row in result:
            files.append({
                'function_id': row[0],
                'function_name': row[1],
                'class_name': row[2],
                'ai_summary': row[3][:200] + '...' if row[3] and len(row[3]) > 200 else row[3],
                'file_name': row[4],
                'project_name': row[5],
                'summary_length': row[6] or 0,
                'analyzed_at': row[7]
            })
        
        return jsonify({'total': len(files), 'files': files}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/task/<task_id>/cancel', methods=['POST'])
@login_required
def cancel_task(task_id):
    """Request cooperative cancellation of a running task.

    The worker thread notices the flag at its next checkpoint and stops;
    this endpoint only records the request (it does not kill the thread).
    """
    try:
        task = progress_tracker.get_progress(task_id)
        if not task:
            return jsonify({'error': 'Task not found'}), 404

        if task.get('status') == 'cancelling':
            return jsonify({
                'message': 'İptal talebi zaten alındı',
                'task_id': task_id,
                'status': 'cancelling',
            }), 200

        if task.get('status') != 'started':
            return jsonify({'error': 'Task is not running'}), 400

        progress_tracker.request_cancel(task_id)
        logger.info(f"Task {task_id} cancellation requested by user")

        return jsonify({
            'message': 'İptal talebi alındı',
            'task_id': task_id,
            'status': 'cancelling',
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ============================================================
# GELIS10: Security scanning
# ============================================================

def _security_client(user_id=None):
    """Build an AI client for security scans; returns None when unavailable."""
    try:
        return LocalAIClient(user_id=user_id)
    except Exception as exc:  # pragma: no cover - config dependent
        logger.warning(f"Security scan AI client unavailable: {exc}")
        return None


@bp.route('/function/<int:function_id>/security-scan', methods=['POST'])
@login_required
def security_scan_function(function_id):
    """Run a security scan for a single function (static + optional AI)."""
    from backend import security_scanner

    payload = request.get_json(silent=True) or {}
    use_ai = bool(payload.get('use_ai', True))

    rows = db.execute_query(
        'SELECT project_id FROM functions WHERE id = ?', (function_id,)
    )
    if not rows:
        return jsonify({'error': 'Fonksiyon bulunamadı'}), 404
    project_id = dict(rows[0])['project_id']

    user = get_user_from_session()
    client = _security_client(user['id'] if user else None) if use_ai else None
    try:
        result = security_scanner.scan_function(
            function_id, use_ai=use_ai and client is not None, client=client
        )
    except Exception as exc:
        logger.error(f"Security scan failed for function {function_id}: {exc}")
        return jsonify({'error': f'Güvenlik taraması başarısız: {exc}'}), 500

    if result is None:
        return jsonify({'error': 'Fonksiyon bulunamadı'}), 404
    result['project_id'] = project_id
    return jsonify(result), 200


@bp.route('/project/<int:project_id>/security-scan', methods=['POST'])
@check_project_access('read')
def security_scan_project(project_id):
    """Run a security scan across all functions of a project."""
    from backend import security_scanner

    payload = request.get_json(silent=True) or {}
    use_ai = bool(payload.get('use_ai', False))
    limit = payload.get('limit')

    user = get_user_from_session()
    client = _security_client(user['id'] if user else None) if use_ai else None
    try:
        result = security_scanner.scan_project(
            project_id,
            use_ai=use_ai and client is not None,
            limit=limit,
            client=client,
        )
    except Exception as exc:
        logger.error(f"Security scan failed for project {project_id}: {exc}")
        return jsonify({'error': f'Güvenlik taraması başarısız: {exc}'}), 500

    log_audit(user, 'security_scan', 'project', project_id, request=request)
    return jsonify(result), 200


@bp.route('/project/<int:project_id>/security-findings', methods=['GET'])
@check_project_access('read')
def security_findings(project_id):
    """List persisted security findings for a project."""
    from backend import security_scanner

    function_id = request.args.get('function_id', type=int)
    severity = request.args.get('severity')
    findings = security_scanner.get_findings(
        project_id, function_id=function_id, severity=severity
    )
    return jsonify({
        'project_id': project_id,
        'count': len(findings),
        'by_severity': security_scanner._count_by_severity(findings),
        'findings': findings,
    }), 200


@bp.route('/project/<int:project_id>/security-findings', methods=['DELETE'])
@check_project_access('write')
def clear_security_findings(project_id):
    """Clear persisted security findings for a project (or one function)."""
    from backend import security_scanner

    function_id = request.args.get('function_id', type=int)
    deleted = security_scanner.clear_findings(project_id, function_id=function_id)
    return jsonify({'deleted': deleted}), 200
