"""GELIS41: Mattermost bildirim entegrasyonu.

Davet ve parola sıfırlama linklerini Mattermost DM olarak gönderir.
Yapılandırma yoksa (MATTERMOST_URL/TOKEN boş) sessizce devre dışı kalır ve
çağıran taraf linki API yanıtında döndürür.
"""
import requests

from config.config import MATTERMOST_URL, MATTERMOST_TOKEN, MATTERMOST_ENABLED
from backend.logger import logger

_TIMEOUT = 10


class MattermostError(Exception):
    pass


def is_enabled():
    return MATTERMOST_ENABLED


def _headers():
    return {
        'Authorization': f'Bearer {MATTERMOST_TOKEN}',
        'Content-Type': 'application/json',
    }


def _get(path, **kwargs):
    return requests.get(f'{MATTERMOST_URL}/api/v4{path}', headers=_headers(), timeout=_TIMEOUT, **kwargs)


def _post(path, **kwargs):
    return requests.post(f'{MATTERMOST_URL}/api/v4{path}', headers=_headers(), timeout=_TIMEOUT, **kwargs)


def _bot_user_id():
    resp = _get('/users/me')
    if resp.status_code != 200:
        raise MattermostError(f'Bot kullanıcısı alınamadı: {resp.status_code}')
    return resp.json()['id']


def _user_id_by_email(email):
    resp = _get(f'/users/email/{email}')
    if resp.status_code != 200:
        raise MattermostError(f'Mattermost kullanıcısı bulunamadı ({email}): {resp.status_code}')
    return resp.json()['id']


def _direct_channel(bot_id, target_id):
    resp = _post('/channels/direct', json=[bot_id, target_id])
    if resp.status_code not in (200, 201):
        raise MattermostError(f'DM kanalı açılamadı: {resp.status_code}')
    return resp.json()['id']


def send_dm(email, message):
    """Belirtilen e-posta adresine Mattermost DM gönderir.

    Returns: (ok: bool, detail: str)
    """
    if not is_enabled():
        return False, 'Mattermost yapılandırılmamış'
    if not email:
        return False, 'E-posta adresi yok'
    try:
        bot_id = _bot_user_id()
        target_id = _user_id_by_email(email)
        channel_id = _direct_channel(bot_id, target_id)
        resp = _post('/posts', json={'channel_id': channel_id, 'message': message})
        if resp.status_code not in (200, 201):
            raise MattermostError(f'Mesaj gönderilemedi: {resp.status_code}')
        return True, 'Gönderildi'
    except Exception as e:
        logger.warning(f'Mattermost DM gönderilemedi ({email}): {e}')
        return False, str(e)
