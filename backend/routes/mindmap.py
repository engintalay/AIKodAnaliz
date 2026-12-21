"""Mind map verisi: akış ve ilişki odaklı proje haritası.

GELIS45 (revizyon 3): proje detayındaki "Mind Map" sekmesi beş mod sunar.
- services   : servis giriş noktaları genel bakışı (proje -> servis -> metot)
- flow       : kökten derinlik katmanlı çağrı akışı + ana yol
               (`dependencies` alias olarak kabul edilir)
- technology   : dil, framework/kütüphane, veri katmanı, altyapı ve servisler
- modules      : dosya/paket import-include ilişkileri
- concepts     : mevcut ai_summary metinlerinden anahtar kavramlar

DB şeması değişmez; hiçbir mod yeni tablo veya migration gerektirmez.
"""
import math
import os
import re
from collections import Counter, defaultdict, deque

from flask import Blueprint, jsonify, request

from backend.database import db
from backend.permission_manager import check_project_access

bp = Blueprint('mindmap', __name__, url_prefix='/api/mindmap')

MODES = ('services', 'flow', 'technology', 'modules', 'concepts')
MODE_ALIASES = {'dependencies': 'flow'}
DEFAULT_MODE = 'services'

# Sade görünüm sınırları: varsayılanlar bilerek küçük. Kullanıcı limit/depth
# parametreleriyle genişletebilir ama tavanlar da düşük tutulur.
DEFAULT_SERVICE_LIMIT = 12
DEFAULT_FLOW_NODES = 20
DEFAULT_FLOW_DEPTH = 4
DEFAULT_TECHNOLOGY_NODES = 15
DEFAULT_MODULE_FILES = 12
DEFAULT_CONCEPT_LIMIT = 12
MAX_FUNCTIONS_PER_CONCEPT = 3
MAX_MODULE_EXTERNALS = 4
_STDLIB_PREFIXES = ('java.', 'javax.', 'jdk.', 'sun.', 'com.sun.')

_TR_MAP = str.maketrans('çğıöşüÇĞİÖŞÜ', 'cgiosuCGIOSU')
_TOKEN_RE = re.compile(r'[A-Za-zÇĞİÖŞÜçğıöşü0-9_]{3,}')

# Kavram olabilecek alan sözcükleri bilinçli olarak listede değil.
_STOPWORDS = {
    've', 'ile', 'icin', 'bir', 'bu', 'da', 'de', 'ki', 'mi', 'mu', 'mı', 'mü',
    'olan', 'olarak', 'gibi', 'daha', 'en', 'cok', 'az', 'her', 'hem', 'ama',
    'fakat', 'veya', 'ya', 'eger', 'ise', 'degil', 'var', 'yok', 'sonra',
    'once', 'uzerinde', 'icinde', 'arasinda', 'tarafindan', 'gore', 'kadar',
    'sadece', 'tum', 'butun', 'su', 'o', 'ben', 'sen', 'biz', 'siz', 'onlar',
    'kendi', 'ayni', 'yeni', 'eski', 'buyuk', 'kucuk', 'ilgili', 'kullanilir',
    'kullanilan', 'edilir', 'edilen', 'yapilir', 'yapilan', 'saglar',
    'saglanir', 'doner', 'dondurur', 'alir', 'verir', 'kontrol', 'islem',
    'islemler', 'deger', 'degerleri', 'parametre', 'parametreler', 'fonksiyon',
    'fonksiyonlar', 'fonksiyonu', 'metod', 'metodu', 'sinif', 'sinifi', 'kod',
    'amac', 'gorev', 'gorevi', 'not', 'onemli', 'ornek', 'durum', 'durumda',
    'zaman', 'zamani', 'sekilde', 'birlikte', 'olabilir', 'gerekir', 'gereken',
    'bulunur', 'bulunan', 'olusturur', 'olusturulan', 'temsil', 'ifade',
    'dondurulen', 'kullanarak', 'uzerine', 'altinda', 'icine', 'disina',
    'yapar', 'yapmak', 'eder', 'etmek', 'olur', 'olmak', 'sahip', 'cekirdek',
    'the', 'and', 'for', 'with', 'this', 'that', 'from', 'are', 'was', 'were',
    'will', 'can', 'has', 'have', 'not', 'but', 'you', 'your', 'function',
    'functions', 'method', 'methods', 'class', 'classes', 'return', 'returns',
    'parameter', 'parameters', 'value', 'values', 'used', 'using', 'use',
    'code', 'data', 'object', 'objects', 'string', 'strings', 'list', 'dict',
    'int', 'bool', 'none', 'true', 'false', 'self', 'args', 'kwargs', 'def',
    'var', 'let', 'const', 'public', 'private', 'static', 'void', 'new',
    'get', 'set', 'add', 'update', 'delete', 'create', 'init', 'main',
    'error', 'errors', 'example', 'note', 'important', 'purpose', 'task',
    'case', 'time', 'way', 'together', 'may', 'must', 'should', 'need',
    'needs', 'also', 'into', 'over', 'under', 'between', 'by', 'to', 'of',
    'in', 'on', 'at', 'as', 'is', 'be', 'or', 'an', 'a', 'if', 'else',
    'while', 'then', 'than', 'when', 'where', 'which', 'who', 'how', 'all',
    'any', 'each', 'other', 'same', 'such', 'only', 'own', 'so', 'no',
    'up', 'out', 'about', 'after', 'before', 'during', 'without', 'within',
    'could', 'would', 'might', 'does', 'did', 'doing', 'been', 'being',
    'its', 'it', 'they', 'them', 'their', 'we', 'our', 'he', 'she', 'his',
    'her', 'i', 'me', 'my', 'us', 'these', 'those', 'there', 'here',
    'json', 'http', 'https', 'null', 'undefined', 'async', 'await',
    # AI özet şablonu
    'fonksiyonun', 'fonksiyonunun', 'gorevi', 'gorevini', 'gorevleri',
    'parametreler', 'parametreleri', 'parametrelerin', 'amaclari', 'amaci',
    'donus', 'donusu', 'donusunde', 'degeri', 'degerini', 'degerleri',
    'degerlerini', 'degerlerinin', 'yan', 'etkiler', 'etkisi', 'etkileri',
    'notlar', 'notlari', 'cikti', 'ciktisi', 'yoktur', 'vardir', 'alanina',
    'alaninda', 'yalnizca', 'nesnenin', 'nesne', 'nesnesi', 'kontrolu',
    'kontrolunu', 'getter', 'setter', 'dogrulama', 'dogrular', 'saglar',
    'saglayan', 'kullanilan', 'kullanilarak', 'gelen', 'giden', 'uzerinde',
    'uzerinden', 'ancak', 'ayrica', 'ornegin', 'ozellikle', 'genellikle',
    'temel', 'ana', 'gerekli', 'mumkun', 'durumunda', 'durumlarda',
    'halinde', 'sebebiyle', 'nedeniyle', 'dolayi', 'uzere', 'karsin',
    'ragmen', 'hem', 'dir', 'dur', 'tir', 'tur', 'description', 'summary',
    'input', 'output', 'type', 'types', 'name', 'names', 'integer',
    'boolean', 'side', 'effects', 'notes', 'purpose', 'returns',
    'lar', 'ler', 'metot', 'metodu', 'metotlar', 'metotlari', 'metotlarin',
    'metotlarini', 'fonksiyonlari', 'siniflar', 'kullanir', 'cagirir',
    'cagirilarak', 'donuyor', 'olup',
    # Teknik gürültü: parametre kısaltmaları ve genel tip adları kavram değildir.
    'param', 'params', 'arg', 'args', 'argüman', 'arguman', 'obj', 'object',
    'instance', 'variable', 'vars', 'val', 'tmp', 'temp', 'result', 'results',
    'stringbuffer', 'stringbuilder', 'hashmap', 'arraylist', 'hashtable',
    'hashset', 'arrays', 'collection', 'collections', 'iterator',
    'calendar', 'count', 'callback', 'random', 'reflection', 'current',
    'timestamp', 'runtime', 'context', 'instance', 'util', 'utils',
    'reader', 'writer', 'buffer', 'stream', 'streams',
}

