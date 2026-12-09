"""AI Chat routes – per-project conversational assistant."""
import json
import math
import os
import re
import time
import uuid
from flask import Blueprint, request, jsonify, Response, stream_with_context
from backend.database import db
from backend.ai_client import LocalAIClient
from backend.permission_manager import (
    get_user_from_session, check_project_access, get_user_projects, login_required,
)
from backend.logger import logger, log_audit
from backend.rag_index import RagIndex
from config.config import LLM_RATE_LIMIT_MAX_WAIT, UPLOAD_DIR, AI_DISABLE_THINKING

bp = Blueprint('chat', __name__, url_prefix='/api/chat')

# ------------------------------------------------------------------
# GELIS29: Chat-scoped attachments (not added to the project/RAG index)
# ------------------------------------------------------------------
CHAT_ATTACHMENT_DIR = os.path.join(UPLOAD_DIR, 'chat_attachments')
CHAT_ATTACHMENT_ALLOWED_EXT = {'pdf', 'doc', 'docx', 'txt', 'md', 'text'}
CHAT_ATTACHMENT_MAX_AGE_SECONDS = 24 * 60 * 60
# Total characters injected into the LLM prompt. Files are never rejected for
# size; only the prompt injection is capped to protect the context window.
CHAT_ATTACHMENT_MAX_PROMPT_CHARS = 120000


def _ensure_attachment_dir() -> None:
    os.makedirs(CHAT_ATTACHMENT_DIR, exist_ok=True)


def _attachment_meta_path(att_id: str) -> str:
    return os.path.join(CHAT_ATTACHMENT_DIR, f'{att_id}.json')


def _cleanup_old_attachments() -> None:
    """Remove attachment metadata older than the retention window."""
    try:
        if not os.path.isdir(CHAT_ATTACHMENT_DIR):
            return
        cutoff = time.time() - CHAT_ATTACHMENT_MAX_AGE_SECONDS
        for entry in os.listdir(CHAT_ATTACHMENT_DIR):
            if not entry.endswith('.json'):
                continue
            path = os.path.join(CHAT_ATTACHMENT_DIR, entry)
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
            except OSError:
                continue
    except Exception as exc:
        logger.warning(f"Chat attachment cleanup failed: {exc}")


def _raw_binary_text(raw: bytes) -> str:
    """Best-effort text recovery from legacy binary formats (.doc)."""
    if not raw:
        return ''
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try:
            return raw.decode('utf-16', errors='ignore')
        except Exception:
            pass
    # Keep printable runs (latin-1 keeps byte values 1:1).
    text = raw.decode('latin-1', errors='ignore')
    runs = re.findall(r'[ -~\u00a0-\u024f]{4,}', text)
    return '\n'.join(run.strip() for run in runs if run.strip())


def _extract_attachment_text(path: str, file_name: str) -> str:
    """Extract readable text from a chat attachment (pdf/doc/docx/txt/md)."""
    ext = os.path.splitext(file_name)[1].lower().lstrip('.')

    if ext == 'pdf':
        try:
            import pypdf
            reader = pypdf.PdfReader(path)
            parts = []
            for page in reader.pages:
                try:
                    parts.append(page.extract_text() or '')
                except Exception:
                    continue
            return '\n'.join(part for part in parts if part.strip())
        except Exception as exc:
            logger.warning(f"Chat PDF extraction failed {file_name}: {exc}")
            return ''

    if ext in ('docx', 'doc'):
        try:
            import docx
            doc = docx.Document(path)
            parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if cells:
                        parts.append(' | '.join(cells))
            text = '\n'.join(parts)
            if text.strip():
                return text
        except Exception:
            pass

        if ext == 'doc':
            # Legacy .doc: try antiword, then fall back to raw text recovery.
            try:
                import subprocess
                result = subprocess.run(
                    ['antiword', path], capture_output=True, timeout=30
                )
                if result.returncode == 0 and result.stdout.strip():
                    return result.stdout.decode('utf-8', errors='ignore')
            except Exception:
                pass
            try:
                with open(path, 'rb') as fh:
                    return _raw_binary_text(fh.read())
            except Exception as exc:
                logger.warning(f"Chat DOC extraction failed {file_name}: {exc}")
                return ''
        return ''

    # txt / md / text
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as fh:
            return fh.read()
    except Exception as exc:
        logger.warning(f"Chat text extraction failed {file_name}: {exc}")
        return ''


