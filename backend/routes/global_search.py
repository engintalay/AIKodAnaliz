"""GELIS35: Global search across all accessible projects."""
from flask import Blueprint, request, jsonify

from backend.rag_index import RagIndex
from backend.permission_manager import get_user_from_session, get_user_projects
from backend.logger import logger

bp = Blueprint('global_search', __name__, url_prefix='/api/search')


@bp.route('/global', methods=['GET'])
def global_search():
    """Search functions across every project the current user can read.

    Query params:
      q      — search text (required)
      limit  — max results (default 50, capped at 200)
    """
    user = get_user_from_session()
    if not user:
        return jsonify({'error': 'Giriş gerekli'}), 401

    query = (request.args.get('q') or '').strip()
    if not query:
        return jsonify({'error': 'Sorgu boş olamaz'}), 400

    try:
        limit = int(request.args.get('limit', 50))
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(limit, 200))

    try:
        projects = get_user_projects(user['id'])
        project_ids = [p['id'] for p in projects]
        if not project_ids:
            return jsonify({'query': query, 'count': 0, 'results': []})

        results = RagIndex.search_global(query, project_ids, limit=limit)
        return jsonify({'query': query, 'count': len(results), 'results': results})
    except Exception as e:
        logger.error(f"Global search failed: {e}")
        return jsonify({'error': 'Arama sırasında hata oluştu'}), 500