_SUFFIXES = (
    'larindan', 'lerinden', 'larinin', 'lerinin', 'sindan', 'sinden',
    'larin', 'lerin', 'lari', 'leri', 'lar', 'ler', 'inin', 'nun', 'nin',
    'dan', 'den', 'tan', 'ten', 'nda', 'nde', 'ini', 'unu', 'yla', 'yle',
    'dir', 'dur', 'tir', 'tur', 'lik', 'luk', 'siz', 'suz', 'in', 'un',
    'da', 'de', 'ta', 'te', 'ya', 'ye', 'yi', 'yu', 'si', 'su',
)

# Teknoloji kataloğu: (kategori, görünen ad). Anahtarlar küçük harfli ve
# Türkçe karakterlerden arındırılmış olarak karşılaştırılır.
_TECHNOLOGIES = {
    'springframework': ('Framework', 'Spring Framework'),
    'spring-boot': ('Framework', 'Spring Boot'),
    'hibernate': ('Framework', 'Hibernate'),
    'javax.persistence': ('Framework', 'JPA'),
    'jakarta.persistence': ('Framework', 'JPA'),
    'jdbc': ('Veri Katmanı', 'JDBC'),
    'mybatis': ('Veri Katmanı', 'MyBatis'),
    'axis2': ('Servis / API', 'Apache Axis2'),
    'jax-ws': ('Servis / API', 'JAX-WS'),
    'javax.xml.ws': ('Servis / API', 'JAX-WS'),
    'jackson': ('Kütüphane', 'Jackson'),
    'gson': ('Kütüphane', 'Gson'),
    'apache.commons': ('Kütüphane', 'Apache Commons'),
    'slf4j': ('Kütüphane', 'SLF4J'),
    'log4j': ('Kütüphane', 'Log4j'),
    'junit': ('Test', 'JUnit'),
    'mockito': ('Test', 'Mockito'),
    'apache.poi': ('Kütüphane', 'Apache POI'),
    'jasperreports': ('Raporlama', 'JasperReports'),
    'quartz': ('Kütüphane', 'Quartz'),
    'lombok': ('Kütüphane', 'Lombok'),
    'flask': ('Framework', 'Flask'),
    'django': ('Framework', 'Django'),
    'fastapi': ('Framework', 'FastAPI'),
    'sqlalchemy': ('Veri Katmanı', 'SQLAlchemy'),
    'psycopg': ('Veri Katmanı', 'PostgreSQL'),
    'requests': ('Kütüphane', 'Requests'),
    'pytest': ('Test', 'pytest'),
    'numpy': ('Kütüphane', 'NumPy'),
    'pandas': ('Kütüphane', 'pandas'),
    'celery': ('Kütüphane', 'Celery'),
    'react': ('Framework', 'React'),
    'angular': ('Framework', 'Angular'),
    'vue': ('Framework', 'Vue'),
    'express': ('Framework', 'Express'),
    'axios': ('Kütüphane', 'Axios'),
    'oracle': ('Veritabanı', 'Oracle'),
    'postgresql': ('Veritabanı', 'PostgreSQL'),
    'mysql': ('Veritabanı', 'MySQL'),
    'sqlserver': ('Veritabanı', 'SQL Server'),
    'sqlite': ('Veritabanı', 'SQLite'),
    'redis': ('Veritabanı', 'Redis'),
    'mongodb': ('Veritabanı', 'MongoDB'),
    'kafka': ('Mesajlaşma', 'Kafka'),
    'rabbitmq': ('Mesajlaşma', 'RabbitMQ'),
    'wsdl': ('Servis / API', 'SOAP / WSDL'),
    'soap': ('Servis / API', 'SOAP'),
    'oauth': ('Güvenlik', 'OAuth'),
    'jwt': ('Güvenlik', 'JWT'),
    'openai': ('AI / LLM', 'OpenAI'),
    'llama.cpp': ('AI / LLM', 'llama.cpp'),
    'lmstudio': ('AI / LLM', 'LM Studio'),
    'mattermost': ('Entegrasyon', 'Mattermost'),
    'gradle': ('Build / CI', 'Gradle'),
    'maven': ('Build / CI', 'Maven'),
    'pom.xml': ('Build / CI', 'Maven'),
    'docker': ('Build / CI', 'Docker'),
    'gitlab-ci': ('Build / CI', 'GitLab CI'),
    'webhook': ('Entegrasyon', 'Webhook'),
}