def _load_chat_attachments(project_id: int, user, attachment_ids: list) -> tuple[str, list]:
    """Load attachment texts for prompt injection.

    Returns (prompt_block, refs). Only attachments belonging to the same
    project and user are accepted.
    """
    if not attachment_ids:
        return '', []

    user_id = user['id'] if user else None
    loaded = []
    for att_id in attachment_ids[:20]:
        att_id = str(att_id or '').strip()
        if not att_id or not re.fullmatch(r'[a-f0-9]{32}', att_id):
            continue
        path = _attachment_meta_path(att_id)
        if not os.path.exists(path):
            continue
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                meta = json.load(fh)
        except Exception:
            continue
        if int(meta.get('project_id') or 0) != int(project_id):
            continue
        if user_id is not None and meta.get('user_id') not in (None, user_id):
            continue
        text = (meta.get('text') or '').strip()
        if not text:
            continue
        loaded.append({'name': meta.get('name') or 'dosya', 'text': text})

    if not loaded:
        return '', []

    total_chars = sum(len(item['text']) for item in loaded)
    truncated = total_chars > CHAT_ATTACHMENT_MAX_PROMPT_CHARS
    if truncated:
        # Distribute the budget proportionally so every file keeps some content.
        budget = CHAT_ATTACHMENT_MAX_PROMPT_CHARS
        for item in loaded:
            share = max(1000, int(budget * (len(item['text']) / total_chars)))
            if len(item['text']) > share:
                item['text'] = item['text'][:share] + '\n[...içerik bağlam sınırı nedeniyle kısaltıldı...]'

    blocks = []
    refs = []
    for item in loaded:
        blocks.append(f"=== DOSYA: {item['name']} ===\n{item['text']}\n=== DOSYA SONU: {item['name']} ===")
        refs.append({'type': 'attachment', 'id': None, 'name': item['name'], 'file': item['name']})

    header = (
        "Kullanıcı bu sohbete özel dosyalar yükledi. Bu dosyalar projeye veya RAG "
        "indeksine eklenmemiştir; yalnızca bu konuşma için bağlam sağlar. "
        "Soruları yanıtlarken bu dosyaların içeriğini birincil kaynak olarak kullan "
        "ve dosya adlarına atıfta bulun."
    )
    if truncated:
        header += " Not: toplam içerik bağlam sınırı nedeniyle kısaltılmıştır."

    prompt_block = header + '\n\n' + '\n\n'.join(blocks)
    return prompt_block, refs

# ------------------------------------------------------------------
# Context retrieval helpers
# ------------------------------------------------------------------

def _locate_doc_reference(project_id: int, file_name: str, chunk_index: int, chunk_content: str) -> str:
    """Best-effort location text for document chunks (line/page/chunk)."""
    try:
        chunk_rows = db.execute_query(
            '''SELECT page_start, page_end
               FROM doc_chunks
               WHERE project_id = ? AND file_name = ? AND chunk_index = ?
               LIMIT 1''',
            (project_id, file_name, chunk_index)
        )
        if chunk_rows:
            page_start = chunk_rows[0][0]
            page_end = chunk_rows[0][1]
            if page_start is not None:
                if page_end is not None and int(page_end) > int(page_start):
                    return f'sayfa {page_start}-{page_end}'
                return f'sayfa {page_start}'

        rows = db.execute_query(
            '''SELECT document_type, extracted_text
               FROM project_documents
               WHERE project_id = ? AND file_name = ?
               LIMIT 1''',
            (project_id, file_name)
        )
        if not rows:
            return f'chunk {chunk_index}'

        row = rows[0]
        document_type = (row[0] or '').lower()
        extracted_text = row[1] or ''
        content = (chunk_content or '').strip()

        if content and extracted_text:
            # Use a stable prefix for matching to avoid full-chunk mismatches.
            prefix = content[:160]
            pos = extracted_text.find(prefix)
            if pos >= 0:
                if document_type in ('txt', 'md', 'text', 'doc', 'docx'):
                    start_line = extracted_text.count('\n', 0, pos) + 1
                    end_line = start_line + max(0, content.count('\n'))
                    if end_line > start_line:
                        return f'satır {start_line}-{end_line}'
                    return f'satır {start_line}'

                if document_type in ('xlsx', 'xls'):
                    sheet_match = re.search(r'\[Sayfa\]\s*([^\n\r]+)', content)
                    if sheet_match:
                        return f'sayfa {sheet_match.group(1).strip()}'

                if document_type == 'pdf':
                    # PDF page mapping is not persisted; keep deterministic chunk fallback.
                    return f'sayfa/chunk {chunk_index}'

        return f'chunk {chunk_index}'
    except Exception:
        return f'chunk {chunk_index}'

