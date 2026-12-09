"""GELIS4: RAG Index — FTS5 + Embedding-based semantic search.

Two-layer retrieval:
  1. FTS5  — Fast BM25-ranked full-text search (keyword-level)
    2. Embedding (optional) — Cosine-similarity over stored float vectors
                                                         generated via OpenAI-compatible /v1/embeddings
"""
import json
import math
import time
import threading
import re
from typing import Optional

from backend.database import db
from backend.logger import logger
from config.config import (
    LMSTUDIO_API_URL,
    AI_API_KEY,
    EMBEDDING_MODEL as DEFAULT_EMBEDDING_MODEL,
)

# Default embedding model (used when ai_settings has no configured value).
EMBEDDING_MODEL = DEFAULT_EMBEDDING_MODEL
EMBEDDING_DIM = 768          # nomic-embed-text-v1.5 output dim (informational)

# Runtime cache for AI provider settings and embedding capability detection.
_RUNTIME_SETTINGS_CACHE = {
    'expires_at': 0.0,
    'value': None,
}
_EMBEDDING_CAPABILITY_CACHE = {}
_CACHE_LOCK = threading.Lock()


def _get_runtime_ai_settings() -> dict:
    """Resolve provider/API URL/API keys + embedding config from ai_settings
    with a short-lived cache."""
    now = time.time()
    with _CACHE_LOCK:
        cached = _RUNTIME_SETTINGS_CACHE.get('value')
        if cached and _RUNTIME_SETTINGS_CACHE.get('expires_at', 0) > now:
            return dict(cached)

    cfg = {
        'provider': 'lmstudio',
        'api_url': (LMSTUDIO_API_URL or 'http://localhost:1234/v1').rstrip('/'),
        'api_key': AI_API_KEY or '',
        'embedding_api_url': '',
        'embedding_model': DEFAULT_EMBEDDING_MODEL,
        'embedding_api_key': '',
    }
    try:
        rows = db.execute_query(
            '''SELECT setting_name, setting_value
               FROM ai_settings
               WHERE setting_name IN (
                   'provider', 'api_url', 'api_key',
                   'embedding_api_url', 'embedding_model', 'embedding_api_key'
               )'''
        )
        for row in rows or []:
            payload = dict(row)
            name = payload.get('setting_name')
            value = (payload.get('setting_value') or '').strip()
            if name in ('provider', 'embedding_model') and value:
                cfg[name] = value.lower() if name == 'provider' else value
            elif name in ('api_url', 'embedding_api_url') and value:
                cfg[name] = value.rstrip('/')
            elif name in ('api_key', 'embedding_api_key'):
                cfg[name] = value
    except Exception as e:
        logger.debug(f"Runtime AI settings fallback used: {e}")

    with _CACHE_LOCK:
        _RUNTIME_SETTINGS_CACHE['value'] = dict(cfg)
        _RUNTIME_SETTINGS_CACHE['expires_at'] = now + 5.0
    return cfg


def _resolve_embedding_config(overrides: Optional[dict] = None) -> dict:
    """Resolve effective embedding endpoint: {api_url, model, api_key}.

    Rules:
      - embedding_api_url empty  -> chat provider's api_url is used.
      - embedding_model empty    -> DEFAULT_EMBEDDING_MODEL is used.
      - embedding_api_key empty  -> if embedding runs on the SAME server as chat,
        the chat api_key is reused; on a DIFFERENT server no auth is sent
        (the chat key is never leaked to another host).

    Optional `overrides` (from the settings-test UI) win over stored settings.
    """
    cfg = _get_runtime_ai_settings()
    overrides = overrides or {}

    chat_url = (cfg.get('api_url') or LMSTUDIO_API_URL or '').rstrip('/')
    emb_url = (overrides.get('embedding_api_url') or cfg.get('embedding_api_url') or '').strip().rstrip('/')
    model = (overrides.get('embedding_model') or cfg.get('embedding_model') or DEFAULT_EMBEDDING_MODEL).strip()

    api_key = (overrides.get('embedding_api_key') or cfg.get('embedding_api_key') or '').strip()
    if not api_key and not emb_url:
        # Same server as chat -> reuse chat api key.
        # ('api_key' may be passed by the settings-test UI; otherwise DB value.)
        api_key = ((overrides.get('api_key') if 'api_key' in overrides else cfg.get('api_key')) or '').strip()

    return {'api_url': emb_url or chat_url, 'model': model, 'api_key': api_key}


def get_embedding_model() -> str:
    """Configured embedding model name (for writers that store model_name)."""
    return _resolve_embedding_config()['model']


def _embedding_headers(api_key: str) -> dict:
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    return headers


def _mark_embedding_capability(api_url: str, model: str, available: bool):
    ttl = 300.0 if available else 180.0
    with _CACHE_LOCK:
        _EMBEDDING_CAPABILITY_CACHE[(api_url, model)] = {
            'available': available,
            'expires_at': time.time() + ttl,
        }


def _is_embedding_temporarily_disabled(api_url: str, model: str) -> bool:
    with _CACHE_LOCK:
        info = _EMBEDDING_CAPABILITY_CACHE.get((api_url, model))
        if not info:
            return False
        if info.get('expires_at', 0) <= time.time():
            return False
        return not bool(info.get('available'))


