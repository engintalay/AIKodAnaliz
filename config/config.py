"""Merkezi yapılandırma modülü.

.env dosyasından değerleri yükler; .env yoksa mevcut default'lar kullanılır.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# .env dosyası proje kökünde aranır
BASE_DIR = Path(__file__).parent.parent
load_dotenv(BASE_DIR / '.env')

# ---- Yollar ----
# AIKOD_DB_PATH: izole ortam / migration dry-run için DB yolunu override eder.
DATABASE_PATH = os.getenv('AIKOD_DB_PATH') or os.path.join(BASE_DIR, 'database', 'aikodanaliz.db')
UPLOAD_DIR = os.getenv('AIKOD_UPLOAD_DIR') or os.path.join(BASE_DIR, 'uploads')

# ---- Flask ----
FLASK_HOST = os.getenv('FLASK_HOST', '0.0.0.0')
FLASK_PORT = int(os.getenv('FLASK_PORT', '5000'))
FLASK_DEBUG = os.getenv('FLASK_DEBUG', 'true').lower() == 'true'
SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

# ---- Local AI provider defaults ----
AI_PROVIDER = os.getenv('AI_PROVIDER', 'lmstudio').strip().lower()
_lm_host = os.getenv('LMSTUDIO_HOST', 'localhost')
_lm_port = os.getenv('LMSTUDIO_PORT', '1234')
# LMSTUDIO_API_URL manuel belirtilmişse onu kullan; yoksa host+port'tan oluştur.
# Backward compatibility için mevcut env adları korunur.
LMSTUDIO_API_URL = os.getenv('LMSTUDIO_API_URL', f'http://{_lm_host}:{_lm_port}/v1')
LMSTUDIO_DEFAULT_MODEL = os.getenv('LMSTUDIO_DEFAULT_MODEL', 'local-model')
LMSTUDIO_MAX_TOKENS = int(os.getenv('LMSTUDIO_MAX_TOKENS', '1000'))
LMSTUDIO_TEMPERATURE = float(os.getenv('LMSTUDIO_TEMPERATURE', '0.7'))
LMSTUDIO_TOP_P = float(os.getenv('LMSTUDIO_TOP_P', '0.9'))
LMSTUDIO_REQUEST_TIMEOUT = int(os.getenv('LMSTUDIO_REQUEST_TIMEOUT', '900'))
# OpenAI-compatible sunucu API anahtarı (opsiyonel; boş = auth gönderilmez)
AI_API_KEY = os.getenv('AI_API_KEY', '').strip()
# DZT-15: Modelin düşünme (think/reasoning) üretimini provider parametreleriyle
# kapat. false yapılırsa model düşünür; çıktı temizliği yine de uygulanır.
AI_DISABLE_THINKING = os.getenv('AI_DISABLE_THINKING', 'true').lower() == 'true'

# ---- AI özet üretimi ----
# Toplu özet üretiminde eşzamanlı LLM isteği sayısı (thread havuzu boyutu).
AI_SUMMARY_WORKERS = max(1, int(os.getenv('AI_SUMMARY_WORKERS', '3')))
# Özet yanıtı için üst token sınırı; kod analizi max_tokens'ından bağımsızdır.
AI_SUMMARY_MAX_TOKENS = max(256, int(os.getenv('AI_SUMMARY_MAX_TOKENS', '2048')))

# ---- LLM rate limit ----
# 429/kota hatasında sunucu süre bildirmezse bu kadar saniye beklenir.
LLM_RATE_LIMIT_COOLDOWN = int(os.getenv('LLM_RATE_LIMIT_COOLDOWN', '60'))
# Sonraki istek en fazla bu kadar saniye bekletilir; daha uzun beklemede
# istek gönderilmez ve kalan süre kullanıcıya bildirilir.
LLM_RATE_LIMIT_MAX_WAIT = int(os.getenv('LLM_RATE_LIMIT_MAX_WAIT', '120'))

# ---- Embedding (RAG) ayarları ----
# Embedding sohbet sağlayıcısından bağımsızlandırılabilir:
#   EMBEDDING_API_URL boşsa sohbet api_url'i kullanılır.
#   EMBEDDING_API_KEY boşsa ve ayrı URL yoksa sohbet API anahtarı kullanılır.
EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL', 'text-embedding-nomic-embed-text-v1.5').strip()
EMBEDDING_API_URL = os.getenv('EMBEDDING_API_URL', '').strip()
EMBEDDING_API_KEY = os.getenv('EMBEDDING_API_KEY', '').strip()

# ---- Veritabanı ----
DB_CONNECTION_TYPE = os.getenv('DB_CONNECTION_TYPE', 'sqlite')
DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = int(os.getenv('DB_PORT', '5432'))
DB_NAME = os.getenv('DB_NAME', 'aikodanaliz')
DB_USER = os.getenv('DB_USER', 'admin')
DB_PASSWORD = os.getenv('DB_PASSWORD', '')

# ---- Admin ----
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'admin123')

# ---- Mattermost (GELIS41) ----
# Davet ve parola sıfırlama linkleri Mattermost DM ile gönderilir.
# MATTERMOST_URL + MATTERMOST_TOKEN tanımlıysa gönderim aktif olur.
MATTERMOST_URL = os.getenv('MATTERMOST_URL', '').strip().rstrip('/')
MATTERMOST_TOKEN = os.getenv('MATTERMOST_TOKEN', '').strip()
MATTERMOST_ENABLED = bool(MATTERMOST_URL and MATTERMOST_TOKEN)
# Uygulamanın dışarıdan erişilebilir taban adresi (davet linkleri için).
APP_BASE_URL = os.getenv('APP_BASE_URL', 'http://localhost:5000').strip().rstrip('/')

# ---- Self-registration (GELIS41) ----
# Boşsa self-registration kapalıdır. Doluysa kayıt sırasında bu anahtar istenir.
SELF_REGISTRATION_KEY = os.getenv('SELF_REGISTRATION_KEY', '').strip()
# Parola sıfırlama token geçerlilik süresi (dakika).
PASSWORD_RESET_TTL_MINUTES = int(os.getenv('PASSWORD_RESET_TTL_MINUTES', '60'))

# ---- Proje Limitleri ----
SUPPORTED_LANGUAGES = ['java', 'python', 'javascript', 'typescript', 'php',
                       'css', 'html', 'go', 'rust', 'c', 'cpp']
MAX_PROJECT_SIZE_MB = int(os.getenv('MAX_PROJECT_SIZE_MB', '100'))
CONTEXT_LIMIT_TOKENS = int(os.getenv('CONTEXT_LIMIT_TOKENS', '4000'))