_LANGUAGE_LABELS = {
    'java': 'Java', 'python': 'Python', 'javascript': 'JavaScript',
    'typescript': 'TypeScript', 'php': 'PHP', 'sql': 'SQL', 'xml': 'XML',
    'json': 'JSON', 'yaml': 'YAML', 'yml': 'YAML', 'gradle': 'Gradle',
    'properties': 'Properties', 'wsdl': 'WSDL', 'xsd': 'XSD',
    'shell': 'Shell', 'bash': 'Shell', 'html': 'HTML', 'css': 'CSS',
    'markdown': 'Markdown', 'md': 'Markdown', 'go': 'Go', 'rust': 'Rust',
    'csharp': 'C#', 'cpp': 'C++', 'c': 'C', 'ruby': 'Ruby',
}

# Servis adayı sınıf desenleri: `EHacizServis`, `AuthService`, `*Skeleton`,
# `*Client`, `*Worker`, `*Task` gibi giriş noktası olma ihtimali yüksek adlar.
_SERVICE_RE = re.compile(
    r'(Servis|Service|Skeleton|Client|Worker|Controller|Resource|Endpoint|'
    r'Handler|Manager|Processor|Engine|Facade|Factory|Server|Listener|'
    r'Scheduler|Task|Job|Provider|View|Callback)S?$', re.I)
_SERVICE_ANYWHERE_RE = re.compile(r'(Servis|Service)', re.I)
MAX_METHODS_PER_SERVICE = 3


def _is_service_name(name):
    text = str(name or '')
    return bool(_SERVICE_RE.search(text) or _SERVICE_ANYWHERE_RE.search(text))


_IMPORT_PATTERNS = (
    re.compile(r'^\s*import\s+(?:static\s+)?([A-Za-z_][\w.]*)\s*;', re.M),
    re.compile(r'^\s*from\s+([A-Za-z_][\w.]*)\s+import\b', re.M),
    re.compile(r'^\s*import\s+([A-Za-z_][\w.]*)', re.M),
    re.compile(r'^\s*use\s+([A-Za-z_\\][\w\\.]*)\s*;', re.M),
    re.compile(r'''(?:from\s+|require\(\s*)['"]([^'"]+)['"]'''),
)


def _stem(token):
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[:-len(suffix)]
    return token


def _is_identifier_noise(original):
    """Kod tanıtıcısı görünümlü token'lar kavram değildir.

    `StringBuffer`, `getHostName`, `_messageContext`, `arg0` gibi yüzeyler
    özet metinlerinde sık geçer ama alan kavramı taşımaz. Büyük harfli
    kısaltmalar (`MD5`, `AES`, `DFS`) kavram sayılır.
    """
    if '_' in original:
        return True
    if re.search(r'[a-zçğıöşü][A-ZÇĞİÖŞÜ]', original):
        return True
    if re.search(r'[A-ZÇĞİÖŞÜ]{2,}[A-ZÇĞİÖŞÜ][a-zçğıöşü]', original):
        return True
    if re.search(r'\d', original) and not re.fullmatch(r'[A-Z]{2,}\d*', original):
        return True
    return False


def _tokens(text):
    """(eşleştirme anahtarı, orijinal yüzey) çiftleri üretir."""
    if not text:
        return
    for match in _TOKEN_RE.finditer(str(text)):
        original = match.group(0)
        normalized = original.translate(_TR_MAP).lower()
        if normalized.isdigit() or _is_identifier_noise(original):
            continue
        key = _stem(normalized)
        if normalized in _STOPWORDS or key in _STOPWORDS or len(key) < 4:
            continue
        yield key, original


def _function_label(row):
    name = row['function_name'] or '(isimsiz)'
    if row['class_name']:
        return f"{row['class_name']}.{name}"
    return name


def _summary_excerpt(summary, limit=200):
    text = (summary or '').strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + '…'


def _root(project_id, project_name):
    return {
        'id': f'project:{project_id}',
        'label': project_name or f'Proje #{project_id}',
        'type': 'project',
        'parent': None,
        'meta': {'project_id': project_id},
    }


def _clamp(value, default, low, high):
    value = default if value is None else value
    return max(low, min(high, value))


def _function_rows(project_id):
    rows = db.execute_query(
        '''SELECT f.id, f.function_name, f.class_name, f.package_name,
                  f.file_id, f.ai_summary, f.is_external, f.external_source,
                  f.external_kind,
                  CASE WHEN e.id IS NOT NULL THEN 1 ELSE 0 END AS is_entry
           FROM functions f
           LEFT JOIN entry_points e ON e.function_id = f.id AND e.project_id = f.project_id
           WHERE f.project_id = ?
           ORDER BY f.id''',
        (project_id,),
    )
    return [dict(row) for row in rows]