def _build_fts_match_query(raw_query: str, mode: str = 'AND') -> Optional[str]:
    """Build a safe FTS5 MATCH expression from free-form user input.

    Removes problematic symbols (e.g. '?', ':', operators) and emits
    a quoted-token query joined with `mode` ('AND' or 'OR'). AND is
    precise; OR is the natural-language fallback (bm25 still ranks
    rare terms first).
    """
    q = (raw_query or '').strip()
    if not q:
        return None

    parts = []
    seen = set()

    # Keep quoted phrases as phrase terms after sanitization.
    for phrase in re.findall(r'"([^"]+)"', q):
        clean_phrase = ' '.join(re.findall(r'\w+', phrase, flags=re.UNICODE)).strip()
        if clean_phrase and clean_phrase not in seen:
            seen.add(clean_phrase)
            parts.append(f'"{clean_phrase}"')

    # Remove phrases from the remaining query, then tokenize.
    rest = re.sub(r'"[^"]+"', ' ', q)
    for token in re.findall(r'\w+', rest, flags=re.UNICODE):
        t = token.strip()
        if len(t) < 2:
            continue
        if t in seen:
            continue
        seen.add(t)
        parts.append(f'"{t}"')

    if not parts:
        return None

    if mode == 'OR':
        return ' OR '.join(parts[:10])
    return ' AND '.join(parts[:10])

# ------------------------------------------------------------------
# Cosine similarity (pure-Python, no numpy dependency)
# ------------------------------------------------------------------

def _dot(a: list, b: list) -> float:
    return sum(x * y for x, y in zip(a, b))

def _norm(v: list) -> float:
    return math.sqrt(sum(x * x for x in v))

def cosine_similarity(a: list, b: list) -> float:
    """Return cosine similarity in [0, 1] (clamped)."""
    na, nb = _norm(a), _norm(b)
    if na == 0 or nb == 0:
        return 0.0
    sim = _dot(a, b) / (na * nb)
    return max(0.0, min(1.0, sim))

# ------------------------------------------------------------------
# Embedding API call (OpenAI-compatible /v1/embeddings)
# ------------------------------------------------------------------

