"""GELIS10: Security risk scanner.

Provides static (regex/heuristic) and optional AI-assisted security review for
a single function or a whole project. Findings are persisted in the
``security_findings`` table so the UI can list them later.

The static pass is deterministic and works without an AI provider; the AI pass
adds deeper, context-aware findings and is opt-in (single function by default,
project-wide only when explicitly requested).
"""
import json
import re

from backend.database import db
from backend.logger import logger

SEVERITIES = ('critical', 'high', 'medium', 'low', 'info')
_SEVERITY_RANK = {name: idx for idx, name in enumerate(SEVERITIES)}


def _severity_rank(value):
    return _SEVERITY_RANK.get((value or '').lower(), len(SEVERITIES))


# Each rule: id, category, severity, title, pattern, recommendation.
# Patterns are intentionally conservative to keep false positives low.
STATIC_RULES = [
    {
        'id': 'sql-injection',
        'category': 'injection',
        'severity': 'high',
        'title': 'Olası SQL enjeksiyonu (string birleştirme)',
        'pattern': re.compile(
            r'(?i)\b(?:execute|executemany|query|raw|fromsql|createQuery)\s*\(\s*'
            r'(?:f["\']|[^)\n]*\+|[^)\n]*\.format\s*\(|[^)\n]*%\s*\()'
        ),
        'recommendation': 'Parametreli sorgu / prepared statement kullanın; kullanıcı girdisini doğrudan SQL metnine eklemeyin.',
    },
    {
        'id': 'command-injection',
        'category': 'injection',
        'severity': 'critical',
        'title': 'Olası komut enjeksiyonu',
        'pattern': re.compile(
            r'(?i)\b(?:os\.system|os\.popen|subprocess\.(?:call|run|Popen|check_output)|'
            r'Runtime\.getRuntime\s*\(\s*\)\s*\.exec|child_process\.exec)\s*\('
        ),
        'recommendation': 'Kabuk komutu yerine parametreli API kullanın; kullanıcı girdisini komuta eklemeyin.',
    },
    {
        'id': 'code-execution',
        'category': 'injection',
        'severity': 'high',
        'title': 'Dinamik kod çalıştırma (eval/exec)',
        'pattern': re.compile(r'(?<![\w.])(?:eval|exec)\s*\('),
        'recommendation': 'Dinamik kod çalıştırmaktan kaçının; zorunluysa girdiyi katı biçimde doğrulayın.',
    },
    {
        'id': 'hardcoded-secret',
        'category': 'secrets',
        'severity': 'high',
        'title': 'Kod içinde sabit gizli bilgi (şifre/anahtar/token)',
        'pattern': re.compile(
            r'(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|'
            r'auth[_-]?token|private[_-]?key)\b\s*[:=]\s*["\'][^"\']{4,}["\']'
        ),
        'recommendation': 'Gizli bilgileri ortam değişkeni / güvenli kasada tutun; koda gömmeyin.',
    },
    {
        'id': 'insecure-deserialization',
        'category': 'deserialization',
        'severity': 'high',
        'title': 'Güvensiz deserialization',
        'pattern': re.compile(
            r'(?i)\b(?:pickle\.loads|pickle\.load|yaml\.load\s*\([^,)]*\)|'
            r'ObjectInputStream|readObject\s*\(\s*\))'
        ),
        'recommendation': 'Güvenilmeyen veriyi deserialize etmeyin; güvenli format (JSON) ve şema doğrulaması kullanın.',
    },
    {
        'id': 'weak-crypto',
        'category': 'crypto',
        'severity': 'medium',
        'title': 'Zayıf kriptografik algoritma (MD5/SHA1)',
        'pattern': re.compile(r'(?i)\b(?:md5|sha1)\b'),
        'recommendation': 'SHA-256 veya daha güçlü bir algoritma kullanın; parola için bcrypt/argon2 tercih edin.',
    },
    {
        'id': 'xss-innerhtml',
        'category': 'xss',
        'severity': 'medium',
        'title': 'Olası XSS (innerHTML / document.write)',
        'pattern': re.compile(r'(?i)(?:\.innerHTML\s*=|document\.write\s*\()'),
        'recommendation': 'Kullanıcı verisini HTML olarak yazmayın; textContent veya güvenli şablon kullanın.',
    },
    {
        'id': 'path-traversal',
        'category': 'path-traversal',
        'severity': 'medium',
        'title': 'Olası yol geçişi (path traversal)',
        'pattern': re.compile(r'(?i)\bopen\s*\(\s*[^)\n]*\+'),
        'recommendation': 'Dosya yolunu normalize edin ve izin verilen dizinle sınırlayın.',
    },
    {
        'id': 'tls-verify-disabled',
        'category': 'transport',
        'severity': 'medium',
        'title': 'TLS doğrulaması devre dışı',
        'pattern': re.compile(r'(?i)\bverify\s*=\s*False\b'),
        'recommendation': 'Sertifika doğrulamasını kapatmayın; gerekliyse özel CA tanımlayın.',
    },
    {
        'id': 'debug-enabled',
        'category': 'configuration',
        'severity': 'low',
        'title': 'Hata ayıklama modu açık',
        'pattern': re.compile(r'(?i)\bdebug\s*=\s*True\b'),
        'recommendation': 'Üretimde debug modunu kapatın.',
    },
]