def _build_file_inventory(project_id: int, max_names: int = 40) -> str:
    """Compact inventory of indexed project files for the chat prompt.

    The chat only receives retrieved chunks, so without an inventory the model
    cannot tell which files exist and may claim a file is not indexed.
    """
    lines = []

    try:
        doc_rows = db.execute_query(
            '''SELECT file_name, COUNT(*) AS chunk_count
               FROM doc_chunks
               WHERE project_id = ?
               GROUP BY file_name
               ORDER BY file_name''',
            (project_id,)
        )
        if doc_rows:
            items = [f"{r[0]} ({r[1]} chunk)" for r in doc_rows[:max_names]]
            lines.append('Dokümanlar (RAG indeksli): ' + ', '.join(items))
    except Exception:
        pass

    try:
        dalmap_rows = db.execute_query(
            'SELECT file_name FROM dalmap_files WHERE project_id = ? ORDER BY file_name',
            (project_id,)
        )
        if dalmap_rows:
            lines.append(
                'DALMap konfigürasyonları: '
                + ', '.join(r[0] for r in dalmap_rows[:max_names])
            )
    except Exception:
        pass

    try:
        src = db.execute_query(
            'SELECT COUNT(*) FROM source_files WHERE project_id = ?',
            (project_id,)
        )
        total = int(src[0][0]) if src else 0
        if total:
            name_rows = db.execute_query(
                '''SELECT DISTINCT file_name FROM source_files
                   WHERE project_id = ? ORDER BY file_name LIMIT ?''',
                (project_id, max_names)
            )
            names = [r[0] for r in name_rows]
            suffix = f' (ilk {len(names)})' if total > len(names) else ''
            lines.append(
                f'Kaynak kod dosyaları: {total} dosya{suffix}: ' + ', '.join(names)
            )
    except Exception:
        pass

    return '\n'.join(lines)


def _search_functions(project_id: int, query: str, limit: int = 15,
                      project_ids: list[int] | None = None) -> list:
    """DZT-9 / GELIS32: function search used by the chat autocomplete.

    Delegates to the hybrid RAG search. `project_ids` enables cross-project
    search (already permission-filtered by the caller).
    """
    return RagIndex.search(project_id, query, limit=limit, project_ids=project_ids)


