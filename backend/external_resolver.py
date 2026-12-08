"""Harici (bağımlılık) fonksiyon çözümleyici — GELIS29.

Projeye package/bağımlılık olarak dahil edilmiş fonksiyonları çözer:

1. Yerel DB / cross-project: aynı AIKodAnaliz örneğindeki başka bir projede
   tanımlı fonksiyon (mevcut AI özeti aynen kullanılır).
2. Dosya sistemi: Python ``site-packages``, JS/TS ``node_modules``,
   Java ``-sources.jar`` / ``.java`` kaynakları.
3. Java stub: kaynak yoksa ``paket.Sınıf.metot`` imza düzeyinde.

Yalnızca fiilen çağrılan semboller çözümlenir (lazy); tüm bağımlılık ağacı
indekslenmez. Tüm dosya erişimleri proje kökü ve izinli kaynak dizinleriyle
sınırlıdır.
"""

import ast
import importlib.util
import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

MAX_EXTERNAL_FUNCTIONS = 2000
MAX_EXTERNAL_FILE_BYTES = 1_000_000
MAX_SCAN_FILES = 5000
MAX_SOURCE_SNIPPET_LINES = 80

_SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 'target', 'build', 'dist'}

# DB'de dil kısa kodlarıyla saklanır ('py', 'js', 'ts', ...); çözümleyici
# tam adları bekler. Bu eşleme iki tarafı uyumlu tutar.
_LANGUAGE_ALIASES = {
    'py': 'python',
    'python3': 'python',
    'js': 'javascript',
    'jsx': 'javascript',
    'mjs': 'javascript',
    'cjs': 'javascript',
    'ts': 'typescript',
    'tsx': 'typescript',
    'kt': 'kotlin',
    'kts': 'kotlin',
}


def _normalize_language(language: Optional[str]) -> str:
    """Dil kodunu çözümleyicinin beklediği tam ada çevir."""
    lang = (language or '').strip().lower()
    return _LANGUAGE_ALIASES.get(lang, lang)


@dataclass
class ImportRef:
    """Tek bir import edilen sembol/modül referansı."""

    module: str
    symbol: Optional[str] = None
    kind: str = 'from'  # from | direct | module | js | java | java_static


@dataclass
class ImportIndex:
    """Bir dosyanın import haritası."""

    symbols: Dict[str, ImportRef] = field(default_factory=dict)
    modules: Dict[str, str] = field(default_factory=dict)


def parse_imports(content: str, language: str) -> ImportIndex:
    """Dosya içeriğinden import haritasını çıkar."""
    lang = _normalize_language(language)
    if lang == 'python':
        return _parse_python_imports(content)
    if lang in ('javascript', 'typescript', 'jsx', 'tsx'):
        return _parse_js_imports(content)
    if lang in ('java', 'kotlin', 'groovy'):
        return _parse_java_imports(content)
    return ImportIndex()


def _parse_python_imports(content: str) -> ImportIndex:
    index = ImportIndex()
    try:
        tree = ast.parse(content or '')
    except SyntaxError:
        return index

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split('.')[0]
                index.modules[local] = alias.name
        elif isinstance(node, ast.ImportFrom):
            if not node.module or node.level:
                continue
            for alias in node.names:
                if alias.name == '*':
                    continue
                local = alias.asname or alias.name
                index.symbols[local] = ImportRef(node.module, alias.name, 'from')
    return index


_JS_IMPORT_RE = re.compile(
    r"""import\s+(?:(?P<default>[A-Za-z_$][\w$]*)\s*,?\s*)?(?:\{(?P<named>[^}]*)\})?\s*from\s*['"](?P<module>[^'"]+)['"]""",
    re.MULTILINE,
)
_JS_REQUIRE_RE = re.compile(
    r"""(?:const|let|var)\s+(?:(?P<default>[A-Za-z_$][\w$]*)|(?:\{(?P<named>[^}]*)\}))\s*=\s*require\(\s*['"](?P<module>[^'"]+)['"]\s*\)""",
    re.MULTILINE,
)