def _line_of(source, index):
    return source.count('\n', 0, index) + 1


def scan_source_static(source, function_name=None):
    """Run the static rule set over a source snippet.

    Returns a list of finding dicts (without DB ids).
    """
    if not source:
        return []
    findings = []
    for rule in STATIC_RULES:
        for match in rule['pattern'].finditer(source):
            line = _line_of(source, match.start())
            snippet = match.group(0).strip()
            if len(snippet) > 160:
                snippet = snippet[:157] + '...'
            findings.append({
                'severity': rule['severity'],
                'category': rule['category'],
                'title': rule['title'],
                'description': f"Eşleşme: {snippet}",
                'line_hint': str(line),
                'recommendation': rule['recommendation'],
                'source': 'static',
                'rule_id': rule['id'],
            })
    return findings


def _extract_json_array(text):
    """Best-effort extraction of a JSON array from an LLM response."""
    if not text:
        return []
    cleaned = text.strip()
    if cleaned.startswith('```'):
        cleaned = re.sub(r'^```[a-zA-Z]*\s*', '', cleaned)
        cleaned = re.sub(r'\s*```$', '', cleaned)
    start = cleaned.find('[')
    end = cleaned.rfind(']')
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        data = json.loads(cleaned[start:end + 1])
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _normalize_ai_findings(raw, function_name=None):
    findings = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        severity = str(item.get('severity', 'medium')).lower()
        if severity not in SEVERITIES:
            severity = 'medium'
        title = str(item.get('title') or item.get('issue') or '').strip()
        if not title:
            continue
        findings.append({
            'severity': severity,
            'category': str(item.get('category') or 'general').strip(),
            'title': title[:300],
            'description': str(item.get('description') or item.get('detail') or '').strip()[:2000],
            'line_hint': str(item.get('line') or item.get('line_hint') or '').strip()[:40],
            'recommendation': str(item.get('recommendation') or item.get('fix') or '').strip()[:2000],
            'source': 'ai',
            'rule_id': None,
        })
    return findings


def scan_source_ai(source, function_name=None, client=None):
    """Ask the configured AI provider for security findings on a snippet."""
    if not source or client is None:
        return []
    prompt = (
        "You are a security code reviewer. Analyze the following code for security "
        "risks (injection, XSS, auth, secrets, crypto, path traversal, unsafe "
        "deserialization, SSRF, etc.).\n"
        "Return ONLY a JSON array. Each item must have keys: "
        "severity (critical|high|medium|low|info), category, title, description, "
        "line (integer or null), recommendation. If there is no risk, return [].\n\n"
        f"Function: {function_name or 'unknown'}\n"
        "Code:\n```\n" + source[:12000] + "\n```\n"
    )
    try:
        response = client.chat(
            [{'role': 'user', 'content': prompt}],
            system_prompt='You are a precise application security reviewer. Output JSON only.',
            max_tokens=1200,
        )
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning(f"Security AI scan failed: {exc}")
        return []
    if not response or str(response).startswith('Error:'):
        return []
    return _normalize_ai_findings(_extract_json_array(response), function_name)


def _dedupe(findings):
    seen = set()
    result = []
    for item in findings:
        key = (item.get('title'), item.get('line_hint'), item.get('category'))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    result.sort(key=lambda f: (_severity_rank(f.get('severity')), f.get('line_hint') or ''))
    return result


def _function_source(row):
    content = row.get('content') if isinstance(row, dict) else row['content']
    start = row.get('start_line') if isinstance(row, dict) else row['start_line']
    end = row.get('end_line') if isinstance(row, dict) else row['end_line']
    if not content:
        return ''
    if start and end:
        lines = content.split('\n')
        return '\n'.join(lines[max(0, start - 1):min(len(lines), end)])
    return content