def _build_context(
    project_id: int,
    project_name: str,
    query: str,
    function_ids: list[int] | None = None,
    selected_docs: list[dict] | None = None,
    project_ids: list[int] | None = None,
    include_inventory: bool = True,
) -> tuple[str, str, list]:
    """Return (system_prompt, context_block, refs) for the LLM.
    Uses RagIndex for hybrid embedding + FTS5 + LIKE search.
    Also searches doc_chunks (GELIS8) for relevant document passages.

    If `function_ids` is provided, those functions are used as the primary context.
    GELIS32: `project_ids` extends function/document search to other projects.
    GELIS36: `include_inventory=False` skips the single-project file inventory
    (used by the general chat, which spans multiple projects).
    """
    if function_ids:
        funcs = RagIndex.search(project_id, query, limit=len(function_ids) or 10,
                                function_ids=function_ids, project_ids=project_ids)
    else:
        funcs = RagIndex.search(project_id, query, project_ids=project_ids)

    context_lines = []
    refs = []  # For the frontend to render as links
    for f in funcs:
        qualified = f['function_name']
        if f.get('class_name'):
            qualified = f"{f['class_name']}.{qualified}"
        if f.get('package_name'):
            qualified = f"{f['package_name']}.{qualified}"
        summary = f.get('ai_summary') or ''
        file_name = f.get('file_name') or ''
        sig = f.get('signature') or ''
        project_label = ''
        if f.get('project_name') and f.get('project_id') != project_id:
            project_label = f" [proje: {f['project_name']}]"
        context_lines.append(
            f"- **{qualified}** (`{file_name}`){project_label}"
            + (f"\n  İmza: `{sig}`" if sig else '')
            + (f"\n  Özet: {summary}" if summary else '')
        )
        refs.append({
            'id': f.get('id'),
            'name': qualified,
            'file': file_name,
            'project_id': f.get('project_id'),
            'project_name': f.get('project_name'),
        })

    # GELIS30: attach source file size so the Markdown export can decide whether
    # to list individual functions or only the file name (very large files).
    ref_files = sorted({r['file'] for r in refs if r.get('file')})
    if ref_files:
        try:
            placeholders = ','.join('?' * len(ref_files))
            # GELIS36: size lookup must cover every project in scope, not just
            # the primary project (general chat spans multiple projects).
            scope_ids = [int(pid) for pid in (project_ids or [project_id])]
            scope_ph = ','.join('?' * len(scope_ids))
            size_rows = db.execute_query(
                f'''SELECT file_name, LENGTH(content) FROM source_files
                    WHERE project_id IN ({scope_ph}) AND file_name IN ({placeholders})''',
                scope_ids + ref_files
            )
            size_map = {row[0]: int(row[1] or 0) for row in size_rows}
            for r in refs:
                r['file_size'] = size_map.get(r.get('file'), 0)
        except Exception:
            for r in refs:
                r.setdefault('file_size', 0)

    context_block = '\n'.join(context_lines) if context_lines else 'İlgili fonksiyon bulunamadı.'

    # Search doc_chunks for relevant document passages (GELIS8).
    # First try embedding-based retrieval, then fall back to lexical retrieval
    # when embeddings are not ready or confidence is low.
    doc_hits = RagIndex.search_doc_chunks(project_id, query, limit=5, project_ids=project_ids)
    doc_block = ''
    doc_parts = []
    doc_refs = []
    doc_ref_seen = set()

    def _add_doc_ref(file_name: str, chunk_index: int, content: str,
                     doc_project_id: int | None = None,
                     doc_project_name: str | None = None):
        doc_pid = doc_project_id if doc_project_id is not None else project_id
        key = (doc_pid, file_name or '', int(chunk_index or 0))
        if not key[1] or key in doc_ref_seen:
            return
        doc_ref_seen.add(key)

        # GELIS20: Query doc_chunks table to find page_start/page_end of this chunk
        page_start = None
        try:
            chunk_rows = db.execute_query(
                '''SELECT page_start
                   FROM doc_chunks
                   WHERE project_id = ? AND file_name = ? AND chunk_index = ?
                   LIMIT 1''',
                (doc_pid, key[1], key[2])
            )
            if chunk_rows and chunk_rows[0][0] is not None:
                page_start = int(chunk_rows[0][0])
        except Exception:
            pass

        location = _locate_doc_reference(doc_pid, key[1], key[2], content or '')
        doc_refs.append({
            'type': 'document',
            'id': None,
            'name': key[1],
            'file': key[1],
            'chunk_index': key[2],
            'location': location,
            'page_start': page_start,
            'project_id': doc_pid,
            'project_name': doc_project_name,
        })

    # If user explicitly selected documents/chunks from RAG results, prioritize them.
    selected_doc_parts = []
    for item in (selected_docs or [])[:12]:
        try:
            file_name = (item.get('file_name') or '').strip()
            chunk_index = int(item.get('chunk_index', 0) or 0)
            if not file_name:
                continue
            # GELIS32: selected documents may come from another project.
            doc_pid = item.get('project_id')
            doc_pid = int(doc_pid) if doc_pid is not None else project_id
            doc_pname = item.get('project_name')
            rows = db.execute_query(
                '''SELECT file_name, chunk_index, content
                   FROM doc_chunks
                   WHERE project_id = ? AND file_name = ? AND chunk_index = ?
                   LIMIT 1''',
                (doc_pid, file_name, chunk_index)
            )
            if rows:
                r = rows[0]
                selected_doc_parts.append(f"[{r[0]}#{r[1]}]\n{r[2]}")
                _add_doc_ref(r[0], r[1], r[2], doc_pid, doc_pname)
                continue

            # Fallback: if chunk not found, use project_documents extracted_text.
            doc_rows = db.execute_query(
                '''SELECT file_name, extracted_text
                   FROM project_documents
                   WHERE project_id = ? AND file_name = ?
                   LIMIT 1''',
                (doc_pid, file_name)
            )
            if doc_rows:
                dr = doc_rows[0]
                excerpt = (dr[1] or '')[:1400]
                if excerpt:
                    selected_doc_parts.append(f"[{dr[0]}#0]\n{excerpt}")
                    _add_doc_ref(dr[0], 0, excerpt, doc_pid, doc_pname)
        except Exception:
            continue

    if selected_doc_parts:
        doc_parts.extend(selected_doc_parts)

    if doc_hits:
        for hit in doc_hits:
            if hit.get('score', 0.0) > 0.30:
                formatted = f"[{hit['file_name']}#{hit['chunk_index']}]\n{hit['content']}"
                if formatted not in doc_parts:
                    doc_parts.append(formatted)
                    _add_doc_ref(
                        hit.get('file_name') or '', hit.get('chunk_index') or 0,
                        hit.get('content') or '',
                        hit.get('project_id'), hit.get('project_name'),
                    )

    if not doc_parts:
        fallback_hits = RagIndex.search_doc_chunks_fallback(
            project_id, query, limit=3, project_ids=project_ids
        )
        for hit in fallback_hits:
            doc_parts.append(f"[{hit['file_name']}#{hit['chunk_index']}]\n{hit['content']}")
            _add_doc_ref(
                hit.get('file_name') or '', hit.get('chunk_index') or 0,
                hit.get('content') or '',
                hit.get('project_id'), hit.get('project_name'),
            )

    if doc_parts:
        doc_block = '\n\n'.join(doc_parts[:3])

    inventory_block = _build_file_inventory(project_id) if include_inventory else ''

    system_prompt = (
        f"Sen '{project_name}' projesinin AI kod asistanısın. "
        "YALNIZCA Türkçe yanıt ver. "
        "Kesinlikle iç düşünce, plan, analiz adımları veya kanal/meta etiketleri (ör. think, thought, analysis, final) yazma. "
        "Sadece kullanıcıya gösterilecek nihai yanıtı üret. "
        "Aşağıdaki proje fonksiyonlarından yola çıkarak soruyu yanıtla. "
        "Proje dokümanlarında soru ile ilgili açık bilgi varsa cevabı öncelikle doküman içeriğine dayandır. "
        "Olabildiğince detaylı ve açıklayıcı ol. Teknik detaylara girmekten çekinme. Kodun ne yaptığını, nasıl çalıştığını, neden öyle yapıldığını anlat. Eğer kodda belirsizlikler varsa, mümkün olan en iyi tahminini yaparak bunları da açıklamaya çalış. Eğer kodun amacı veya işlevi hakkında kesin bir fikrin yoksa, bunu açıkça belirt ve olası senaryoları sıralayarak açıklamaya çalış. Kodun hangi problemleri çözmeye çalıştığını, hangi ihtiyaçlara hizmet ettiğini, hangi durumlarda kullanışlı olabileceğini anlat. Kodun güçlü ve zayıf yönlerini, potansiyel riskleri veya yan etkileri varsa bunları da açıklamaya çalış. Kodun nasıl geliştirilebileceği veya iyileştirilebileceği konusunda önerilerin varsa bunları da paylaş. Kodun genel bağlamını, kullanım senaryolarını ve teknik detaylarını mümkün olan en iyi şekilde açıklamaya çalış. "
        "Eğer soruyla ilgili fonksiyon bulunamazsa bunu açıkça belirt. "
        "Kod snippet'i verirken Markdown kullan.\n\n"
        "=== PROJE FONKSİYONLARI ===\n"
        f"{context_block}\n"
        "==========================="
        + (("\n\n=== PROJE DOKÜMANLARI ===\n" + doc_block + "\n========================") if doc_block else '')
        + (("\n\n=== PROJE DOSYA ENVANTERİ ===\n" + inventory_block + "\n==============================") if inventory_block else '')
    )
    refs.extend(doc_refs)
    return system_prompt, context_block, refs