def _build_flow(project_id, project_name, limit, depth, focus=None):
    """Entry/kök merkezli çağrı akışı: derinlik katmanları + ana yol.

    Komşuluk grafı yerine yürütme yönü korunur: kökten başlayan BFS yalnızca
    outgoing (caller -> callee) kenarları izler; kenarlar yalnızca ileri
    katman geçişleridir (depth -> depth+1). En uzun katmanlı zincir ana yol
    olarak işaretlenir.
    """
    functions = _function_rows(project_id)
    root_node = _root(project_id, project_name)
    empty_stats = {'functions': len(functions), 'calls': 0, 'shown_functions': 0,
                   'edges': 0, 'roots': [], 'centers': [], 'max_depth': 0,
                   'main_path_length': 0}
    if not functions:
        return {
            'mode': 'flow',
            'project': {'id': project_id, 'name': project_name},
            'nodes': [root_node], 'edges': [],
            'truncated': False,
            'message': 'Akış çıkarılacak fonksiyon bulunamadı.',
            'stats': empty_stats,
        }

    by_id = {row['id']: row for row in functions}
    calls = [dict(row) for row in db.execute_query(
        '''SELECT caller_function_id, callee_function_id, call_type
           FROM function_calls WHERE project_id = ?''',
        (project_id,),
    ) if row['caller_function_id'] in by_id and row['callee_function_id'] in by_id]

    outgoing = defaultdict(set)
    incoming = defaultdict(set)
    call_type = {}
    for call in calls:
        caller = call['caller_function_id']
        callee = call['callee_function_id']
        if caller == callee:
            continue
        outgoing[caller].add(callee)
        incoming[callee].add(caller)
        call_type.setdefault((caller, callee), call['call_type'])

    if not outgoing:
        return {
            'mode': 'flow',
            'project': {'id': project_id, 'name': project_name},
            'nodes': [root_node], 'edges': [],
            'truncated': False,
            'message': 'Bu proje için çağrı akışı (function_calls) bulunamadı.',
            'stats': empty_stats,
        }

    def bfs(source, max_depth):
        dist = {source: 0}
        queue = deque([source])
        while queue:
            node = queue.popleft()
            if dist[node] >= max_depth:
                continue
            for nxt in outgoing.get(node, ()):
                if nxt not in dist:
                    dist[nxt] = dist[node] + 1
                    queue.append(nxt)
        return dist

    if focus and int(focus) in by_id:
        root = int(focus)
    else:
        entries = [fid for fid, row in by_id.items() if row['is_entry'] and fid in outgoing]
        zero_in = [fid for fid in by_id if fid in outgoing and not incoming.get(fid)]
        zero_in.sort(key=lambda fid: (-len(outgoing[fid]), fid))
        # Servis sınıflarının en yoğun metodu da kök adayıdır: servisler
        # entry point olarak görünür (`*Service`, `*Skeleton` vb.).
        service_best = {}
        for fid, row in by_id.items():
            class_name = row['class_name'] or (
                row['function_name'] if not row['class_name'] else '')
            if fid in outgoing and _is_service_name(class_name):
                current = service_best.get(class_name)
                if current is None or len(outgoing[fid]) > len(outgoing[current]):
                    service_best[class_name] = fid
        candidates = list(dict.fromkeys(
            entries + list(service_best.values()) + zero_in[:20]))
        if not candidates:
            candidates = [max(outgoing, key=lambda fid: (len(outgoing[fid]), -fid))]
        root = max(
            candidates,
            key=lambda fid: (
                len(bfs(fid, depth)),
                len(outgoing[fid]),
                bool(by_id[fid]['is_entry']),
            ),
        )

    dist = bfs(root, max(1, depth))
    if len(dist) < 2:
        return {
            'mode': 'flow',
            'project': {'id': project_id, 'name': project_name},
            'nodes': [root_node], 'edges': [],
            'truncated': False,
            'message': 'Kökten ilerleyen çağrı akışı bulunamadı.',
            'stats': {**empty_stats, 'calls': len(calls), 'roots': [root],
                      'centers': [root]},
        }

    forward = sorted(
        (u, v) for u, targets in outgoing.items() if u in dist
        for v in targets if v in dist and dist[v] == dist[u] + 1
    )

    # Ana yol: katmanlar arası en uzun zincir (DP, artan derinlik sırası).
    preds = defaultdict(list)
    for u, v in forward:
        preds[v].append(u)
    best_len = {root: 1}
    best_pred = {}
    for node in sorted(dist, key=lambda f: (dist[f], f)):
        if node == root:
            continue
        cand = [(best_len[p], p) for p in preds.get(node, ()) if p in best_len]
        if cand:
            length, pred = max(cand)
            best_len[node] = length + 1
            best_pred[node] = pred
    endpoint = max(best_len, key=lambda f: (best_len[f], dist[f], -f))
    main_path = []
    node = endpoint
    while True:
        main_path.append(node)
        if node == root or node not in best_pred:
            break
        node = best_pred[node]
    main_path.reverse()
    main_set = set(main_path)
    main_edges = {(main_path[i], main_path[i + 1]) for i in range(len(main_path) - 1)}

    def total_degree(fid):
        return len(outgoing.get(fid, ())) + len(incoming.get(fid, ()))

    # Seçim katman katman fan-out ile şişmesin diye BFS ağacı gibi genişler:
    # her düğüm en fazla 3 çocuğu (önce ana yol çocuğu) akışa girer.
    selected = set(main_path)
    queue = deque([root])
    queued = {root}
    expanded = set()
    while queue and len(selected) < limit:
        node = queue.popleft()
        queued.discard(node)
        if node in expanded:
            continue
        expanded.add(node)
        children = [
            v for v in outgoing.get(node, ())
            if v in dist and dist[v] == dist[node] + 1
        ]
        children.sort(key=lambda v: ((node, v) not in main_edges,
                                     -total_degree(v), v))
        for child in children[:3]:
            if child not in selected:
                if len(selected) >= limit:
                    break
                selected.add(child)
            if child not in expanded and child not in queued:
                queue.append(child)
                queued.add(child)

    nodes = []
    for fid in sorted(selected, key=lambda f: (dist[f], _function_label(by_id[f]).lower(), f)):
        row = by_id[fid]
        nodes.append({
            'id': f'fn:{fid}',
            'label': _function_label(row),
            'type': 'entry' if row['is_entry'] else ('external' if row['is_external'] else 'function'),
            'parent': None,
            'meta': {
                'function_id': fid,
                'depth': dist[fid],
                'is_root': fid == root,
                'is_center': fid == root,
                'is_main_path': fid in main_set,
                'is_service_entry': bool(
                    fid == root and _is_service_name(
                        row['class_name'] or row['function_name'])),
                'function_type': row['package_name'],
                'summary': _summary_excerpt(row['ai_summary']),
                'is_entry': bool(row['is_entry']),
                'is_external': bool(row['is_external']),
                'external_source': row['external_source'],
                'degree': total_degree(fid),
            },
        })

    edges = [
        {
            'source': f'fn:{u}',
            'target': f'fn:{v}',
            'type': call_type.get((u, v)) or 'call',
            'main': (u, v) in main_edges,
        }
        for (u, v) in forward if u in selected and v in selected
    ]

    return {
        'mode': 'flow',
        'project': {'id': project_id, 'name': project_name},
        'nodes': nodes,
        'edges': edges,
        'truncated': len(selected) < len(dist),
        'stats': {
            'functions': len(functions),
            'calls': len(calls),
            'shown_functions': len(selected),
            'edges': len(edges),
            'roots': [root],
            'centers': [root],
            'max_depth': max((dist[f] for f in selected), default=0),
            'main_path_length': len(main_path),
            'reachable': len(dist),
        },
    }