def _parse_js_imports(content: str) -> ImportIndex:
    index = ImportIndex()
    text = content or ''

    for match in _JS_IMPORT_RE.finditer(text):
        module = match.group('module')
        default = match.group('default')
        named = match.group('named')
        if default:
            index.symbols[default] = ImportRef(module, 'default', 'js')
        if named:
            for item in named.split(','):
                token = item.strip()
                if not token:
                    continue
                parts = re.split(r'\s+as\s+', token)
                original = parts[0].strip()
                local = parts[-1].strip()
                if original and local:
                    index.symbols[local] = ImportRef(module, original, 'js')

    for match in _JS_REQUIRE_RE.finditer(text):
        module = match.group('module')
        default = match.group('default')
        named = match.group('named')
        if default:
            index.symbols[default] = ImportRef(module, 'default', 'js')
        if named:
            for item in named.split(','):
                token = item.strip()
                if not token:
                    continue
                parts = re.split(r'\s*:\s*', token)
                original = parts[0].strip()
                local = parts[-1].strip()
                if original and local:
                    index.symbols[local] = ImportRef(module, original, 'js')
    return index


_JAVA_IMPORT_RE = re.compile(r'^\s*import\s+(static\s+)?([\w.]+)\s*;', re.MULTILINE)


def _parse_java_imports(content: str) -> ImportIndex:
    index = ImportIndex()
    for match in _JAVA_IMPORT_RE.finditer(content or ''):
        is_static = bool(match.group(1))
        path = match.group(2)
        if path.endswith('.*'):
            index.modules[path[:-2].split('.')[-1]] = path[:-2]
            continue
        parts = path.split('.')
        if is_static:
            module = '.'.join(parts[:-1])
            symbol = parts[-1]
            index.symbols[symbol] = ImportRef(module, symbol, 'java_static')
        else:
            symbol = parts[-1]
            index.symbols[symbol] = ImportRef(path, symbol, 'java')
    return index


def resolve_external_call(
    project_id: int,
    language: str,
    import_index: ImportIndex,
    receiver: Optional[str],
    name: str,
    project_root: Optional[str],
    db,
    cache: Optional[dict] = None,
    cancel_check=None,
) -> Optional[dict]:
    """Bir çağrıyı harici fonksiyona çözümle.

    ``receiver`` doluysa ``receiver.name()`` (modül/sınıf üzerinden) çağrısıdır.
    Bulunamazsa ``None`` döner; çağıran taraf mevcut filtre davranışını korur.
    """
    if cancel_check:
        cancel_check()

    cache = cache if cache is not None else {}
    ref = _resolve_ref(import_index, receiver, name)
    if not ref:
        return None

    cache_key = (ref.kind, ref.module, ref.symbol or '', name)
    if cache_key in cache:
        return cache[cache_key]

    descriptor = None

    # 1) Yerel DB / cross-project
    project_match = _lookup_project_function(db, project_id, ref, name)
    if project_match:
        descriptor = _descriptor_from_project(project_match, name)

    # 2) Dosya sistemi
    if descriptor is None:
        lang = _normalize_language(language)
        if lang == 'python':
            descriptor = _resolve_python_source(ref, name, project_root)
        elif project_root and lang in ('javascript', 'typescript', 'jsx', 'tsx'):
            descriptor = _resolve_js_source(ref, name, project_root)
        elif project_root and lang in ('java', 'kotlin', 'groovy'):
            descriptor = _resolve_java_source(ref, name, project_root, cache)

    # 3) Java stub (kaynak yoksa)
    if descriptor is None and _normalize_language(language) in ('java', 'kotlin', 'groovy'):
        descriptor = _java_stub(ref, name)

    cache[cache_key] = descriptor
    return descriptor


def _resolve_ref(import_index: ImportIndex, receiver: Optional[str], name: str) -> Optional[ImportRef]:
    if receiver:
        if receiver in import_index.modules:
            return ImportRef(import_index.modules[receiver], name, 'module')
        if receiver in import_index.symbols:
            base = import_index.symbols[receiver]
            return ImportRef(base.module, name, base.kind)
        # Noktalı alıcı: os.path.join(...) → os modülü + path alt modülü
        if '.' in receiver:
            head, rest = receiver.split('.', 1)
            if head in import_index.modules:
                return ImportRef(f"{import_index.modules[head]}.{rest}", name, 'module')
            if head in import_index.symbols:
                base = import_index.symbols[head]
                return ImportRef(f"{base.module}.{rest}", name, base.kind)
        return None
    return import_index.symbols.get(name)