def _stream_chat_response(user, messages, system_prompt, refs, max_tokens=None):
    """GELIS36: Shared SSE streaming response for project and general chat.

    Emits `event:refs` first, then token chunks as `data:` lines, and finally
    `data:[DONE]`. Rate-limit and error conditions are reported as
    `event:status` / `event:error` before `[DONE]`.
    """
    refs_json = json.dumps(refs, ensure_ascii=False)

    def generate():
        import re as _re

        try:
            client = LocalAIClient(user_id=user['id'] if user else None)

            # Send reference functions list first so the frontend can display links
            yield f"event:refs\ndata:{refs_json}\n\n"

            # Rate limit beklemesi varsa önce kullanıcıya bildir, sonra bekle.
            remaining = client.rate_limit_remaining()
            if remaining > 0:
                if remaining <= LLM_RATE_LIMIT_MAX_WAIT:
                    status_payload = json.dumps({
                        'message': (
                            f'Rate limit: yaklaşık {int(math.ceil(remaining))} '
                            'saniye bekleniyor...'
                        )
                    }, ensure_ascii=False)
                    yield f"event:status\ndata:{status_payload}\n\n"
                remaining = client.wait_for_rate_limit()
                if remaining > 0:
                    error_payload = json.dumps({
                        'error': (
                            f'{client.provider_display} rate limit aktif; yaklaşık '
                            f'{int(math.ceil(remaining))} saniye sonra tekrar deneyin.'
                        ),
                        'retry_after_seconds': remaining,
                    }, ensure_ascii=False)
                    yield f"event:error\ndata:{error_payload}\n\n"
                    yield "data:[DONE]\n\n"
                    return

            in_think = False
            in_reasoning_channel = False

            def _strip_think_blocks(text: str) -> str:
                nonlocal in_think
                if not text:
                    return ''

                out = text

                if in_think:
                    end_idx = out.find('</think>')
                    if end_idx == -1:
                        return ''
                    out = out[end_idx + len('</think>'):]
                    in_think = False

                while True:
                    start_idx = out.find(' thinking')
                    if start_idx == -1:
                        break
                    end_idx = out.find('</think>', start_idx)
                    if end_idx == -1:
                        out = out[:start_idx]
                        in_think = True
                        break
                    out = out[:start_idx] + out[end_idx + len('</think>'):]

                return out

            def _strip_reasoning_channel(text: str) -> str:
                nonlocal in_reasoning_channel
                if not text:
                    return ''

                out = text

                # Remove isolated metadata channel markers if they appear inline.
                out = _re.sub(r'<\|channel\|>\s*(?:assistant|final)\b', '', out, flags=_re.IGNORECASE)

                if in_reasoning_channel:
                    final_match = _re.search(r'<\|channel\|>\s*final\b', out, flags=_re.IGNORECASE)
                    if not final_match:
                        return ''
                    out = out[final_match.end():]
                    in_reasoning_channel = False

                while True:
                    thought_match = _re.search(r'<\|channel\|>\s*(?:thought|analysis)\b', out, flags=_re.IGNORECASE)
                    if not thought_match:
                        break

                    prefix = out[:thought_match.start()]
                    rest = out[thought_match.end():]
                    final_match = _re.search(r'<\|channel\|>\s*final\b', rest, flags=_re.IGNORECASE)

                    if final_match:
                        out = prefix + rest[final_match.end():]
                        continue

                    out = prefix
                    in_reasoning_channel = True
                    break

                # Remove any remaining serialized metadata tokens.
                out = _re.sub(r'<\|[^>]+\|>', '', out)
                return out

            for chunk in client.chat_stream(
                messages,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                disable_thinking=AI_DISABLE_THINKING,
            ):
                cleaned_chunk = _strip_think_blocks(chunk)
                cleaned_chunk = _strip_reasoning_channel(cleaned_chunk)
                if cleaned_chunk:
                    # SSE data lines must be single-line; keep newlines as escaped literals.
                    escaped = cleaned_chunk.replace('\n', '\\n')
                    if escaped:
                        yield f"data:{escaped}\n\n"

            yield "data:[DONE]\n\n"

        except GeneratorExit:
            return
        except Exception as e:
            logger.error(f"Chat stream error: {e}")
            try:
                payload = {'error': str(e)}
                retry_after = getattr(e, 'retry_after_seconds', None)
                if retry_after:
                    payload['retry_after_seconds'] = retry_after
                error_payload = json.dumps(payload, ensure_ascii=False)
                yield f"event:error\ndata:{error_payload}\n\n"
                yield "data:[DONE]\n\n"
            except GeneratorExit:
                return

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',  # disable Nginx buffering
        }
    )


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------