def _build_services(project_id, project_name, limit):
    """Servis odaklı genel bakış: proje -> servisler -> metotlar.

    Servis adayı: adı servis deseni taşıyan sınıflar (`*Service`, `*Servis`,
    `*Skeleton`, `*Client`, `*Worker`, `*Task` vb.), sınıfı boş ama adı
    büyük harfle başlayan eşdeğer fonksiyon grupları ve (aday azsa)
    entry point sınıfları. Amaç projeyi bir bakışta özetlemek: hangi
    servisler var, hangilerinin entry'si var, en yoğun metotları neler.
    """
    functions = _function_rows(project_id)
    root = _root(project_id, project_name)
    if not functions:
        return {
            'mode': 'services',
            'project': {'id': project_id, 'name': project_name},
            'nodes': [root], 'edges': [], 'truncated': False,
            'message': 'Servis çıkarılacak fonksiyon bulunamadı.',
            'stats': {'services': 0, 'service_candidates': 0, 'shown_methods': 0},
        }

    by_id = {row['id']: row for row in functions}
    outgoing = defaultdict(set)
    shown_call_edges = []
    for row in db.execute_query(
        '''SELECT caller_function_id, callee_function_id, call_type
           FROM function_calls WHERE project_id = ?''',
        (project_id,),
    ):
        caller, callee = row['caller_function_id'], row['callee_function_id']
        if caller in by_id and callee in by_id and caller != callee:
            outgoing[caller].add(callee)
            shown_call_edges.append((caller, callee, row['call_type']))

    entities = {}

    def add_entity(label, func_ids, pseudo=False):
        key = _tech_key(label)
        entry = entities.setdefault(key, {
            'label': label, 'func_ids': set(), 'pseudo': pseudo,
        })
        entry['func_ids'].update(func_ids)
        entry['pseudo'] = entry['pseudo'] or pseudo

    by_class = defaultdict(list)
    classless = defaultdict(list)
    for row in functions:
        if row['class_name']:
            by_class[row['class_name']].append(row['id'])
        elif row['function_name'] and row['function_name'][:1].isupper():
            classless[row['function_name']].append(row['id'])

    for class_name, fids in by_class.items():
        if _is_service_name(class_name):
            add_entity(class_name, fids)
    for name, fids in classless.items():
        if _is_service_name(name) or any(by_id[f]['is_entry'] for f in fids):
            add_entity(name, fids, pseudo=True)

    if len(entities) < 3:
        for class_name, fids in by_class.items():
            if any(by_id[f]['is_entry'] for f in fids):
                add_entity(class_name, fids)
        for class_name, fids in sorted(by_class.items(), key=lambda kv: -len(kv[1]))[:5]:
            add_entity(class_name, fids)

    if not entities:
        return {
            'mode': 'services',
            'project': {'id': project_id, 'name': project_name},
            'nodes': [root], 'edges': [], 'truncated': False,
            'message': 'Servis adayı sınıf bulunamadı.',
            'stats': {'services': 0, 'service_candidates': 0, 'shown_methods': 0},
        }

    def entity_score(entry):
        fids = entry['func_ids']
        has_entry = any(by_id[f]['is_entry'] for f in fids)
        out_calls = sum(len(outgoing.get(f, ())) for f in fids)
        return (has_entry, out_calls, len(fids))

    ranked = sorted(entities.values(), key=lambda e: (
        tuple(-v if isinstance(v, int) else not v for v in entity_score(e)),
        e['label'].lower(),
    ))[:limit]

    nodes = [root]
    edges = []
    shown_methods = {}
    method_owner = {}

    def method_node(fid):
        if fid in shown_methods:
            return shown_methods[fid]
        row = by_id[fid]
        node = {
            'id': f'fn:{fid}',
            'label': _function_label(row),
            'type': 'entry' if row['is_entry'] else 'function',
            'parent': None,
            'meta': {
                'function_id': fid,
                'summary': _summary_excerpt(row['ai_summary']),
                'is_entry': bool(row['is_entry']),
                'out_calls': len(outgoing.get(fid, ())),
            },
        }
        shown_methods[fid] = node
        nodes.append(node)
        return node

    entry_services = 0
    for entry in ranked:
        svc_key = _tech_key(entry['label'])
        svc_id = f'svc:{svc_key}'
        has_entry = any(by_id[f]['is_entry'] for f in entry['func_ids'])
        entry_services += 1 if has_entry else 0
        nodes.append({
            'id': svc_id,
            'label': entry['label'],
            'type': 'service',
            'parent': root['id'],
            'meta': {
                'function_count': len(entry['func_ids']),
                'out_calls': sum(len(outgoing.get(f, ())) for f in entry['func_ids']),
                'has_entry': bool(has_entry),
            },
        })
        edges.append({'source': root['id'], 'target': svc_id, 'type': 'contains'})

        fids = entry['func_ids']
        if entry['pseudo'] and len(fids) == 1:
            only = next(iter(fids))
            methods = sorted(outgoing.get(only, ()),
                             key=lambda f: (-len(outgoing.get(f, ())), f))
        else:
            methods = sorted(
                fids,
                key=lambda f: (not by_id[f]['is_entry'],
                               -len(outgoing.get(f, ())), f),
            )
        for fid in methods[:MAX_METHODS_PER_SERVICE]:
            node = method_node(fid)
            if node['parent'] is None:
                node['parent'] = svc_id
                method_owner[fid] = svc_id
            edges.append({'source': svc_id, 'target': node['id'], 'type': 'contains'})

    seen_calls = set()
    for caller, callee, call_type in shown_call_edges:
        if caller in shown_methods and callee in shown_methods:
            if (caller, callee) in seen_calls:
                continue
            seen_calls.add((caller, callee))
            edges.append({
                'source': f'fn:{caller}', 'target': f'fn:{callee}',
                'type': call_type or 'call',
            })

    return {
        'mode': 'services',
        'project': {'id': project_id, 'name': project_name},
        'nodes': nodes, 'edges': edges,
        'truncated': len(ranked) < len(entities),
        'stats': {
            'services': len(ranked),
            'service_candidates': len(entities),
            'shown_methods': len(shown_methods),
            'entry_services': entry_services,
        },
    }