def _lookup_project_function(db, project_id: int, ref: ImportRef, name: str) -> Optional[dict]:
    """Aynı örnekteki başka bir projede tanımlı fonksiyonu bul."""
    try:
        rows = db.execute_query(
            '''SELECT f.id, f.function_name, f.class_name, f.package_name, f.signature,
                      f.function_type, f.ai_summary, f.project_id
               FROM functions f
               WHERE f.project_id != ? AND COALESCE(f.is_external, 0) = 0
                 AND f.function_name = ?''',
            (project_id, name),
        )
    except Exception:
        return None

    best = None
    best_score = 0
    for row in rows or []:
        r = dict(row)
        score = 0
        if ref.symbol and r.get('class_name') == ref.symbol:
            score += 3
        pkg = (r.get('package_name') or '').strip()
        module = (ref.module or '').strip()
        if module and pkg:
            if pkg == module or pkg.endswith('.' + module) or module.endswith('.' + pkg):
                score += 2
        if score > best_score:
            best = r
            best_score = score
    return best if best_score > 0 else None


def _descriptor_from_project(row: dict, name: str) -> dict:
    summary = (row.get('ai_summary') or '').strip()
    valid_summary = bool(summary) and not summary.startswith('⚠️') and not summary.startswith('Error:')
    class_name = row.get('class_name')
    qualified = f"{class_name}.{name}" if class_name else name
    return {
        'function_name': name,
        'class_name': class_name,
        'package_name': row.get('package_name'),
        'signature': row.get('signature') or qualified,
        'function_type': row.get('function_type') or 'external',
        'parameters': [],
        'return_type': '',
        'start_line': 1,
        'end_line': 1,
        'content': f"// Harici proje fonksiyonu: {qualified} (proje {row.get('project_id')})",
        'file_path': f"external://project/{row.get('project_id')}/{qualified}",
        'file_name': f"{qualified}.external",
        'language': 'external',
        'external_source': f"project:{row.get('project_id')}",
        'external_kind': 'project',
        'ai_summary': summary if valid_summary else None,
        'summary_pending': 0 if valid_summary else 1,
    }


def _python_module_file(module: str) -> Optional[str]:
    """Modülün gerçek .py dosyasını bul (frozen/builtin için import fallback)."""
    try:
        spec = importlib.util.find_spec(module)
    except (ImportError, ModuleNotFoundError, ValueError):
        spec = None
    origin = getattr(spec, 'origin', None) if spec else None
    if origin and origin.endswith('.py'):
        return origin
    # 'os.path' gibi frozen alias'lar veya namespace paketleri: import edip
    # gerçek dosya yolunu al. Yalnızca kaynak çözümü için, hata toleranslı.
    try:
        mod = importlib.import_module(module)
    except Exception:
        return None
    path = getattr(mod, '__file__', None)
    if path and path.endswith('.py'):
        return path
    return None


def _relative_import_base(module: str, path: str, level: int) -> str:
    """`from ..x import y` için taban modül adını hesapla."""
    parts = module.split('.')
    if os.path.basename(path) != '__init__.py':
        parts = parts[:-1]
    if level > 1:
        drop = level - 1
        parts = parts[:-drop] if drop <= len(parts) else []
    return '.'.join(parts)


def _find_python_symbol(module: str, class_symbol: Optional[str], name: str, depth: int = 0):
    """Modülde sembolü bul; yoksa modülün import'larını takip et.

    Dönen: (node, content, path, module) veya None.
    """
    if depth > 3 or not module:
        return None
    path = _python_module_file(module)
    if not path:
        return None
    try:
        if os.path.getsize(path) > MAX_EXTERNAL_FILE_BYTES:
            return None
        with open(path, 'r', encoding='utf-8', errors='replace') as fh:
            content = fh.read()
    except OSError:
        return None
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return None

    node = _find_python_node(tree, class_symbol, name)
    if node is not None:
        return node, content, path, module

    # Sembol bu dosyada tanımlı değil: re-export zincirini takip et.
    target = class_symbol if class_symbol and class_symbol != name else name
    for item in ast.walk(tree):
        if isinstance(item, ast.ImportFrom):
            if item.level:
                base = _relative_import_base(module, path, item.level)
            else:
                base = item.module or ''
            source_module = f"{base}.{item.module}" if (base and item.module) else (item.module or base)
            for alias in item.names:
                local = alias.asname or alias.name
                if local != target:
                    continue
                # 1) Sembol kaynak modülde tanımlı olabilir.
                found = _find_python_symbol(source_module, alias.name, name, depth + 1)
                if found:
                    return found
                # 2) Alias bir alt modül olabilir (from . import sessions).
                submodule = f"{source_module}.{alias.name}" if source_module else alias.name
                found = _find_python_symbol(submodule, None, name, depth + 1)
                if found:
                    return found
        elif isinstance(item, ast.Import):
            for alias in item.names:
                local = alias.asname or alias.name.split('.')[0]
                if local != target:
                    continue
                found = _find_python_symbol(alias.name, None, name, depth + 1)
                if found:
                    return found
    return None