@bp.route('/project/<int:project_id>', methods=['POST'])
@check_project_access('read')
def chat_with_project(project_id):
    """Streaming SSE chat endpoint.
    
    Body JSON: { "message": "...", "history": [{"role": ..., "content": ...}, ...] }
    Response: text/event-stream  (each chunk: 'data: <token>\\n\\n', ends with 'data: [DONE]\\n\\n')
    """
    user = get_user_from_session()

    data = request.get_json(silent=True) or {}
    user_message = (data.get('message') or '').strip()
    history = data.get('history', [])  # list of {role, content}
    context_function_ids = data.get('context_function_ids') or None
    context_documents = data.get('context_documents') or None
    attachment_ids = data.get('attachments') or []
    cross_project = bool(data.get('cross_project'))
    max_tokens = data.get('max_tokens') or None
    if max_tokens:
        try:
            max_tokens = int(max_tokens)
        except (ValueError, TypeError):
            max_tokens = None

    if not user_message:
        return jsonify({'error': 'Mesaj boş olamaz'}), 400

    # Fetch project info
    proj_rows = db.execute_query('SELECT id, name FROM projects WHERE id = ?', (project_id,))
    if not proj_rows:
        return jsonify({'error': 'Proje bulunamadı'}), 404
    project_name = dict(proj_rows[0])['name']

    # GELIS32: cross-project context over the projects the user can read.
    project_ids = None
    if cross_project and user:
        project_ids = [p['id'] for p in get_user_projects(user['id'])]
        if project_id not in project_ids:
            project_ids.append(project_id)

    system_prompt, _, refs = _build_context(
        project_id,
        project_name,
        user_message,
        function_ids=context_function_ids,
        selected_docs=context_documents,
        project_ids=project_ids,
    )

    # GELIS29: inject chat-scoped attachments (not part of the project index).
    attachment_block, attachment_refs = _load_chat_attachments(project_id, user, attachment_ids)
    if attachment_block:
        system_prompt = system_prompt + '\n\n' + attachment_block
        refs.extend(attachment_refs)

    # Build message list for LLM
    messages = [dict(h) for h in history if h.get('role') in ('user', 'assistant')]
    messages.append({'role': 'user', 'content': user_message})

    log_audit(user, 'chat_message_sent', 'project', project_id,
              details=user_message[:100], request=request)

    return _stream_chat_response(user, messages, system_prompt, refs, max_tokens)