def _tech_key(text):
    return re.sub(r'[^a-z0-9]+', '', str(text or '').translate(_TR_MAP).lower())


def _tech_evidence(text):
    """Metinden teknoloji eşleştirmesi için token'lar ve import hedefleri."""
    lowered = str(text or '').translate(_TR_MAP).lower()
    tokens = re.findall(r'[a-z0-9]+', lowered)
    targets = [_tech_key(target) for target in _import_targets(text)]
    return tokens, targets


def _matches_tech(key, tokens, targets):
    # Alt dize eşleştirmesi 'express' -> 'expression' gibi yanlış pozitifler
    # veriyor; yalnızca tam token, import hedefi veya nokta/dashli parçaların
    # tamamı eşleşirse teknoloji sayılır.
    needle = _tech_key(key)
    if needle in targets or needle in tokens:
        return True
    parts = [part for part in re.split(r'[^a-z0-9]+', str(key).lower()) if part]
    return len(parts) > 1 and all(part in tokens for part in parts)


def _build_technology(project_id, project_name, limit):
    files = [dict(row) for row in db.execute_query(
        '''SELECT id, file_path, file_name, language,
                  substr(COALESCE(content, ''), 1, 20000) AS content
           FROM source_files WHERE project_id = ? ORDER BY file_path''',
        (project_id,),
    )]
    packages = [dict(row) for row in db.execute_query(
        '''SELECT DISTINCT package_name FROM functions
           WHERE project_id = ? AND package_name IS NOT NULL AND package_name != '' ''',
        (project_id,),
    )]

    found = defaultdict(lambda: {'files': set(), 'evidence': Counter()})

    def add(category, label, file_id, evidence):
        entry = found[(category, label)]
        if file_id is not None:
            entry['files'].add(file_id)
        entry['evidence'][evidence] += 1

    for row in files:
        language = (row['language'] or '').lower()
        if language in _LANGUAGE_LABELS:
            add('Diller', _LANGUAGE_LABELS[language], row['id'], 'dosya')
        # Tüm dosya metnini taramak lisans yorumlarında 'express' veya IDE
        # ayarlarında 'vue' gibi yanlış pozitifler üretiyor. Teknoloji kanıtı
        # importlar, dosya yolu ve package adıdır.
        imports = ' '.join(_import_targets(row['content']))
        tokens, targets = _tech_evidence(
            f"{imports} {row['file_path'] or ''} {row['file_name'] or ''}"
        )
        for key, (category, label) in _TECHNOLOGIES.items():
            if _matches_tech(key, tokens, targets):
                add(category, label, row['id'], 'import')

    for package in packages:
        package_name = package['package_name']
        tokens, targets = _tech_evidence(package_name)
        for key, (category, label) in _TECHNOLOGIES.items():
            if _matches_tech(key, tokens, targets):
                add(category, label, None, 'package_name')

    if not found:
        return {
            'mode': 'technology',
            'project': {'id': project_id, 'name': project_name},
            'nodes': [_root(project_id, project_name)], 'edges': [],
            'truncated': False,
            'message': 'Teknoloji izi bulunamadı (dil, import veya package bilgisi yok).',
            'stats': {'files': len(files), 'technologies': 0, 'categories': 0},
        }

    ranked = sorted(found.items(), key=lambda item: (-len(item[1]['files']), item[0][1]))
    ranked = ranked[:limit]
    nodes = [_root(project_id, project_name)]
    edges = []
    category_nodes = {}
    tech_count = 0

    for (category, label), info in ranked:
        cat_key = _tech_key(category)
        cat_id = f'cat:{cat_key}'
        if cat_id not in category_nodes:
            category_nodes[cat_id] = {
                'id': cat_id, 'label': category, 'type': 'category',
                'parent': nodes[0]['id'], 'meta': {'count': 0},
            }
            nodes.append(category_nodes[cat_id])
            edges.append({'source': nodes[0]['id'], 'target': cat_id, 'type': 'contains'})
        tech_id = f'tech:{cat_key}:{_tech_key(label)}'
        nodes.append({
            'id': tech_id, 'label': label, 'type': 'technology',
            'parent': cat_id,
            'meta': {
                'file_count': len(info['files']),
                'evidence': dict(info['evidence']),
            },
        })
        edges.append({'source': cat_id, 'target': tech_id, 'type': 'contains'})
        category_nodes[cat_id]['meta']['count'] += 1
        tech_count += 1

    return {
        'mode': 'technology',
        'project': {'id': project_id, 'name': project_name},
        'nodes': nodes, 'edges': edges,
        'truncated': len(found) > len(ranked),
        'stats': {'files': len(files), 'technologies': tech_count,
                  'categories': len(category_nodes)},
    }