def _save_findings(project_id, function_id, findings):
    """Replace stored findings for a function (or project when function_id is None)."""
    if function_id is None:
        db.execute_update(
            'DELETE FROM security_findings WHERE project_id = ? AND function_id IS NULL',
            (project_id,),
        )
    else:
        db.execute_update(
            'DELETE FROM security_findings WHERE project_id = ? AND function_id = ?',
            (project_id, function_id),
        )
    for item in findings:
        db.execute_update(
            '''INSERT INTO security_findings
               (project_id, function_id, severity, category, title, description,
                line_hint, recommendation, source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                project_id, function_id, item.get('severity'), item.get('category'),
                item.get('title'), item.get('description'), item.get('line_hint'),
                item.get('recommendation'), item.get('source', 'static'),
            ),
        )


def _row_to_finding(row):
    data = dict(row)
    return {
        'id': data.get('id'),
        'project_id': data.get('project_id'),
        'function_id': data.get('function_id'),
        'severity': data.get('severity'),
        'category': data.get('category'),
        'title': data.get('title'),
        'description': data.get('description'),
        'line_hint': data.get('line_hint'),
        'recommendation': data.get('recommendation'),
        'source': data.get('source'),
        'created_at': data.get('created_at'),
    }


def scan_function(function_id, use_ai=True, client=None):
    """Scan a single function and persist the findings."""
    rows = db.execute_query(
        '''SELECT f.id, f.project_id, f.function_name, f.class_name,
                  f.start_line, f.end_line, s.content
           FROM functions f
           LEFT JOIN source_files s ON f.file_id = s.id
           WHERE f.id = ?''',
        (function_id,),
    )
    if not rows:
        return None
    row = dict(rows[0])
    source = _function_source(row)
    qualified = row['function_name']
    if row.get('class_name'):
        qualified = f"{row['class_name']}.{qualified}"

    findings = scan_source_static(source, qualified)
    if use_ai:
        findings.extend(scan_source_ai(source, qualified, client=client))
    findings = _dedupe(findings)
    _save_findings(row['project_id'], function_id, findings)

    return {
        'function_id': function_id,
        'function_name': qualified,
        'project_id': row['project_id'],
        'findings': findings,
        'count': len(findings),
        'by_severity': _count_by_severity(findings),
    }


def scan_project(project_id, use_ai=False, limit=None, client=None):
    """Scan every function in a project (static by default)."""
    rows = db.execute_query(
        '''SELECT f.id, f.project_id, f.function_name, f.class_name,
                  f.start_line, f.end_line, s.content
           FROM functions f
           LEFT JOIN source_files s ON f.file_id = s.id
           WHERE f.project_id = ?
           ORDER BY f.id''',
        (project_id,),
    )
    if limit:
        rows = rows[:int(limit)]

    all_findings = []
    scanned = 0
    for raw in rows:
        row = dict(raw)
        source = _function_source(row)
        qualified = row['function_name']
        if row.get('class_name'):
            qualified = f"{row['class_name']}.{qualified}"
        findings = scan_source_static(source, qualified)
        if use_ai:
            findings.extend(scan_source_ai(source, qualified, client=client))
        findings = _dedupe(findings)
        _save_findings(project_id, row['id'], findings)
        for item in findings:
            item = dict(item)
            item['function_id'] = row['id']
            item['function_name'] = qualified
            all_findings.append(item)
        scanned += 1

    all_findings.sort(key=lambda f: (_severity_rank(f.get('severity')), f.get('function_name') or ''))
    return {
        'project_id': project_id,
        'scanned_functions': scanned,
        'count': len(all_findings),
        'by_severity': _count_by_severity(all_findings),
        'findings': all_findings,
    }


def _count_by_severity(findings):
    counts = {name: 0 for name in SEVERITIES}
    for item in findings:
        sev = (item.get('severity') or '').lower()
        if sev in counts:
            counts[sev] += 1
    return counts


def get_findings(project_id, function_id=None, severity=None):
    """Read persisted findings for a project (optionally a single function)."""
    query = 'SELECT * FROM security_findings WHERE project_id = ?'
    params = [project_id]
    if function_id is not None:
        query += ' AND function_id = ?'
        params.append(function_id)
    if severity:
        query += ' AND severity = ?'
        params.append(severity)
    query += ' ORDER BY CASE severity ' \
             "WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 " \
             "WHEN 'low' THEN 3 ELSE 4 END, id"
    rows = db.execute_query(query, tuple(params))
    return [_row_to_finding(r) for r in rows]


def clear_findings(project_id, function_id=None):
    if function_id is None:
        return db.execute_update(
            'DELETE FROM security_findings WHERE project_id = ?', (project_id,)
        )
    return db.execute_update(
        'DELETE FROM security_findings WHERE project_id = ? AND function_id = ?',
        (project_id, function_id),
    )