@bp.route('/general', methods=['POST'])
@login_required
def chat_general():
    """GELIS36: General chat across every project the user can read.

    Body JSON: { "message": "...", "history": [{"role": ..., "content": ...}, ...] }
    Response: text/event-stream (same format as the project chat).
    """
    user = get_user_from_session()

    data = request.get_json(silent=True) or {}
    user_message = (data.get('message') or '').strip()
    history = data.get('history', [])
    context_function_ids = data.get('context_function_ids') or None
    context_documents = data.get('context_documents') or None
    attachment_ids = data.get('attachments') or []
    max_tokens = data.get('max_tokens') or None
    if max_tokens:
        try:
            max_tokens = int(max_tokens)
        except (ValueError, TypeError):
            max_tokens = None

    if not user_message:
        return jsonify({'error': 'Mesaj boş olamaz'}), 400

    scope = [p['id'] for p in get_user_projects(user['id'])] if user else []
    if not scope:
        return jsonify({'error': 'Erişilebilir proje bulunamadı'}), 400

    system_prompt, context_block, refs = _build_context(
        scope[0],
        'Tüm Projeler',
        user_message,
        function_ids=context_function_ids,
        selected_docs=context_documents,
        project_ids=scope,
        include_inventory=False,
    )

    # GELIS38: chat-scoped attachments (project_id=0 for the general chat).
    attachment_block, attachment_refs = _load_chat_attachments(0, user, attachment_ids)
    if attachment_block:
        system_prompt = f"{system_prompt}\n\n{attachment_block}"
        refs = list(refs) + attachment_refs

    messages = [dict(h) for h in history if h.get('role') in ('user', 'assistant')]
    messages.append({'role': 'user', 'content': user_message})

    log_audit(user, 'chat_message_sent', 'general', None,
              details=user_message[:100], request=request)

    return _stream_chat_response(user, messages, system_prompt, refs, max_tokens)


@bp.route('/project/<int:project_id>/search', methods=['GET'])
@check_project_access('read')
def search_functions(project_id):
    """Quick function search for the chat autocomplete."""
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify([]), 200

    # GELIS32: optional cross-project search.
    cross_project = request.args.get('cross_project', '').lower() in ('1', 'true', 'yes', 'on')
    project_ids = None
    if cross_project:
        user = get_user_from_session()
        if user:
            project_ids = [p['id'] for p in get_user_projects(user['id'])]
        if not project_ids:
            project_ids = [project_id]
        elif project_id not in project_ids:
            project_ids.append(project_id)

    funcs = _search_functions(project_id, query, limit=15, project_ids=project_ids)
    result = []
    for f in funcs:
        qualified = f['function_name']
        if f.get('class_name'):
            qualified = f"{f['class_name']}.{qualified}"
        result.append({
            'name': qualified,
            'file': f.get('file_name', ''),
            'project_id': f.get('project_id'),
            'project_name': f.get('project_name'),
        })
    return jsonify(result), 200


# ------------------------------------------------------------------
# GELIS29: Chat-scoped attachment endpoints
# ------------------------------------------------------------------

def _save_chat_attachments(project_id: int, user) -> list | None:
    """Extract and persist uploaded chat attachments.

    `project_id=0` means the general (cross-project) chat. Returns the result
    list, or None when no files were submitted.
    """
    files = request.files.getlist('files') or request.files.getlist('file')
    if not files:
        return None

    _ensure_attachment_dir()
    _cleanup_old_attachments()

    results = []
    for storage in files:
        name = os.path.basename(storage.filename or '').strip()
        if not name:
            continue
        ext = os.path.splitext(name)[1].lower().lstrip('.')
        if ext not in CHAT_ATTACHMENT_ALLOWED_EXT:
            results.append({'name': name, 'error': f'Desteklenmeyen format: .{ext or "?"}'})
            continue

        att_id = uuid.uuid4().hex
        tmp_path = os.path.join(CHAT_ATTACHMENT_DIR, f'{att_id}.{ext}')
        try:
            storage.save(tmp_path)
            text = _extract_attachment_text(tmp_path, name)
        except Exception as exc:
            logger.warning(f"Chat attachment save/extract failed {name}: {exc}")
            text = ''
        finally:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass

        if not text or not text.strip():
            results.append({'name': name, 'error': 'Dosyadan metin çıkarılamadı'})
            continue

        meta = {
            'id': att_id,
            'name': name,
            'ext': ext,
            'size': len(text.encode('utf-8')),
            'chars': len(text),
            'text': text,
            'project_id': project_id,
            'user_id': user['id'] if user else None,
            'created_at': time.time(),
        }
        try:
            with open(_attachment_meta_path(att_id), 'w', encoding='utf-8') as fh:
                json.dump(meta, fh, ensure_ascii=False)
        except Exception as exc:
            logger.warning(f"Chat attachment persist failed {name}: {exc}")
            results.append({'name': name, 'error': 'Dosya kaydedilemedi'})
            continue

        results.append({
            'id': att_id,
            'name': name,
            'size': meta['size'],
            'chars': meta['chars'],
        })

    return results