def _package_key(package_name, file_path):
    package = (package_name or '').strip()
    if package:
        return package.rsplit('.', 1)[0] or package
    path = (file_path or '').replace('\\', '/')
    directory = os.path.dirname(path).strip('/')
    return directory or '(kök)'


def _import_targets(content):
    targets = []
    for pattern in _IMPORT_PATTERNS:
        for match in pattern.finditer(str(content or '')):
            target = match.group(1).strip().strip('"\'')
            if target and target not in targets:
                targets.append(target)
    return targets


def _build_modules(project_id, project_name, limit):
    files = [dict(row) for row in db.execute_query(
        '''SELECT id, file_path, file_name, language,
                  substr(COALESCE(content, ''), 1, 20000) AS content
           FROM source_files WHERE project_id = ? ORDER BY file_path''',
        (project_id,),
    )]
    functions = [dict(row) for row in db.execute_query(
        '''SELECT file_id, package_name, class_name FROM functions WHERE project_id = ?''',
        (project_id,),
    )]

    file_by_id = {row['id']: row for row in files}
    class_to_file = {}
    package_to_file = {}
    for row in functions:
        if row['class_name'] and row['file_id'] in file_by_id:
            class_to_file[row['class_name'].split('.')[-1]] = row['file_id']
        if row['package_name'] and row['file_id'] in file_by_id:
            package_to_file.setdefault(row['package_name'], row['file_id'])

    stem_to_file = {}
    for row in files:
        stem = os.path.splitext(os.path.basename(row['file_path'] or ''))[0]
        if stem:
            stem_to_file.setdefault(stem, row['id'])
        stem_to_file.setdefault(row['file_path'], row['id'])

    def resolve(target):
        key = target.split('.')[-1].replace('\\', '/').split('/')[-1]
        if target in package_to_file:
            return package_to_file[target], None
        if target in stem_to_file:
            return stem_to_file[target], None
        if key in stem_to_file:
            return stem_to_file[key], None
        if key in class_to_file:
            return class_to_file[key], None
        return None, target.split('/')[0] if '/' in target else target

    file_nodes = {}
    local_edges = defaultdict(set)
    external_edges = defaultdict(set)
    external_labels = {}
    package_names = set()

    for row in files:
        file_id = f"file:{row['id']}"
        package = _package_key(None, row['file_path'])
        package_names.add(package)
        file_nodes[file_id] = {
            'id': file_id,
            'label': row['file_name'] or os.path.basename(row['file_path'] or ''),
            'type': 'file', 'parent': f'project:{project_id}',
            'meta': {'file_id': row['id'], 'language': row['language'],
                     'file_path': row['file_path'], 'package': package},
        }
        for target in _import_targets(row['content']):
            local_id, external = resolve(target)
            if local_id is not None and local_id != row['id']:
                local_edges[file_id].add(f'file:{local_id}')
            elif external:
                ext_id = f'module:{_tech_key(external)}'
                external_labels.setdefault(ext_id, external)
                external_edges[file_id].add(ext_id)

    # Sade görünüm: dosya sıralamasında yerel ilişkiler öncelikli; grafa
    # yalnızca gösterilen dosyalar arası yerel importlar ve standart
    # kütüphane olmayan, en sık harici modüller girer. `java.io.*` gibi
    # her dosyada geçen stdlib importları çizgi gürültüsüdür, elenir.
    local_degree = Counter()
    for source, targets in local_edges.items():
        local_degree[source] += len(targets)
        for target in targets:
            local_degree[target] += 1
    total_degree = Counter()
    for edges_map in (local_edges, external_edges):
        for source, targets in edges_map.items():
            total_degree[source] += len(targets)
            for target in targets:
                total_degree[target] += 1
    ranked_files = sorted(
        file_nodes,
        key=lambda fid: (-local_degree[fid], -total_degree[fid], fid),
    )
    shown = ranked_files[:limit]
    shown_set = set(shown)

    external_counts = Counter()
    for source in shown:
        for target in external_edges.get(source, ()):
            if not external_labels[target].lower().startswith(_STDLIB_PREFIXES):
                external_counts[target] += 1
    shown_externals = [ext_id for ext_id, _ in
                       sorted(external_counts.items(), key=lambda kv: (-kv[1], kv[0]))
                       [:MAX_MODULE_EXTERNALS]]
    visible = shown_set | set(shown_externals)
    has_imports = bool(local_edges or external_edges)

    root_id = f'project:{project_id}'
    nodes = [_root(project_id, project_name)]
    edges = []
    for fid in shown:
        nodes.append(file_nodes[fid])
        edges.append({'source': root_id, 'target': fid, 'type': 'contains'})
    for ext_id in shown_externals:
        nodes.append({
            'id': ext_id, 'label': external_labels[ext_id], 'type': 'module',
            'parent': root_id, 'meta': {'import_count': external_counts[ext_id]},
        })
        edges.append({'source': root_id, 'target': ext_id, 'type': 'contains'})
    import_count = 0
    for source in shown:
        targets = set(local_edges.get(source, ())) | set(external_edges.get(source, ()))
        for target in sorted(targets):
            if target in visible:
                edges.append({'source': source, 'target': target, 'type': 'import'})
                import_count += 1

    return {
        'mode': 'modules',
        'project': {'id': project_id, 'name': project_name},
        'nodes': nodes, 'edges': edges,
        'truncated': len(shown) < len(file_nodes) or len(shown_externals) < len(external_counts),
        'message': None if has_imports else 'Dosya/paket import ilişkisi bulunamadı.',
        'stats': {'files': len(files), 'packages': len(package_names),
                  'shown_files': len(shown), 'imports': import_count,
                  'total_imports': (sum(len(v) for v in local_edges.values())
                                    + sum(len(v) for v in external_edges.values())),
                  'external_modules': len(shown_externals)},
    }


