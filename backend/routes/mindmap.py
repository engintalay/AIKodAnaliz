"""Mind map verisi: kod yapısı ve AI özetlerinden kavram haritası.

GELIS45: Proje detayında "Mind Map" sekmesi için iki mod.
- structure: proje -> paket/klasör -> dosya -> sınıf -> fonksiyon
- concepts : mevcut ai_summary metinlerinden anahtar kavramlar (yeni AI çağrısı yok)
"""
import math
import os
import re
from collections import Counter, defaultdict

from flask import Blueprint, jsonify, request

from backend.database import db
from backend.permission_manager import check_project_access

bp = Blueprint('mindmap', __name__, url_prefix='/api/mindmap')

MAX_STRUCTURE_NODES = 1200
MAX_FUNCTIONS_PER_PARENT = 30
DEFAULT_CONCEPT_LIMIT = 30
MAX_FUNCTIONS_PER_CONCEPT = 8

_TR_MAP = str.maketrans('çğıöşüÇĞİÖŞÜ', 'cgiosuCGIOSU')

# Türkçe + İngilizce + kod terimleri. Kavram olabilecek alan sözcükleri
# (kullanıcı, yetki, proje, rapor, token ...) bilinçli olarak listede değil.
_STOPWORDS = {
    # Türkçe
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
    # İngilizce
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
    # AI özet şablonu (1. Fonksiyonun görevi / 2. Parametreler ve amaçları ...)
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
    'ragmen', 'hem', 'ya', 'dir', 'dir', 'dur', 'dur', 'tir', 'tir',
    'tur', 'tur', 'description', 'summary', 'input', 'output', 'type',
    'types', 'name', 'names', 'integer', 'boolean', 'side', 'effects',
    'notes', 'purpose', 'parameters', 'returns',
    'lar', 'ler',
    'metot', 'metodu', 'metotlar', 'metotlari', 'metotlarin', 'metotlarini',
    'method', 'methods', 'fonksiyon', 'fonksiyonu', 'fonksiyonlar',
    'fonksiyonlari', 'sinif', 'sinifi', 'siniflar', 'class', 'classes',
    'kullanir', 'kullanarak', 'cagirir', 'cagirilarak', 'doner', 'donuyor',
    'alir', 'verir', 'yapar', 'eder', 'olur', 'olan', 'olup', 'ise',
}

# Türkçe çekim ekleri: yalnızca eşleştirme anahtarını sadeleştirmek için.
# Yüzey biçimi (etiket) korunur.
_SUFFIXES = (
    'larindan', 'lerinden', 'larinin', 'lerinin', 'sindan', 'sinden',
    'larin', 'lerin', 'lari', 'leri', 'lar', 'ler', 'inin', 'nun', 'nin',
    'dan', 'den', 'tan', 'ten', 'nda', 'nde', 'ini', 'unu', 'yla', 'yle',
    'dir', 'dur', 'tir', 'tur', 'lik', 'luk', 'siz', 'suz', 'in', 'un',
    'da', 'de', 'ta', 'te', 'ya', 'ye', 'yi', 'yu', 'si', 'su',
)


def _stem(token):
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[:-len(suffix)]
    return token


def _tokens(text):
    """(eşleştirme_anahtarı, orijinal_terim) çiftleri üretir."""
    if not text:
        return
    for match in _TOKEN_RE.finditer(str(text)):
        original = match.group(0)
        normalized = original.translate(_TR_MAP).lower()
        if normalized.isdigit():
            continue
        stemmed = _stem(normalized)
        if normalized in _STOPWORDS or stemmed in _STOPWORDS:
            continue
        if len(stemmed) < 3:
            continue
        yield stemmed, original

_TOKEN_RE = re.compile(r'[A-Za-zÇĞİÖŞÜçğıöşü0-9_]{3,}')


def _tokens(text):
    """(normalize_terim, orijinal_terim) çiftleri üretir."""
    if not text:
        return
    for match in _TOKEN_RE.finditer(str(text)):
        original = match.group(0)
        normalized = original.translate(_TR_MAP).lower()
        if normalized in _STOPWORDS or normalized.isdigit():
            continue
        if len(normalized) < 3:
            continue
        yield normalized, original


def _package_key(package_name, file_path):
    package = (package_name or '').strip()
    if package:
        return package
    path = (file_path or '').replace('\\', '/')
    directory = os.path.dirname(path).strip('/')
    return directory or '(kök)'


def _function_label(function_name, class_name):
    name = function_name or '(isimsiz)'
    if class_name:
        return f'{class_name}.{name}'
    return name


def _summary_excerpt(summary, limit=240):
    text = (summary or '').strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + '…'