def _delete_chat_attachment_meta(project_id: int, att_id: str, user) -> str:
    """Delete one attachment. Returns ok|not_found|forbidden|error."""
    if not re.fullmatch(r'[a-f0-9]{32}', att_id or ''):
        return 'invalid'

    path = _attachment_meta_path(att_id)
    if not os.path.exists(path):
        return 'not_found'

    try:
        with open(path, 'r', encoding='utf-8') as fh:
            meta = json.load(fh)
    except Exception:
        meta = {}

    user_id = user['id'] if user else None
    if int(meta.get('project_id') or 0) != int(project_id) or (
        user_id is not None and meta.get('user_id') not in (None, user_id)
    ):
        return 'forbidden'

    try:
        os.remove(path)
    except OSError as exc:
        logger.warning(f"Chat attachment delete failed {att_id}: {exc}")
        return 'error'

    return 'ok'


def _clear_chat_attachments_meta(project_id: int, user) -> int:
    """Delete every attachment for the current user/project (0 = general)."""
    user_id = user['id'] if user else None
    removed = 0

    if os.path.isdir(CHAT_ATTACHMENT_DIR):
        for entry in os.listdir(CHAT_ATTACHMENT_DIR):
            if not entry.endswith('.json'):
                continue
            path = os.path.join(CHAT_ATTACHMENT_DIR, entry)
            try:
                with open(path, 'r', encoding='utf-8') as fh:
                    meta = json.load(fh)
            except Exception:
                continue
            if int(meta.get('project_id') or 0) != int(project_id):
                continue
            if user_id is not None and meta.get('user_id') not in (None, user_id):
                continue
            try:
                os.remove(path)
                removed += 1
            except OSError:
                continue

    return removed


@bp.route('/project/<int:project_id>/attachments', methods=['POST'])
@check_project_access('read')
def upload_chat_attachments(project_id):
    """Upload PDF/DOC/DOCX/TXT/MD files for the current chat only.

    Files are extracted to text and stored outside the project/RAG index.
    Returns: { "attachments": [{id, name, size, chars} | {name, error}] }
    """
    user = get_user_from_session()
    results = _save_chat_attachments(project_id, user)
    if results is None:
        return jsonify({'error': 'Dosya bulunamadı'}), 400

    log_audit(user, 'chat_attachment_uploaded', 'project', project_id,
              details=', '.join(r.get('name', '') for r in results), request=request)

    return jsonify({'attachments': results}), 200


@bp.route('/project/<int:project_id>/attachments/<att_id>', methods=['DELETE'])
@check_project_access('read')
def delete_chat_attachment(project_id, att_id):
    """Delete a single chat attachment."""
    user = get_user_from_session()
    status = _delete_chat_attachment_meta(project_id, att_id, user)
    if status == 'invalid':
        return jsonify({'error': 'Geçersiz dosya kimliği'}), 400
    if status == 'forbidden':
        return jsonify({'error': 'Bu dosyaya erişim yetkiniz yok'}), 403
    if status == 'error':
        return jsonify({'error': 'Dosya silinemedi'}), 500
    return jsonify({'deleted': status == 'ok'}), 200


@bp.route('/project/<int:project_id>/attachments/clear', methods=['POST'])
@check_project_access('read')
def clear_chat_attachments(project_id):
    """Delete all chat attachments belonging to the current user/project."""
    user = get_user_from_session()
    removed = _clear_chat_attachments_meta(project_id, user)
    return jsonify({'removed': removed}), 200


# ------------------------------------------------------------------
# GELIS38: General (cross-project) chat attachments
# ------------------------------------------------------------------

@bp.route('/general/attachments', methods=['POST'])
@login_required
def upload_general_chat_attachments():
    """Upload chat-scoped files for the general (cross-project) chat."""
    user = get_user_from_session()
    results = _save_chat_attachments(0, user)
    if results is None:
        return jsonify({'error': 'Dosya bulunamadı'}), 400

    log_audit(user, 'chat_attachment_uploaded', 'general', None,
              details=', '.join(r.get('name', '') for r in results), request=request)

    return jsonify({'attachments': results}), 200


@bp.route('/general/attachments/<att_id>', methods=['DELETE'])
@login_required
def delete_general_chat_attachment(att_id):
    """Delete a single general-chat attachment."""
    user = get_user_from_session()
    status = _delete_chat_attachment_meta(0, att_id, user)
    if status == 'invalid':
        return jsonify({'error': 'Geçersiz dosya kimliği'}), 400
    if status == 'forbidden':
        return jsonify({'error': 'Bu dosyaya erişim yetkiniz yok'}), 403
    if status == 'error':
        return jsonify({'error': 'Dosya silinemedi'}), 500
    return jsonify({'deleted': status == 'ok'}), 200


@bp.route('/general/attachments/clear', methods=['POST'])
@login_required
def clear_general_chat_attachments():
    """Delete all general-chat attachments for the current user."""
    user = get_user_from_session()
    removed = _clear_chat_attachments_meta(0, user)
    return jsonify({'removed': removed}), 200
