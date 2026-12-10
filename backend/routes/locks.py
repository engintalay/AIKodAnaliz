"""GELIS43: Proje duzenleme kilitleri ve presence (SSE).

Ayni projeyi ayni anda birden fazla kullanicinin duzenlemesini engeller.
- Kilit TTL'i 120 saniyedir; istemci heartbeat ile yeniler.
- Kilit sahibi olmayan kullanici yazma denerse 409 alir.
- Presence SSE akisi, projeyi kimin duzenledigini periyodik olarak yayinlar.
"""
import json
import time
from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, jsonify, request, stream_with_context

from backend.database import db
from backend.logger import log_audit
from backend.permission_manager import (
    check_project_access, get_user_from_session,
)

locks_bp = Blueprint('locks', __name__, url_prefix='/api/projects')

LOCK_TTL_SECONDS = 120
PRESENCE_INTERVAL_SECONDS = 3
PRESENCE_MAX_SECONDS = 300


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S') if dt else None


def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace('Z', '').split('.')[0])
    except ValueError:
        return None


def _purge_expired(project_id=None):
    """Suresi dolmus kilitleri temizle."""
    now = _iso(_now())
    if project_id is None:
        db.execute_update(
            'DELETE FROM project_locks WHERE expires_at IS NOT NULL AND expires_at < ?',
            (now,),
        )
    else:
        db.execute_update(
            'DELETE FROM project_locks WHERE project_id = ? AND expires_at IS NOT NULL AND expires_at < ?',
            (project_id, now),
        )


def _get_lock(project_id):
    rows = db.execute_query(
        '''SELECT l.*, u.username
           FROM project_locks l
           LEFT JOIN users u ON u.id = l.user_id
           WHERE l.project_id = ?''',
        (project_id,),
    )
    if not rows:
        return None
    lock = dict(rows[0])
    expires = _parse_dt(lock.get('expires_at'))
    if expires and expires < _now():
        db.execute_update('DELETE FROM project_locks WHERE project_id = ?', (project_id,))
        return None
    return lock


def _lock_payload(lock):
    if not lock:
        return None
    return {
        'project_id': lock['project_id'],
        'user_id': lock['user_id'],
        'username': lock.get('username'),
        'acquired_at': lock.get('acquired_at'),
        'expires_at': lock.get('expires_at'),
    }


def _acquire(project_id, user):
    _purge_expired(project_id)
    existing = _get_lock(project_id)
    now = _now()
    expires = _iso(now + timedelta(seconds=LOCK_TTL_SECONDS))

    if existing and existing['user_id'] != user['id']:
        return None, existing

    if existing:
        db.execute_update(
            'UPDATE project_locks SET expires_at = ? WHERE project_id = ?',
            (expires, project_id),
        )
    else:
        db.execute_update(
            '''INSERT INTO project_locks (project_id, user_id, acquired_at, expires_at)
               VALUES (?, ?, ?, ?)''',
            (project_id, user['id'], _iso(now), expires),
        )
    return _get_lock(project_id), None


@locks_bp.route('/<int:project_id>/lock', methods=['GET'])
@check_project_access('read')
def get_lock(project_id):
    lock = _get_lock(project_id)
    return jsonify({'lock': _lock_payload(lock)}), 200


@locks_bp.route('/<int:project_id>/lock', methods=['POST'])
@check_project_access('write')
def acquire_lock(project_id):
    user = get_user_from_session()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    lock, conflict = _acquire(project_id, user)
    if conflict:
        return jsonify({
            'error': 'Proje başka bir kullanıcı tarafından düzenleniyor',
            'lock': _lock_payload(conflict),
        }), 409
    log_audit(user, 'project_lock_acquire', 'project', project_id, request=request)
    return jsonify({'lock': _lock_payload(lock)}), 200


@locks_bp.route('/<int:project_id>/lock/heartbeat', methods=['POST'])
@check_project_access('write')
def heartbeat_lock(project_id):
    user = get_user_from_session()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    lock = _get_lock(project_id)
    if not lock:
        return jsonify({'error': 'Kilit bulunamadı', 'lock': None}), 404
    if lock['user_id'] != user['id']:
        return jsonify({
            'error': 'Kilit başka bir kullanıcıya ait',
            'lock': _lock_payload(lock),
        }), 409
    expires = _iso(_now() + timedelta(seconds=LOCK_TTL_SECONDS))
    db.execute_update(
        'UPDATE project_locks SET expires_at = ? WHERE project_id = ?',
        (expires, project_id),
    )
    return jsonify({'lock': _lock_payload(_get_lock(project_id))}), 200


@locks_bp.route('/<int:project_id>/lock', methods=['DELETE'])
@check_project_access('write')
def release_lock(project_id):
    user = get_user_from_session()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    lock = _get_lock(project_id)
    if lock and lock['user_id'] != user['id']:
        return jsonify({
            'error': 'Kilit başka bir kullanıcıya ait',
            'lock': _lock_payload(lock),
        }), 409
    db.execute_update('DELETE FROM project_locks WHERE project_id = ?', (project_id,))
    log_audit(user, 'project_lock_release', 'project', project_id, request=request)
    return jsonify({'message': 'Kilit bırakıldı'}), 200


@locks_bp.route('/<int:project_id>/presence', methods=['GET'])
@check_project_access('read')
def presence_stream(project_id):
    """SSE: proje kilidi/presence durumunu periyodik yayinlar."""
    user = get_user_from_session()

    def generate():
        started = time.time()
        last = None
        while time.time() - started < PRESENCE_MAX_SECONDS:
            lock = _get_lock(project_id)
            payload = {
                'project_id': project_id,
                'lock': _lock_payload(lock),
                'viewer_id': user['id'] if user else None,
            }
            text = json.dumps(payload, ensure_ascii=False)
            if text != last:
                yield f'data: {text}\n\n'
                last = text
            else:
                yield ': keepalive\n\n'
            time.sleep(PRESENCE_INTERVAL_SECONDS)

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
        },
    )