def _build_structure(project_id, project_name, max_nodes, include_functions=True):
    files = db.execute_query(
        '''SELECT id, file_path, file_name, language
           FROM source_files WHERE project_id = ? ORDER BY file_path''',
        (project_id,),
    )
    functions = db.execute_query(
        '''SELECT id, file_id, function_name, function_type, class_name,
                  package_name, ai_summary, is_external
           FROM functions WHERE project_id = ?
           ORDER BY file_id, class_name, function_name''',
        (project_id,),
    )
    entry_rows = db.execute_query(
        'SELECT function_id FROM entry_points WHERE project_id = ?',
        (project_id,),
    )
    entry_ids = {row[0] for row in entry_rows}

    root_id = f'project:{project_id}'
    nodes = [{
        'id': root_id,
        'label': project_name or f'Proje #{project_id}',
        'type': 'project',
        'parent': None,
        'meta': {'project_id': project_id},
    }]
    edges = []

    package_nodes = {}
    file_nodes = {}
    class_nodes = {}
    parent_groups = defaultdict(list)
    file_function_counts = Counter()

    for row in files:
        file_id = row['id']
        package_key = _package_key(None, row['file_path'])
        package_id = f'pkg:{package_key}'
        if package_id not in package_nodes:
            package_nodes[package_id] = {
                'id': package_id,
                'label': package_key,
                'type': 'package',
                'parent': root_id,
                'meta': {'count': 0},
            }
            nodes.append(package_nodes[package_id])
            edges.append({'source': root_id, 'target': package_id})

        file_id_str = f'file:{file_id}'
        file_nodes[file_id_str] = {
            'id': file_id_str,
            'label': row['file_name'] or os.path.basename(row['file_path'] or ''),
            'type': 'file',
            'parent': package_id,
            'meta': {
                'file_id': file_id,
                'language': row['language'],
                'function_count': 0,
            },
        }
        nodes.append(file_nodes[file_id_str])
        edges.append({'source': package_id, 'target': file_id_str})
        package_nodes[package_id]['meta']['count'] += 1

    for row in functions:
        file_id = row['file_id']
        file_id_str = f'file:{file_id}'
        if file_id_str not in file_nodes:
            # Fonksiyonun dosyası source_files'ta yoksa yine de göstermeye çalış.
            file_id_str = f'file:{file_id}'
            file_nodes[file_id_str] = {
                'id': file_id_str,
                'label': f'Dosya #{file_id}',
                'type': 'file',
                'parent': root_id,
                'meta': {'file_id': file_id, 'language': None, 'function_count': 0},
            }
            nodes.append(file_nodes[file_id_str])
            edges.append({'source': root_id, 'target': file_id_str})

        class_name = (row['class_name'] or '').strip()
        if class_name:
            class_id = f'class:{file_id}:{class_name}'
            if class_id not in class_nodes:
                class_nodes[class_id] = {
                    'id': class_id,
                    'label': class_name,
                    'type': 'class',
                    'parent': file_id_str,
                    'meta': {'count': 0},
                }
                nodes.append(class_nodes[class_id])
                edges.append({'source': file_id_str, 'target': class_id})
            parent_id = class_id
        else:
            parent_id = file_id_str

        parent_groups[parent_id].append(row)
        file_function_counts[file_id_str] += 1

    for file_id_str, count in file_function_counts.items():
        if file_id_str in file_nodes:
            file_nodes[file_id_str]['meta']['function_count'] = count

    structural_count = len(nodes)
    budget = max(20, max_nodes - structural_count)
    per_parent = max(3, budget // max(1, len(parent_groups)))
    shown_functions = 0
    total_functions = len(functions)

    if include_functions:
        for parent_id, rows in parent_groups.items():
            keep = rows[:per_parent]
            for row in keep:
                function_id = row['id']
                node_id = f'fn:{function_id}'
                nodes.append({
                    'id': node_id,
                    'label': _function_label(row['function_name'], row['class_name']),
                    'type': 'function',
                    'parent': parent_id,
                    'meta': {
                        'function_id': function_id,
                        'function_type': row['function_type'],
                        'summary': _summary_excerpt(row['ai_summary']),
                        'is_entry': function_id in entry_ids,
                        'is_external': bool(row['is_external']),
                    },
                })
                edges.append({'source': parent_id, 'target': node_id})
                shown_functions += 1

            omitted = len(rows) - len(keep)
            if omitted > 0:
                more_id = f'more:{parent_id}'
                nodes.append({
                    'id': more_id,
                    'label': f'+{omitted} fonksiyon',
                    'type': 'more',
                    'parent': parent_id,
                    'meta': {'omitted': omitted},
                })
                edges.append({'source': parent_id, 'target': more_id})

    truncated = len(nodes) > max_nodes or (include_functions and shown_functions < total_functions)
    if len(nodes) > max_nodes:
        # Son çare: fazla düğümleri at, kenarları görünür düğümlerle sınırla.
        nodes = nodes[:max_nodes]
        visible = {node['id'] for node in nodes}
        edges = [
            edge for edge in edges
            if edge['source'] in visible and edge['target'] in visible
        ]

    return {
        'mode': 'structure',
        'project': {'id': project_id, 'name': project_name},
        'nodes': nodes,
        'edges': edges,
        'truncated': truncated,
        'include_functions': include_functions,
        'stats': {
            'files': len(files),
            'functions': total_functions,
            'shown_functions': shown_functions,
            'packages': len(package_nodes),
            'classes': len(class_nodes),
        },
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

    root_id = f'project:{project_id}'
    nodes = [{
        'id': root_id,
        'label': project_name or f'Proje #{project_id}',
        'type': 'project',
        'parent': None,
        'meta': {'project_id': project_id},
    }]
    edges = []

    if not rows:
        return {
            'mode': 'concepts',
            'project': {'id': project_id, 'name': project_name},
            'nodes': nodes,
            'edges': edges,
            'truncated': False,
            'message': 'Kavram haritası için AI özeti bulunan fonksiyon yok.',
            'stats': {'functions_with_summary': 0, 'concepts': 0},
        }

    token_functions = defaultdict(set)
    token_tf = Counter()
    token_surface = defaultdict(Counter)
    function_tokens = {}

    for row in rows:
        function_id = row['id']
        summary = row['ai_summary'] or ''
        name_text = f"{row['class_name'] or ''} {row['function_name'] or ''}"
        counts = Counter()
        for normalized, original in _tokens(summary):
            counts[normalized] += 1
            token_surface[normalized][original] += 1
        for normalized, original in _tokens(name_text):
            # İsim/sınıf geçen terimler kavram olmaya daha yatkın.
            counts[normalized] += 2
            token_surface[normalized][original] += 1
        function_tokens[function_id] = counts
        for normalized, count in counts.items():
            token_functions[normalized].add(function_id)
            token_tf[normalized] += count

    total_functions = len(rows)
    scored = []
    for normalized, function_set in token_functions.items():
        df = len(function_set)
        if df < 2:
            continue
        # Neredeyse tüm özetlerde geçen terimler şablon/gürültüdür.
        if total_functions >= 20 and df > total_functions * 0.85:
            continue
        idf = math.log((total_functions + 1) / (df + 1)) + 1.0
        score = math.log1p(token_tf[normalized]) * idf
        scored.append((score, normalized, df))
    scored.sort(reverse=True)

    selected = scored[:limit]
    function_nodes = {}
    concept_count = 0

    for score, normalized, df in selected:
        concept_id = f'concept:{normalized}'
        label = token_surface[normalized].most_common(1)[0][0]
        nodes.append({
            'id': concept_id,
            'label': label,
            'type': 'concept',
            'parent': root_id,
            'meta': {
                'weight': round(score, 2),
                'function_count': df,
            },
        })
        edges.append({'source': root_id, 'target': concept_id})
        concept_count += 1

        related = sorted(
            token_functions[normalized],
            key=lambda fid: (-function_tokens[fid].get(normalized, 0), fid),
        )[:MAX_FUNCTIONS_PER_CONCEPT]

        for function_id in related:
            node_id = f'fn:{function_id}'
            if node_id not in function_nodes:
                row = next(r for r in rows if r['id'] == function_id)
                function_nodes[node_id] = {
                    'id': node_id,
                    'label': _function_label(row['function_name'], row['class_name']),
                    'type': 'function',
                    # Aynı fonksiyon birden çok kavrama bağlanabilir; ağaç
                    # görünümü için ilk kavramı ebeveyn olarak seçiyoruz.
                    'parent': concept_id,
                    'meta': {
                        'function_id': function_id,
                        'summary': _summary_excerpt(row['ai_summary']),
                    },
                }
                nodes.append(function_nodes[node_id])
            edges.append({'source': concept_id, 'target': node_id})

    return {
        'mode': 'concepts',
        'project': {'id': project_id, 'name': project_name},
        'nodes': nodes,
        'edges': edges,
        'truncated': len(scored) > len(selected),
        'stats': {
            'functions_with_summary': total_functions,
            'concepts': concept_count,
        },
    }


@bp.route('/project/<int:project_id>/', methods=['GET'])
@check_project_access('read')
def get_mindmap(project_id):
    mode = (request.args.get('mode') or 'structure').strip().lower()
    if mode not in ('structure', 'concepts'):
        return jsonify({'error': "mode 'structure' veya 'concepts' olmalı"}), 400

    project_rows = db.execute_query(
        'SELECT id, name FROM projects WHERE id = ?',
        (project_id,),
    )
    if not project_rows:
        return jsonify({'error': 'Proje bulunamadı'}), 404
    project_name = project_rows[0]['name']

    try:
        if mode == 'concepts':
            limit = request.args.get('limit', default=DEFAULT_CONCEPT_LIMIT, type=int)
            limit = max(5, min(60, limit or DEFAULT_CONCEPT_LIMIT))
            payload = _build_concepts(project_id, project_name, limit)
        else:
            max_nodes = request.args.get('max_nodes', default=MAX_STRUCTURE_NODES, type=int)
            max_nodes = max(50, min(3000, max_nodes or MAX_STRUCTURE_NODES))
            include_functions = request.args.get('include_functions', default='0') in ('1', 'true', 'yes')
            payload = _build_structure(project_id, project_name, max_nodes, include_functions)
        return jsonify(payload), 200
    except Exception as exc:  # pragma: no cover - beklenmeyen DB/veri hatası
        return jsonify({'error': str(exc)}), 500