def _resolve_python_source(ref: ImportRef, name: str, project_root: str) -> Optional[dict]:
    module = ref.module
    if not module:
        return None

    found = _find_python_symbol(module, ref.symbol, name)
    if not found:
        return None
    node, content, path, resolved_module = found

    snippet = ast.get_source_segment(content, node) or ''
    lines = snippet.split('\n')
    if len(lines) > MAX_SOURCE_SNIPPET_LINES:
        snippet = '\n'.join(lines[:MAX_SOURCE_SNIPPET_LINES])
    args = [a.arg for a in getattr(node.args, 'args', [])]
    class_name = ref.symbol if ref.symbol and ref.symbol != name else None
    qualified = f"{class_name}.{name}" if class_name else name
    return {
        'function_name': name,
        'class_name': class_name,
        'package_name': resolved_module,
        'signature': f"{qualified}({', '.join(args)})",
        'function_type': 'external',
        'parameters': args,
        'return_type': '',
        'start_line': 1,
        'end_line': max(1, len(snippet.split('\n'))),
        'content': snippet,
        'file_path': f"external://python/{resolved_module}/{qualified}",
        'file_name': os.path.basename(path),
        'language': 'python',
        'external_source': resolved_module,
        'external_kind': 'source',
        'ai_summary': None,
        'summary_pending': 1,
    }


def _find_python_node(tree, class_symbol: Optional[str], name: str):
    if class_symbol and class_symbol != name:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == class_symbol:
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == name:
                        return child
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def _resolve_js_source(ref: ImportRef, name: str, project_root: str) -> Optional[dict]:
    module = ref.module
    if not module or module.startswith('.'):
        return None
    base = os.path.join(project_root, 'node_modules', *module.split('/'))
    if not os.path.isdir(base):
        return None

    entry = _js_entry_file(base)
    if not entry:
        return None
    try:
        if os.path.getsize(entry) > MAX_EXTERNAL_FILE_BYTES:
            return None
        with open(entry, 'r', encoding='utf-8', errors='replace') as fh:
            content = fh.read()
    except OSError:
        return None

    symbol = ref.symbol if ref.symbol and ref.symbol != 'default' else name
    match = _find_js_symbol(content, symbol)
    if not match:
        return None

    params, line_no = match
    lines = content.split('\n')
    start = max(0, line_no - 1)
    snippet = '\n'.join(lines[start:start + MAX_SOURCE_SNIPPET_LINES])
    qualified = f"{module}.{symbol}"
    return {
        'function_name': name,
        'class_name': None,
        'package_name': module,
        'signature': f"{qualified}({params})",
        'function_type': 'external',
        'parameters': [p.strip() for p in params.split(',') if p.strip()],
        'return_type': '',
        'start_line': 1,
        'end_line': max(1, len(snippet.split('\n'))),
        'content': snippet,
        'file_path': f"external://javascript/{module}/{qualified}",
        'file_name': os.path.basename(entry),
        'language': 'javascript',
        'external_source': module,
        'external_kind': 'source',
        'ai_summary': None,
        'summary_pending': 1,
    }


def _js_entry_file(base: str) -> Optional[str]:
    entry = None
    pkg_json = os.path.join(base, 'package.json')
    if os.path.exists(pkg_json):
        try:
            with open(pkg_json, 'r', encoding='utf-8', errors='replace') as fh:
                data = json.load(fh)
            exports = data.get('exports')
            if isinstance(exports, str):
                entry = exports
            elif isinstance(exports, dict):
                dot = exports.get('.')
                if isinstance(dot, str):
                    entry = dot
                elif isinstance(dot, dict):
                    entry = dot.get('import') or dot.get('require') or dot.get('default')
            entry = entry or data.get('module') or data.get('main')
        except (OSError, ValueError):
            entry = None

    candidates = []
    if entry:
        candidates.append(entry)
    candidates.extend(['index.js', 'index.mjs', 'index.cjs', 'index.ts'])
    for candidate in candidates:
        path = os.path.join(base, candidate)
        if os.path.isfile(path):
            return path
    return None