def _get_embedding(text: str, session=None) -> Optional[list]:
    """Call OpenAI-compatible /embeddings and return float list or None.

    Endpoint/model/key are resolved from ai_settings (embedding can be a
    separate server from the chat provider).
    """
    import requests
    emb = _resolve_embedding_config()
    api_url, model, api_key = emb['api_url'], emb['model'], emb['api_key']

    if _is_embedding_temporarily_disabled(api_url, model):
        return None

    sess = session or requests.Session()
    body_text = text
    for attempt in range(3):
        try:
            resp = sess.post(
                f"{api_url}/embeddings",
                headers=_embedding_headers(api_key),
                json={"model": model, "input": body_text},
                timeout=30,
            )
            if resp.status_code == 200:
                data = resp.json()
                _mark_embedding_capability(api_url, model, True)
                return data["data"][0]["embedding"]

            # Server token/batch limit (e.g. llama.cpp "input ... too large ...
            # increase the physical batch size"): retry with a shorter text.
            if resp.status_code == 500 and 'too large' in (resp.text or '').lower() and attempt < 2:
                shorter = body_text[:max(200, len(body_text) // 2)]
                if len(shorter) < len(body_text):
                    logger.info(
                        f"Embedding input too large for {api_url}; retrying with {len(shorter)} chars."
                    )
                    body_text = shorter
                    continue

            # Some provider setups do not expose /embeddings at all.
            if resp.status_code in (400, 404, 405, 501):
                _mark_embedding_capability(api_url, model, False)
                logger.info(
                    f"Embeddings unavailable on {api_url} (status {resp.status_code}); "
                    "semantic layer temporarily disabled, lexical fallback will be used."
                )
            else:
                logger.warning(f"Embedding API returned {resp.status_code}: {resp.text[:120]}")
            return None
        except Exception as e:
            logger.warning(f"Embedding request failed: {e}")
            return None
    return None


def test_embedding_config(overrides: Optional[dict] = None) -> dict:
    """Try a sample embedding call with the given (or stored) embedding config.

    Returns {available, model, api_url, dim?, latency_ms, status_code?, error?}.
    Does NOT touch the capability cache — safe to call from a settings test UI.
    """
    import requests
    emb = _resolve_embedding_config(overrides)
    sess = requests.Session()
    sess.trust_env = False
    started = time.time()
    try:
        resp = sess.post(
            f"{emb['api_url']}/embeddings",
            headers=_embedding_headers(emb['api_key']),
            json={"model": emb['model'], "input": "aikodanaliz baglanti testi"},
            timeout=30,
        )
        latency = round((time.time() - started) * 1000)
        if resp.status_code == 200:
            data = resp.json()
            vector = data['data'][0]['embedding']
            return {
                'available': True,
                'model': emb['model'],
                'api_url': emb['api_url'],
                'dim': len(vector),
                'latency_ms': latency,
            }
        return {
            'available': False,
            'model': emb['model'],
            'api_url': emb['api_url'],
            'status_code': resp.status_code,
            'error': (resp.text or '')[:200],
            'latency_ms': latency,
        }
    except Exception as e:
        return {
            'available': False,
            'model': emb['model'],
            'api_url': emb['api_url'],
            'error': str(e),
            'latency_ms': round((time.time() - started) * 1000),
        }

# ------------------------------------------------------------------
# RagIndex class
# ------------------------------------------------------------------

class RagIndex:
    """Manages FTS5 and embedding indexes for the functions table."""

    # Shared progress tracking for background builds
    _build_progress: dict = {}   # project_id → {"total": n, "done": n, "status": "..."}
    _lock = threading.Lock()

    # ----------------------------------------------------------------
    # FTS5 helpers
    # ----------------------------------------------------------------

    @staticmethod
    def build_fts(project_id: Optional[int] = None) -> int:
        """Populate (or refresh) the FTS5 index.
        If project_id is given, only refresh rows for that project.
        Returns number of rows indexed."""
        try:
            if project_id is not None:
                # Remove old entries for this project first
                db.execute_update(
                    '''DELETE FROM fts_functions WHERE function_id IN (
                        SELECT id FROM functions WHERE project_id = ?
                    )''',
                    (project_id,)
                )
                rows = db.execute_query(
                    '''SELECT f.id, f.function_name, f.class_name, f.package_name,
                              f.ai_summary, sf.file_name
                       FROM functions f
                       LEFT JOIN source_files sf ON f.file_id = sf.id
                       WHERE f.project_id = ?''',
                    (project_id,)
                )
            else:
                db.execute_update('DELETE FROM fts_functions', [])
                rows = db.execute_query(
                    '''SELECT f.id, f.function_name, f.class_name, f.package_name,
                              f.ai_summary, sf.file_name
                       FROM functions f
                       LEFT JOIN source_files sf ON f.file_id = sf.id'''
                )

            count = 0
            for row in rows:
                db.execute_update(
                    '''INSERT INTO fts_functions(function_id, function_name, class_name,
                       package_name, ai_summary, file_name) VALUES (?,?,?,?,?,?)''',
                    (
                        row[0],
                        row[1] or '',
                        row[2] or '',
                        row[3] or '',
                        row[4] or '',
                        row[5] or '',
                    )
                )
                count += 1

            logger.info(f"FTS5 index built: {count} functions (project={project_id})")
            return count
        except Exception as e:
            logger.error(f"FTS5 build error: {e}")
            return 0

    # ----------------------------------------------------------------
    # Embedding helpers
    # ----------------------------------------------------------------

    @classmethod
    def build_embeddings_async(
        cls,
        project_id: int,
        user_id: int = None,
        force_rebuild: bool = False,
    ):
        """Start embedding generation in a background thread.

        Default behavior is incremental: only missing/stale embeddings are built.
        Set force_rebuild=True to rebuild all function embeddings for the project.
        """
        key = project_id
        with cls._lock:
            if cls._build_progress.get(key, {}).get('status') == 'running':
                logger.info(f"Embedding build already running for project {project_id}")
                return
            cls._build_progress[key] = {'total': 0, 'done': 0, 'status': 'running', 'started': time.time()}

        def worker():
            try:
                import requests
                session = requests.Session()
                session.trust_env = False

                # Resolve once per build so model_name stays consistent.
                emb_model = _resolve_embedding_config()['model']

                # Get functions that have ai_summary (most informative)
                # Incremental mode: only select rows whose embedding is missing or stale.
                if force_rebuild:
                    rows = db.execute_query(
                        '''SELECT f.id, f.function_name, f.class_name, f.ai_summary, f.signature
                           FROM functions f
                           WHERE f.project_id = ?
                             AND f.ai_summary IS NOT NULL AND f.ai_summary != ""''',
                        (project_id,)
                    )
                else:
                    rows = db.execute_query(
                        '''SELECT f.id, f.function_name, f.class_name, f.ai_summary, f.signature
                           FROM functions f
                           LEFT JOIN function_embeddings fe ON fe.function_id = f.id
                           WHERE f.project_id = ?
                             AND f.ai_summary IS NOT NULL AND f.ai_summary != ""
                             AND (
                                 fe.function_id IS NULL
                                 OR fe.embedding IS NULL
                                 OR fe.model_name IS NULL
                                 OR fe.model_name != ?
                                 OR (
                                     f.updated_at IS NOT NULL
                                     AND fe.indexed_at IS NOT NULL
                                     AND datetime(f.updated_at) > datetime(fe.indexed_at)
                                 )
                             )''',
                        (project_id, emb_model)
                    )
                total = len(rows)
                with cls._lock:
                    cls._build_progress[project_id]['total'] = total

                done = 0
                failed = 0
                for row in rows:
                    func_id = row[0]
                    name = row[1] or ''
                    cls_name = row[2] or ''
                    summary = row[3] or ''
                    sig = row[4] or ''

                    qualified = f"{cls_name}.{name}" if cls_name else name
                    text = f"{qualified}\n{sig}\n{summary}"[:2000]

                    embedding = _get_embedding(text, session)
                    if embedding:
                        db.execute_update(
                            '''INSERT OR REPLACE INTO function_embeddings
                               (function_id, project_id, embedding, model_name)
                               VALUES (?, ?, ?, ?)''',
                            (func_id, project_id, json.dumps(embedding), emb_model)
                        )
                        done += 1
                    else:
                        failed += 1
                    with cls._lock:
                        cls._build_progress[project_id]['done'] = done
                        cls._build_progress[project_id]['failed'] = failed

                elapsed = round(time.time() - cls._build_progress[project_id]['started'], 1)
                with cls._lock:
                    cls._build_progress[project_id]['status'] = 'done'
                    cls._build_progress[project_id]['elapsed'] = elapsed
                logger.info(
                    f"Embedding build complete: project={project_id}, {done}/{total} saved, "
                    f"{failed} failed in {elapsed}s"
                )

            except Exception as e:
                logger.error(f"Embedding build error (project={project_id}): {e}")
                with cls._lock:
                    cls._build_progress[project_id]['status'] = 'error'
                    cls._build_progress[project_id]['error'] = str(e)

        t = threading.Thread(target=worker, daemon=True)
        t.start()

    @classmethod
    def get_build_status(cls, project_id: int) -> dict:
        """Return current build progress for a project."""
        with cls._lock:
            prog = dict(cls._build_progress.get(project_id, {'status': 'idle', 'total': 0, 'done': 0}))

        # Also report how many embeddings exist in DB
        try:
            rows = db.execute_query(
                'SELECT COUNT(*) FROM function_embeddings WHERE project_id = ?',
                (project_id,)
            )
            prog['indexed'] = rows[0][0] if rows else 0
            total_rows = db.execute_query(
                'SELECT COUNT(*) FROM functions WHERE project_id = ?',
                (project_id,)
            )
            prog['total_functions'] = total_rows[0][0] if total_rows else 0
        except Exception:
            pass
        return prog

    # ----------------------------------------------------------------
    # Hybrid search
    # ----------------------------------------------------------------

    @staticmethod
    def _project_scope(project_id: int, project_ids: list[int] | None = None) -> list[int]:
        """Return the project ids to search.

        Backward compatible: when `project_ids` is None only `project_id` is used.
        GELIS32: callers pass an explicit list (already permission-filtered) for
        cross-project search.
        """
        if project_ids:
            return [int(pid) for pid in project_ids]
        return [int(project_id)]

    @classmethod
    def search(cls, project_id: int, query: str, limit: int = 10,
               function_ids: list[int] | None = None,
               project_ids: list[int] | None = None) -> list:
        """Hybrid search: embedding cosine sim + FTS5 BM25, with LIKE fallback.

        If `function_ids` is provided, returns those functions (in same order) without running a search.
        GELIS32: `project_ids` extends the search to multiple projects (cross-project).
        Returns list of dicts matching the shape of _search_functions output, with an added `score` field.
        """
        scope = cls._project_scope(project_id, project_ids)
        scope_placeholders = ','.join('?' * len(scope))

        if function_ids:
            # Return explicit selection (used when user chooses RAG hits before asking the LLM)
            placeholders = ','.join('?' * len(function_ids))
            rows = db.execute_query(
                f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                           f.ai_summary, f.signature, sf.file_name,
                           f.project_id, p.name AS project_name
                    FROM functions f
                    LEFT JOIN source_files sf ON f.file_id = sf.id
                    LEFT JOIN projects p ON f.project_id = p.id
                    WHERE f.project_id IN ({scope_placeholders}) AND f.id IN ({placeholders})''',
                scope + function_ids
            )
            row_map = {dict(r)['id']: dict(r) for r in rows}
            result = [dict(row_map[fid], score=1.0) for fid in function_ids if fid in row_map]
            return result

        # Step 1: Embedding search (if embeddings exist)
        # IMPORTANT: only compare vectors produced by the CURRENT embedding model.
        # Vectors from a different model are not comparable (silently wrong scores).
        embedding_hits = {}  # function_id → score
        try:
            current_model = get_embedding_model()
            count_rows = db.execute_query(
                f'SELECT COUNT(*) FROM function_embeddings WHERE project_id IN ({scope_placeholders}) AND model_name = ?',
                scope + [current_model]
            )
            embedding_count = count_rows[0][0] if count_rows else 0

            if embedding_count > 0:
                query_vec = _get_embedding(query)
                if query_vec:
                    stored = db.execute_query(
                        f'SELECT function_id, embedding FROM function_embeddings WHERE project_id IN ({scope_placeholders}) AND model_name = ?',
                        scope + [current_model]
                    )
                    raw_sims = {}
                    for row in stored:
                        fid = row[0]
                        try:
                            vec = json.loads(row[1])
                            raw_sims[fid] = cosine_similarity(query_vec, vec)
                        except Exception:
                            pass
                    if raw_sims:
                        # Mean-centering: embedding spaces are anisotropic, so
                        # even unrelated pairs score high (~0.5+). Subtracting
                        # the query's mean similarity removes that baseline and
                        # lets truly relevant rows stand out.
                        mean_sim = sum(raw_sims.values()) / len(raw_sims)
                        for fid, sim in raw_sims.items():
                            embedding_hits[fid] = max(0.0, sim - mean_sim)
        except Exception as e:
            logger.warning(f"Embedding search error: {e}")

        # Step 2: FTS5 search
        fts_hits = {}  # function_id → bm25_score (negative = better)
        try:
            fts_count = db.execute_query(
                f"SELECT COUNT(*) FROM fts_functions WHERE function_id IN (SELECT id FROM functions WHERE project_id IN ({scope_placeholders}))",
                scope
            )
            if fts_count and fts_count[0][0] > 0:
                # AND is precise but fails on natural-language queries
                # (stopwords etc. never co-occur); fall back to OR where
                # bm25 still ranks rare terms (e.g. exact method names) first.
                for mode in ('AND', 'OR'):
                    fts_query = _build_fts_match_query(query, mode=mode)
                    if not fts_query:
                        break
                    fts_rows = db.execute_query(
                        f'''SELECT function_id, bm25(fts_functions) as score
                           FROM fts_functions
                           WHERE fts_functions MATCH ? AND function_id IN (
                               SELECT id FROM functions WHERE project_id IN ({scope_placeholders})
                           )
                           ORDER BY score LIMIT ?''',
                        [fts_query] + scope + [limit * 2]
                    )
                    if fts_rows:
                        for row in fts_rows:
                            fts_hits[row[0]] = row[1]
                        break
        except Exception as e:
            logger.warning(f"FTS5 search error: {e}")

        # Step 2b: LIKE substring pass.
        # FTS5 tokenizes on word boundaries, so a query token like "IstekPaket"
        # never matches the symbol "HacizIstekPaket". This pass catches such
        # substring matches on symbol names and feeds them into the ranking
        # instead of only using them as a last-resort fallback.
        like_hits = {}  # function_id → normalized 0..1
        try:
            import re as _re
            stop = {'bir', 'ile', 'için', 'olan', 'ne', 'bu', 'the', 'and', 'for',
                    'how', 'what', 'which', 'is', 'are', 'can', 'does', 'do',
                    'yapıyor', 'nedir', 'çalışıyor', 'nasıl', 'hangi', 'mi', 'mı',
                    'mu', 'mü', 've', 'veya', 'gibi', 'daha', 'çok'}
            tokens = []
            seen_tokens = set()
            for word in query.split():
                for part in word.split('.'):
                    tc = _re.sub(r'[^\w]', '', part).lower()
                    if len(tc) >= 3 and tc not in stop and tc not in seen_tokens:
                        tokens.append(tc)
                        seen_tokens.add(tc)
            tokens = tokens[:6]

            if tokens:
                field_weights = [
                    ('f.function_name', 1.0),
                    ('f.class_name', 0.8),
                    ('f.package_name', 0.4),
                    ('sf.file_name', 0.3),
                ]
                or_parts, params = [], []
                for token in tokens:
                    t = f'%{token}%'
                    for col, _w in field_weights:
                        or_parts.append(f'LOWER(COALESCE({col}, "")) LIKE ?')
                        params.append(t)

                rows = db.execute_query(
                    f'''SELECT f.id, f.function_name, f.class_name,
                               f.package_name, sf.file_name
                        FROM functions f
                        LEFT JOIN source_files sf ON f.file_id = sf.id
                        WHERE f.project_id IN ({scope_placeholders})
                          AND ({' OR '.join(or_parts)})
                        LIMIT ?''',
                    scope + params + [limit * 4]
                )
                for row in rows:
                    fid = row[0]
                    hay = {
                        'f.function_name': (row[1] or '').lower(),
                        'f.class_name': (row[2] or '').lower(),
                        'f.package_name': (row[3] or '').lower(),
                        'sf.file_name': (row[4] or '').lower(),
                    }
                    total = 0.0
                    for token in tokens:
                        for col, w in field_weights:
                            if token in hay[col]:
                                total += w
                    if total > 0:
                        # Bir alanda birebir alt-dize eslesmesi (ornegin
                        # function_name "HacizIstekPaket" icinde "istekpaket")
                        # tam 1.0 alir; 2.0'a bolmek bu eslesmeyi yariya
                        # dusurup vektor gurultusunun altinda birakiyordu.
                        like_hits[fid] = min(1.0, total)
        except Exception as e:
            logger.warning(f"LIKE search error: {e}")

        # Step 3: Combine scores
        all_ids = set(embedding_hits.keys()) | set(fts_hits.keys()) | set(like_hits.keys())
        score_map = {}

        # Normalize bm25 hits relative to the strongest lexical hit
        # (raw |bm25| values are small; 1/(1+|bm25|) squashed exact matches
        # to ~0.1 so lexical hits always lost to vector noise).
        best_bm25 = min(fts_hits.values()) if fts_hits else 0.0  # most negative = best

        def combined_score(fid):
            emb = embedding_hits.get(fid, 0.0)
            bm25 = fts_hits.get(fid, 0.0)
            bm25_norm = (abs(bm25) / abs(best_bm25)) if bm25 < 0 and best_bm25 < 0 else 0.0
            like = like_hits.get(fid, 0.0)
            # Weight: embeddings 45%, FTS5 25%, substring (LIKE) 30%.
            # The LIKE weight is high enough that an exact symbol substring
            # (e.g. "IstekPaket" → "HacizIstekPaket") outranks vector noise
            # from natural-language queries.
            s = 0.45 * emb + 0.25 * bm25_norm + 0.30 * like
            score_map[fid] = s
            return s

        if all_ids:
            ranked = sorted(all_ids, key=combined_score, reverse=True)[:limit]
        else:
            ranked = []

        # Step 4: Fetch function details
        if ranked:
            placeholders = ','.join('?' * len(ranked))
            rows = db.execute_query(
                f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                           f.ai_summary, f.signature, sf.file_name,
                           f.project_id, p.name AS project_name
                    FROM functions f
                    LEFT JOIN source_files sf ON f.file_id = sf.id
                    LEFT JOIN projects p ON f.project_id = p.id
                    WHERE f.id IN ({placeholders})''',
                ranked
            )
            # Maintain ranking order
            row_map = {dict(r)['id']: dict(r) for r in rows}
            result = []
            for fid in ranked:
                if fid in row_map:
                    item = row_map[fid]
                    item['score'] = round(score_map.get(fid, 0.0), 4)
                    result.append(item)
            if result:
                return result

        # Step 5: Fallback to LIKE search
        logger.debug("RAG index miss — falling back to LIKE search")
        result = cls._like_fallback(project_id, query, limit, project_ids=scope)
        for item in result:
            item['score'] = 0.1
        return result

    @classmethod
    def search_global(cls, query: str, project_ids: list[int], limit: int = 50) -> list:
        """GELIS35: Global search across all accessible projects.

        Searches function name, class, package, file name, AI summary and
        description. FTS5/BM25 provides ranked candidates; a LIKE pass covers
        fields that are not in the FTS index (description) and substring
        matches (e.g. "Cache" -> "SabitCacheNesneleri"). Results are ordered
        from most to least relevant.
        """
        q = (query or '').strip()
        if not q or not project_ids:
            return []

        scope = [int(pid) for pid in project_ids]
        scope_ph = ','.join('?' * len(scope))
        limit = max(1, min(int(limit or 50), 200))

        fts_scores = {}   # function_id -> normalized 0..1
        like_scores = {}  # function_id -> normalized 0..1
        match_fields = {}

        # --- FTS5 / BM25 (column weights: name, class, package, summary, file) ---
        try:
            for mode in ('AND', 'OR'):
                fts_query = _build_fts_match_query(q, mode=mode)
                if not fts_query:
                    break
                rows = db.execute_query(
                    f'''SELECT function_id,
                               bm25(fts_functions, 8.0, 4.0, 2.0, 3.0, 1.0) AS score
                        FROM fts_functions
                        WHERE fts_functions MATCH ? AND function_id IN (
                            SELECT id FROM functions WHERE project_id IN ({scope_ph})
                        )
                        ORDER BY score LIMIT ?''',
                    [fts_query] + scope + [limit * 4]
                )
                if rows:
                    best = min(r[1] for r in rows)
                    for r in rows:
                        fid, bm = r[0], r[1]
                        norm = (abs(bm) / abs(best)) if best < 0 else 0.0
                        fts_scores[fid] = max(fts_scores.get(fid, 0.0), norm)
                        match_fields.setdefault(fid, 'fts')
                    break
        except Exception as e:
            logger.warning(f"Global FTS search error: {e}")

        # --- LIKE pass (substring + description) ---
        try:
            import re as _re
            tokens = []
            seen = set()
            for word in q.split():
                for part in word.split('.'):
                    tc = _re.sub(r'[^\w]', '', part).lower()
                    if len(tc) >= 2 and tc not in seen:
                        tokens.append(tc)
                        seen.add(tc)
            tokens = tokens[:6]

            if tokens:
                field_weights = [
                    ('f.function_name', 1.0),
                    ('f.class_name', 0.6),
                    ('f.package_name', 0.4),
                    ('f.ai_summary', 0.5),
                    ('f.description', 0.5),
                    ('sf.file_name', 0.3),
                ]
                or_parts = []
                params = []
                for token in tokens:
                    t = f'%{token}%'
                    for col, _w in field_weights:
                        or_parts.append(f'LOWER(COALESCE({col}, "")) LIKE ?')
                        params.append(t)

                rows = db.execute_query(
                    f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                               f.ai_summary, f.description, sf.file_name
                        FROM functions f
                        LEFT JOIN source_files sf ON f.file_id = sf.id
                        WHERE f.project_id IN ({scope_ph}) AND ({' OR '.join(or_parts)})
                        LIMIT ?''',
                    scope + params + [limit * 4]
                )
                for row in rows:
                    fid = row[0]
                    hay = {
                        'f.function_name': (row[1] or '').lower(),
                        'f.class_name': (row[2] or '').lower(),
                        'f.package_name': (row[3] or '').lower(),
                        'f.ai_summary': (row[4] or '').lower(),
                        'f.description': (row[5] or '').lower(),
                        'sf.file_name': (row[6] or '').lower(),
                    }
                    total = 0.0
                    matched = []
                    for token in tokens:
                        for col, w in field_weights:
                            if token in hay[col]:
                                total += w
                                matched.append(col.split('.')[-1])
                    if total > 0:
                        like_scores[fid] = min(1.0, total / 2.0)
                        if fid not in match_fields:
                            match_fields[fid] = matched[0] if matched else 'like'
        except Exception as e:
            logger.warning(f"Global LIKE search error: {e}")

        all_ids = set(fts_scores) | set(like_scores)
        if not all_ids:
            return []

        combined = {}
        for fid in all_ids:
            combined[fid] = max(fts_scores.get(fid, 0.0),
                                like_scores.get(fid, 0.0) * 0.95)

        ranked = sorted(combined, key=lambda fid: combined[fid], reverse=True)[:limit]
        placeholders = ','.join('?' * len(ranked))
        rows = db.execute_query(
            f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                       f.ai_summary, f.description, f.signature, sf.file_name,
                       f.project_id, p.name AS project_name
                FROM functions f
                LEFT JOIN source_files sf ON f.file_id = sf.id
                LEFT JOIN projects p ON f.project_id = p.id
                WHERE f.id IN ({placeholders})''',
            ranked
        )
        row_map = {dict(r)['id']: dict(r) for r in rows}
        results = []
        for fid in ranked:
            item = row_map.get(fid)
            if not item:
                continue
            qualified = item['function_name']
            if item.get('class_name'):
                qualified = f"{item['class_name']}.{qualified}"
            item['qualified_name'] = qualified
            item['score'] = round(combined[fid], 4)
            item['match_field'] = match_fields.get(fid, 'fts')
            results.append(item)
        return results

    @classmethod
    def search_doc_chunks(cls, project_id: int, query: str, limit: int = 5,
                          project_ids: list[int] | None = None) -> list:
        """Search doc_chunks embeddings for relevant document passages.
        GELIS32: `project_ids` extends the search to multiple projects.
        Returns list of dicts: {file_name, chunk_index, content, score, project_id, project_name}"""
        scope = cls._project_scope(project_id, project_ids)
        scope_placeholders = ','.join('?' * len(scope))
        try:
            current_model = get_embedding_model()
            count_rows = db.execute_query(
                f'SELECT COUNT(*) FROM doc_chunks WHERE project_id IN ({scope_placeholders}) AND embedding IS NOT NULL AND model_name = ?',
                scope + [current_model]
            )
            if not count_rows or count_rows[0][0] == 0:
                return []

            query_vec = _get_embedding(query)
            if not query_vec:
                return []

            stored = db.execute_query(
                f'''SELECT dc.file_name, dc.chunk_index, dc.content, dc.embedding,
                           dc.page_start, dc.page_end, dc.project_id, p.name AS project_name
                    FROM doc_chunks dc
                    LEFT JOIN projects p ON dc.project_id = p.id
                    WHERE dc.project_id IN ({scope_placeholders}) AND dc.embedding IS NOT NULL AND dc.model_name = ?''',
                scope + [current_model]
            )
            scored = []
            for row in stored:
                try:
                    vec = json.loads(row[3])
                    sim = cosine_similarity(query_vec, vec)
                    scored.append({
                        'file_name': row[0],
                        'chunk_index': row[1],
                        'content': row[2],
                        'score': sim,
                        'page_start': row[4],
                        'page_end': row[5],
                        'project_id': row[6],
                        'project_name': row[7],
                    })
                except Exception:
                    pass

            scored.sort(key=lambda x: x['score'], reverse=True)
            return scored[:limit]
        except Exception as e:
            logger.warning(f"Doc chunk search error: {e}")
            return []

    @classmethod
    def search_doc_chunks_fallback(cls, project_id: int, query: str, limit: int = 5,
                                   project_ids: list[int] | None = None) -> list:
        """Lexical fallback for document retrieval when embeddings are missing.

        GELIS32: `project_ids` extends the search to multiple projects.
        Returns list of dicts: {file_name, chunk_index, content, score, project_id, project_name}
        """
        import re as _re
        scope = cls._project_scope(project_id, project_ids)
        scope_placeholders = ','.join('?' * len(scope))

        try:
            def _norm_text(value: str) -> str:
                v = (value or '').lower()
                table = str.maketrans({
                    'ç': 'c', 'ğ': 'g', 'ı': 'i', 'ö': 'o', 'ş': 's', 'ü': 'u',
                    'Ç': 'c', 'Ğ': 'g', 'İ': 'i', 'Ö': 'o', 'Ş': 's', 'Ü': 'u',
                    '_': ' ', '-': ' ', '.': ' ', '/': ' ', '\\': ' ',
                })
                # Remove punctuation (including quotes) and normalize whitespace.
                return _re.sub(r'\s+', ' ', _re.sub(r'[^\w\s]+', ' ', v.translate(table))).strip()

            q = _norm_text((query or '').strip())
            if not q:
                return []

            # Optional exact phrase extraction from quoted query.
            exact_phrases = []
            for m in _re.finditer(r'"([^"]{2,})"', query or ''):
                p = _norm_text(m.group(1))
                if p:
                    exact_phrases.append(p)
            if not exact_phrases and ' ' in q and len(q) >= 6:
                exact_phrases.append(q)

            stop = {
                'bir', 'ile', 'icin', 'için', 'olan', 'ne', 'bu', 've', 'ya', 'da',
                'the', 'and', 'for', 'how', 'what', 'which', 'is', 'are', 'can',
                'yapıyor', 'nedir', 'calisiyor', 'çalışıyor', 'nasıl', 'hangi'
            }
            raw_tokens = _re.split(r'[^\w]+', q)
            tokens = []
            seen = set()
            for t in raw_tokens:
                tc = t.strip().lower()
                if len(tc) < 2 or tc in stop or tc in seen:
                    continue
                seen.add(tc)
                tokens.append(tc)
            tokens = tokens[:8]

            # Prefer doc_chunks if present.
            rows = db.execute_query(
                f'''SELECT dc.file_name, dc.chunk_index, dc.content, dc.page_start, dc.page_end,
                           dc.project_id, p.name AS project_name
                    FROM doc_chunks dc
                    LEFT JOIN projects p ON dc.project_id = p.id
                    WHERE dc.project_id IN ({scope_placeholders})''',
                scope
            )

            scored = []
            for row in rows or []:
                file_name = row[0] or ''
                chunk_index = row[1] if row[1] is not None else 0
                content = row[2] or ''
                page_start = row[3]
                page_end = row[4]
                project_id_val = row[5]
                project_name_val = row[6]
                lc_content = _norm_text(content)
                lc_file = _norm_text(file_name)

                score = 0.0
                for phrase in exact_phrases:
                    if phrase in lc_content:
                        score += 20.0
                    if phrase in lc_file:
                        score += 30.0
                if q and q in lc_content:
                    score += 3.0
                if q and q in lc_file:
                    score += 6.0

                for tok in tokens:
                    if tok in lc_content:
                        score += 1.0
                    if tok in lc_file:
                        score += 3.0

                if score > 0:
                    scored.append({
                        'file_name': file_name,
                        'chunk_index': int(chunk_index),
                        'content': content,
                        'score': round(score, 4),
                        'page_start': page_start,
                        'page_end': page_end,
                        'project_id': project_id_val,
                        'project_name': project_name_val,
                    })

            # If there are no chunks (legacy rows), fall back to project_documents.extracted_text.
            if not scored:
                doc_rows = db.execute_query(
                    f'''SELECT pd.file_name, pd.extracted_text, pd.project_id, p.name AS project_name
                       FROM project_documents pd
                       LEFT JOIN projects p ON pd.project_id = p.id
                       WHERE pd.project_id IN ({scope_placeholders})
                         AND pd.extracted_text IS NOT NULL
                         AND TRIM(pd.extracted_text) <> ""''',
                    scope
                )
                for row in doc_rows or []:
                    file_name = row[0] or ''
                    text = row[1] or ''
                    project_id_val = row[2]
                    project_name_val = row[3]
                    lc_text = _norm_text(text)
                    lc_file = _norm_text(file_name)
                    score = 0.0

                    for phrase in exact_phrases:
                        if phrase in lc_text:
                            score += 20.0
                        if phrase in lc_file:
                            score += 30.0

                    if q and q in lc_text:
                        score += 3.0
                    if q and q in lc_file:
                        score += 6.0
                    for tok in tokens:
                        if tok in lc_text:
                            score += 1.0
                        if tok in lc_file:
                            score += 3.0

                    if score > 0:
                        scored.append({
                            'file_name': file_name,
                            'chunk_index': 0,
                            'content': text[:1600],
                            'score': round(score, 4),
                            'project_id': project_id_val,
                            'project_name': project_name_val,
                        })

            scored.sort(key=lambda x: x['score'], reverse=True)
            return scored[:limit]
        except Exception as e:
            logger.warning(f"Doc chunk fallback search error: {e}")
            return []

    @staticmethod
    def _like_fallback(project_id: int, query: str, limit: int,
                       project_ids: list[int] | None = None) -> list:
        """Original LIKE-based search as a safety net.

        GELIS32: `project_ids` extends the search to multiple projects.
        """
        import re as _re
        scope = RagIndex._project_scope(project_id, project_ids)
        scope_placeholders = ','.join('?' * len(scope))
        stop = {'bir', 'ile', 'için', 'olan', 'ne', 'bu', 'the', 'and', 'for',
                'how', 'what', 'which', 'is', 'are', 'can', 'does', 'do',
                'yapıyor', 'nedir', 'çalışıyor', 'nasıl', 'hangi'}
        raw_tokens = []
        for word in query.split():
            raw_tokens.extend(word.split('.'))
        tokens = []
        seen = set()
        for t in raw_tokens:
            tc = _re.sub(r'[^\w]', '', t).lower()
            if len(tc) >= 3 and tc not in stop and tc not in seen:
                tokens.append(tc)
                seen.add(tc)

        if not tokens:
            rows = db.execute_query(
                f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                          f.ai_summary, f.signature, sf.file_name,
                          f.project_id, p.name AS project_name
                   FROM functions f
                   LEFT JOIN source_files sf ON f.file_id = sf.id
                   LEFT JOIN projects p ON f.project_id = p.id
                   WHERE f.project_id IN ({scope_placeholders}) LIMIT ?''',
                scope + [limit]
            )
            return [dict(r) for r in rows]

        like_conditions, params = [], []
        for token in tokens[:6]:
            like_conditions.append(
                '(LOWER(f.function_name) LIKE ? OR LOWER(COALESCE(f.class_name,"")) LIKE ?'
                ' OR LOWER(COALESCE(f.ai_summary,"")) LIKE ? OR LOWER(COALESCE(sf.file_name,"")) LIKE ?)'
            )
            t = f'%{token}%'
            params += [t, t, t, t]

        where_sql = ' OR '.join(like_conditions)
        rows = db.execute_query(
            f'''SELECT f.id, f.function_name, f.class_name, f.package_name,
                       f.ai_summary, f.signature, sf.file_name,
                       f.project_id, p.name AS project_name
                FROM functions f
                LEFT JOIN source_files sf ON f.file_id = sf.id
                LEFT JOIN projects p ON f.project_id = p.id
                WHERE f.project_id IN ({scope_placeholders}) AND ({where_sql})
                ORDER BY f.function_name LIMIT ?''',
            scope + params + [limit]
        )
        return [dict(r) for r in rows]

    @classmethod
    def search_source_files(cls, project_id: int, query: str, limit: int = 10,
                            project_ids: list[int] | None = None) -> list:
        """GELIS32: Search raw source file contents across projects.

        Finds symbols/classes that are not present in the `functions` table
        (for example a class defined in another project, or a symbol that only
        appears inside code). Returns file-level hits with a short snippet and
        project labels.
        """
        import re as _re

        scope = cls._project_scope(project_id, project_ids)
        scope_placeholders = ','.join('?' * len(scope))
        q = (query or '').strip()
        if not q:
            return []

        raw_tokens = []
        for word in q.split():
            raw_tokens.extend(word.split('.'))
        tokens = []
        seen = set()
        for t in raw_tokens:
            tc = _re.sub(r'[^\w]', '', t)
            if len(tc) >= 3 and tc.lower() not in seen:
                tokens.append(tc)
                seen.add(tc.lower())
        if not tokens:
            return []

        like_conditions = []
        params = []
        for token in tokens[:6]:
            like_conditions.append('LOWER(sf.content) LIKE ?')
            params.append(f'%{token.lower()}%')
        where_sql = ' OR '.join(like_conditions)

        try:
            rows = db.execute_query(
                f'''SELECT sf.id, sf.file_name, sf.file_path, sf.content,
                           sf.project_id, p.name AS project_name
                    FROM source_files sf
                    LEFT JOIN projects p ON sf.project_id = p.id
                    WHERE sf.project_id IN ({scope_placeholders})
                      AND sf.content IS NOT NULL
                      AND ({where_sql})
                    LIMIT ?''',
                scope + params + [max(limit * 5, 50)]
            )
        except Exception as e:
            logger.warning(f"Source file search error: {e}")
            return []

        results = []
        for row in rows or []:
            content = row[3] or ''
            file_name = row[1] or ''
            lc_content = content.lower()
            lc_file = file_name.lower()
            score = 0.0
            for token in tokens:
                tl = token.lower()
                if tl in lc_file:
                    score += 5.0
                count = lc_content.count(tl)
                if count:
                    score += min(count, 5) * 1.0
            if q.lower() in lc_content:
                score += 10.0
            if score <= 0:
                continue

            first = None
            for token in tokens:
                idx = lc_content.find(token.lower())
                if idx != -1 and (first is None or idx < first):
                    first = idx
            snippet = ''
            if first is not None:
                start = max(0, first - 120)
                end = min(len(content), first + 220)
                snippet = content[start:end].strip()
                if start > 0:
                    snippet = '...' + snippet
                if end < len(content):
                    snippet = snippet + '...'

            results.append({
                'id': None,
                'function_name': f'Dosya: {file_name}',
                'class_name': None,
                'package_name': None,
                'ai_summary': snippet,
                'signature': None,
                'file_name': file_name,
                'file_path': row[2],
                'project_id': row[4],
                'project_name': row[5],
                'score': round(score, 4),
                'result_type': 'source_file',
            })

        results.sort(key=lambda x: x['score'], reverse=True)
        return results[:limit]