def _build_concepts(project_id, project_name, limit):
    rows = db.execute_query(
        '''SELECT id, function_name, class_name, ai_summary
           FROM functions
           WHERE project_id = ?
             AND ai_summary IS NOT NULL
             AND TRIM(ai_summary) != ''
             AND ai_summary NOT LIKE 'Error:%'
             AND ai_summary NOT LIKE '⚠️%'
           ORDER BY id''',
        (project_id,),
    )
    rows = [dict(row) for row in rows]
    root = _root(project_id, project_name)

    if not rows:
        return {
            'mode': 'concepts', 'project': {'id': project_id, 'name': project_name},
            'nodes': [root], 'edges': [], 'truncated': False,
            'message': 'Kavram haritası için AI özeti bulunan fonksiyon yok.',
            'stats': {'functions_with_summary': 0, 'concepts': 0},
        }

    token_functions = defaultdict(set)
    token_tf = Counter()
    token_surface = defaultdict(Counter)
    function_tokens = {}
    for row in rows:
        # Yalnızca özet metni: sınıf/fonksiyon adları `StringBuffer`,
        # `getHostName` gibi tanıtıcıları kavram sanmaya yol açıyordu.
        counts = Counter()
        for key, original in _tokens(row['ai_summary'] or ''):
            counts[key] += 1
            token_surface[key][original] += 1
        function_tokens[row['id']] = counts
        for key, count in counts.items():
            token_functions[key].add(row['id'])
            token_tf[key] += count

    total = len(rows)
    # Az fonksiyonda 2, büyüdükçe daha sık tekrar eden terimler kavram olur;
    # yarıdan fazlasında geçen terim ayırt edici değildir.
    min_df = 2 if total < 50 else max(3, min(8, total // 100))
    scored = []
    for key, function_set in token_functions.items():
        df = len(function_set)
        if df < min_df or (total >= 20 and df > total * 0.5):
            continue
        idf = math.log((total + 1) / (df + 1)) + 1.0
        scored.append((math.log1p(token_tf[key]) * idf, key, df))
    scored.sort(reverse=True)
    selected = scored[:limit]
    row_by_id = {row['id']: row for row in rows}

    nodes = [root]
    edges = []
    function_nodes = {}
    for score, key, df in selected:
        concept_id = f'concept:{key}'
        nodes.append({
            'id': concept_id, 'label': token_surface[key].most_common(1)[0][0],
            'type': 'concept', 'parent': root['id'],
            'meta': {'weight': round(score, 2), 'function_count': df},
        })
        edges.append({'source': root['id'], 'target': concept_id, 'type': 'contains'})
        related = sorted(
            token_functions[key],
            key=lambda fid: (-function_tokens[fid].get(key, 0), fid),
        )[:MAX_FUNCTIONS_PER_CONCEPT]
        for function_id in related:
            node_id = f'fn:{function_id}'
            if node_id not in function_nodes:
                row = row_by_id[function_id]
                function_nodes[node_id] = {
                    'id': node_id, 'label': _function_label(row), 'type': 'function',
                    'parent': concept_id,
                    'meta': {'function_id': function_id,
                             'summary': _summary_excerpt(row['ai_summary'])},
                }
                nodes.append(function_nodes[node_id])
            edges.append({'source': concept_id, 'target': node_id, 'type': 'related'})

    return {
        'mode': 'concepts', 'project': {'id': project_id, 'name': project_name},
        'nodes': nodes, 'edges': edges, 'truncated': len(scored) > len(selected),
        'stats': {'functions_with_summary': total, 'concepts': len(selected)},
    }


@bp.route('/project/<int:project_id>/', methods=['GET'])
@check_project_access('read')
def get_mindmap(project_id):
    mode = (request.args.get('mode') or DEFAULT_MODE).strip().lower()
    mode = MODE_ALIASES.get(mode, mode)
    if mode not in MODES:
        return jsonify({'error': f"mode '{', '.join(MODES)}' değerlerinden biri olmalı"}), 400

    project_rows = db.execute_query('SELECT id, name FROM projects WHERE id = ?', (project_id,))
    if not project_rows:
        return jsonify({'error': 'Proje bulunamadı'}), 404
    project_name = project_rows[0]['name']

    try:
        if mode == 'services':
            limit = _clamp(request.args.get('limit', type=int),
                           DEFAULT_SERVICE_LIMIT, 5, 20)
            payload = _build_services(project_id, project_name, limit)
        elif mode == 'flow':
            limit = _clamp(request.args.get('limit', type=int),
                           DEFAULT_FLOW_NODES, 5, 40)
            depth = _clamp(request.args.get('depth', type=int), DEFAULT_FLOW_DEPTH, 1, 6)
            payload = _build_flow(project_id, project_name, limit, depth,
                                  request.args.get('focus'))
        elif mode == 'technology':
            limit = _clamp(request.args.get('limit', type=int),
                           DEFAULT_TECHNOLOGY_NODES, 5, 30)
            payload = _build_technology(project_id, project_name, limit)
        elif mode == 'modules':
            limit = _clamp(request.args.get('limit', type=int),
                           DEFAULT_MODULE_FILES, 5, 25)
            payload = _build_modules(project_id, project_name, limit)
        else:
            limit = _clamp(request.args.get('limit', type=int), DEFAULT_CONCEPT_LIMIT, 5, 20)
            payload = _build_concepts(project_id, project_name, limit)
        return jsonify(payload), 200
    except Exception as exc:  # pragma: no cover - beklenmeyen DB/veri hatası
        return jsonify({'error': str(exc)}), 500