def _find_js_symbol(content: str, name: str):
    escaped = re.escape(name)
    patterns = [
        rf'(?:export\s+)?(?:async\s+)?function\s+{escaped}\s*\(([^)]*)\)',
        rf'(?:export\s+)?(?:const|let|var)\s+{escaped}\s*=\s*(?:async\s*)?\(([^)]*)\)\s*=>',
        rf'(?:export\s+)?(?:const|let|var)\s+{escaped}\s*=\s*(?:async\s+)?function\s*\(([^)]*)\)',
        rf'(?:exports|module\.exports)\.{escaped}\s*=\s*(?:async\s+)?function\s*\(([^)]*)\)',
    ]
    for pattern in patterns:
        match = re.search(pattern, content)
        if match:
            line_no = content[:match.start()].count('\n') + 1
            return match.group(1), line_no
    return None


def _resolve_java_source(ref: ImportRef, name: str, project_root: str, cache: dict) -> Optional[dict]:
    fqn = ref.module
    if not fqn:
        return None
    index = _java_file_index(project_root, cache)
    path = index.get(fqn)
    if not path:
        return None
    try:
        if os.path.getsize(path) > MAX_EXTERNAL_FILE_BYTES:
            return None
        with open(path, 'r', encoding='utf-8', errors='replace') as fh:
            content = fh.read()
    except OSError:
        return None

    method = _find_java_method(content, name)
    if not method:
        return None
    params, line_no = method
    lines = content.split('\n')
    start = max(0, line_no - 1)
    snippet = '\n'.join(lines[start:start + MAX_SOURCE_SNIPPET_LINES])
    class_name = fqn.split('.')[-1]
    qualified = f"{class_name}.{name}"
    return {
        'function_name': name,
        'class_name': class_name,
        'package_name': '.'.join(fqn.split('.')[:-1]),
        'signature': f"{qualified}({params})",
        'function_type': 'external',
        'parameters': [p.strip() for p in params.split(',') if p.strip()],
        'return_type': '',
        'start_line': 1,
        'end_line': max(1, len(snippet.split('\n'))),
        'content': snippet,
        'file_path': f"external://java/{fqn}/{qualified}",
        'file_name': os.path.basename(path),
        'language': 'java',
        'external_source': fqn,
        'external_kind': 'source',
        'ai_summary': None,
        'summary_pending': 1,
    }


def _java_file_index(project_root: str, cache: dict) -> Dict[str, str]:
    if 'java_index' in cache:
        return cache['java_index']
    index: Dict[str, str] = {}
    scanned = 0
    for root, dirs, files in os.walk(project_root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for file_name in files:
            if not file_name.endswith('.java'):
                continue
            scanned += 1
            if scanned > MAX_SCAN_FILES:
                break
            full = os.path.join(root, file_name)
            rel = os.path.relpath(full, project_root).replace(os.sep, '/')
            for marker in ('src/main/java/', 'src/test/java/', 'src/java/', 'java/'):
                if marker in rel:
                    rel = rel.split(marker, 1)[1]
                    break
            fqn = rel[:-5].replace('/', '.')
            index[fqn] = full
        if scanned > MAX_SCAN_FILES:
            break
    cache['java_index'] = index
    return index


def _find_java_method(content: str, name: str):
    escaped = re.escape(name)
    pattern = re.compile(
        rf'(?:public|protected|private|static|final|synchronized|abstract|native|\s)+'
        rf'[\w<>\[\],.?]+\s+{escaped}\s*\(([^)]*)\)',
        re.MULTILINE,
    )
    match = pattern.search(content)
    if not match:
        return None
    line_no = content[:match.start()].count('\n') + 1
    return match.group(1), line_no


def _java_stub(ref: ImportRef, name: str) -> dict:
    fqn = ref.module or ''
    class_name = fqn.split('.')[-1] if fqn else None
    qualified = f"{class_name}.{name}" if class_name else name
    signature = f"{fqn}.{name}(...)" if fqn else f"{name}(...)"
    return {
        'function_name': name,
        'class_name': class_name,
        'package_name': '.'.join(fqn.split('.')[:-1]) if fqn else None,
        'signature': signature,
        'function_type': 'external',
        'parameters': [],
        'return_type': '',
        'start_line': 1,
        'end_line': 1,
        'content': f"// Harici imza (kaynak bulunamadı): {signature}",
        'file_path': f"external://stub/{fqn}/{name}",
        'file_name': f"{qualified}.stub",
        'language': 'java',
        'external_source': fqn or 'unknown',
        'external_kind': 'stub',
        'ai_summary': None,
        'summary_pending': 1,
    }


def _is_safe_path(path: str, project_root: str) -> bool:
    try:
        root = os.path.realpath(project_root)
        target = os.path.realpath(path)
        return os.path.commonpath([root, target]) == root
    except (ValueError, OSError):
        return False
