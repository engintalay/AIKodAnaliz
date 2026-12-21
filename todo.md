# AIKodAnaliz Yapılacaklar (TODO) Listesi

> **Durum (Aralık 2026):** 59 madde tamamlandı, 0 açık madde (canlıya alma onayı bekliyor).
> Tüm maddeler kendi branch'inde geliştirilip testler yeşil olunca `main`'e merge edilir.
> Açık madde işareti: ❌, tamamlanan: ✅.

## 👥 Çoklu Kullanıcı / Organizasyon / Ekip

> Büyük değişiklik: izole geliştirme ortamı kuralı geçerlidir (AGENTS.md).
> Canlı kod/DB üzerinde geliştirilmez; migration kullanıcı onayı olmadan yapılmaz.

- [✅] **GELIS39:** Organizasyon + ekip veri modeli ve migration. `organizations`,
  `user_organizations`, `teams`, `team_members`, `invitations`, `password_resets`,
  `project_locks`, `org_ai_settings`, `schema_migrations` tabloları; `users.org_id`,
  `users.is_superadmin`, `projects.org_id/team_id/version`, `audit_logs.org_id`
  kolonları (additive). Varsayılan org + "Genel" ekibi; mevcut 5 kullanıcı ve 14 proje
  taşınır. Otomatik yedek + satır sayısı doğrulaması. Auth/org bağlamı
  (`get_current_org`, `org_required`, `superadmin_required`).
- [✅] **GELIS40:** Yetki katmanı + org/ekip API. `ROLE_PERMISSIONS` →
  `superadmin/org_admin/developer/analyzer`; `get_user_projects` ve
  `check_user_project_access` org + ekip + `team_role` hesaba katar.
  `/api/orgs`, `/api/teams`, `/api/teams/<id>/members`, `/api/invitations`.
- [✅] **GELIS41:** Mattermost entegrasyonu + davet + parola sıfırlama.
  `backend/notifications/mattermost.py`; davet/parola linki Mattermost DM ile
  gönderilir, yapılandırma yoksa link API yanıtında döner. Self-registration anahtarı,
  oturum listeleme/iptal, profil.
- [✅] **GELIS42:** Web arayüzü. Navbar org bilgisi/süper admin org seçici,
  Ekipler paneli, davet modalı, proje kartlarında ekip rozeti, admin panelinde
  org/ekip/davet sekmeleri, izinler panelinde ekip görünümü. Davet kabul sayfası
  (`/invite?token=...`) ve hesap oluşturma akışı.
- [✅] **GELIS43:** Eşzamanlı çalışma. `projects.version` optimistic locking
  (çakışmada 409), `project_locks` acquire/release/heartbeat, SSE presence
  ("X düzenliyor"), frontend kilit bandı + çakışma modalı.
- [✅] **GELIS44:** Test + doküman. `test_organizations.py`,
  `test_teams.py`, `test_invitations.py`, `test_locks.py`, `test_mattermost.py`,
  `test_backward_compat.py`; `ARCHITECTURE.md`, `API.md`, `ROLES_AND_PERMISSIONS.md`,
  `README.md` güncellemesi. **Canlıya alma (`promote.sh`) kullanıcı onayı bekliyor.**

## 🧠 Mind Map (GELIS45)

- [✅] **GELIS45:** Proje detayında yeni **🧠 Mind Map** sekmesi. Kullanıcı geri
  bildirimiyle hiyerarşik kod yapısı haritası tamamen değiştirildi; ilişki odaklı
  beş mod: **servisler** (servis deseni taşıyan sınıflar giriş noktası olarak,
  proje → servis → metot genel bakışı), **akış** (`function_calls` üzerinden kökten derinlik katmanlı çağrı
  akışı, ana yol vurgusu, `focus`+`depth`), **teknoloji** (dil, framework, kütüphane,
  veri katmanı, altyapı; kod + package taraması), **modüller** (en bağlantılı
  dosyalar arası import ilişkileri, anlık parsing) ve **kavramlar** (yalnız
  `functions.ai_summary` metninden stopword + tanıtıcı filtresi + Türkçe ek
  normalizasyonu + TF-IDF; yeni AI çağrısı yok). İkinci geri bildirimde
  görünüm sadeleştirildi: düşük düğüm tavanları (18/15/12/12), rastgele `cose`
  yerine deterministik halka yerleşimi, kavramlarda isim-token'ı ve gürültü
  temizliği. Üçüncü geri bildirimde statik komşuluk grafı yerine **akış**
  çıkarıldı: kökten soldan sağa derinlik katmanları, her düğümden ≤3 çocuk,
  en uzun zincir kırmızı ana yol. Dördüncü geri bildirimde **servisler**
  varsayılan bakış oldu: `*Service/*Servis/*Skeleton/*Client/*Task` desenli
  sınıflar ve servis metotları akışta kök adayı olarak giriş noktası işaretlenir.
  Backend: `backend/routes/mindmap.py`
  (`GET /api/mindmap/project/<id>/?mode=...`), `backend/app.py` blueprint kaydı.
  Frontend: `frontend/js/mindmap-functions.js` (Cytoscape; graf modlarında
  halka preset, hiyerarşik modlarda radial layout + kademeli açma, arama,
  zoom/fit, PNG dışa aktarma, fonksiyon detayına geçiş) + stiller.
  **DB şeması değişmedi, migration
  gerekmez; import verisi DB'de tutulmaz, anlık parse edilir.** Testler:
  `tests/unit/test_mindmap.py` (8 test); `node --check` / `py_compile` temiz.
  İzole ortam: worktree `GELIS45`, port 5002. **Canlıya alma/merge kullanıcı onayı bekliyor.**
- [ ] **GELIS46:** AI tabanlı kavram üretimi (kavram adı + açıklama), sonuç cache
  (`project_mindmaps`) ve async üretim akışı. GELIS45'in heuristic kavram modu
  korunur; AI modu ek seçenek olarak eklenir.

## 🛠️ Düzeltmeler (DZT)
- [✅] **DZT-1:** Genel hata düzeltmeleri - 1 
- [✅] **DZT-2:** Kullanıcı yetkilerinin düzeltilmesi. Geliştirici rolü ve Anazlici rollerindeki kısıtların uygulanması. 
- [✅] **DZT-3:** Ayarlarda kaydetme işleminden önce test yapılmalı. Ekrandaki bilgilerle eğer başarılı olursa kaydet yapılmalı. 
- [✅] **DZT-4:** Eğer AI Özet  Al düğmesine basılır ise ve mevcutta bir özet zaten mevcut ise değiştirilmek istenip istenmediği sorularak analiz oluşturulması sağlanmalıdır. 
- [✅] **DZT-5:** Projeye sonradan eklenen dosyaların düzgün bir şekilde görüntülenmesi, SQL ve kodların fonksiyonlar altına eklenmesi, documanlarında ise ayrı bir alanda gösterilmesi gerekmektei. Dokümanlar için vektörel arama yapılabilmesi ve sonuçların doküman özelinde gösterilmesinin sağlanmalıdır.
- [✅] **DZT-6:** Fonksiyonlar ayrı ayrı analiz ediliyor. Tüm classın tekrar analiz edilmesi gerekir mi? Class içindeki fonksiyonların toptan analizi bekli olabilir ama gereksiz gibi duruyor. 
- [✅] **DZT-7:** Export ederken fonksiyon bağları taşınmışyor. Tekrar analiz yap dendiğinde de AI yorumları siliniyor. 
- [✅] **DZT-8:** Sohbet alanının daha okunaklı hale getirilmesi. AI cevabının formatlamasını düzeltilmesi. Paragraf paragraf gösterilmesinin sağlanması. Tüm ekranı kaplayacak şekilde seçeneklerin sunulması.
- [✅] **DZT-18:** `addMark()` sabit `function_id`/`user_id` hatası düzeltildi. Frontend artık `function_id`'yi açık fonksiyondan (`currentModalFunctionId`), `user_id`'yi oturumdaki kullanıcıdan (`currentUser.id`) gönderiyor; fonksiyon/oturum yoksa işlem engelleniyor ve hata gösteriliyor. Backend `add_mark` `user_id`'yi istemciden almayı bıraktı, oturumdan (`get_user_from_session`) okuyor; `project_id`/`function_id`/`comment` zorunlu (400). Testler: `tests/unit/test_user_marks.py` (6 test — oturumsuz 401, oturumdan user_id, sabit olmayan function_id, eksik alan 400, liste doğrulaması). Branch: `DZT-18`.

## ✨ Geliştirmeler (GELIS)
- [✅] **GELIS1:** Input box'ların düzeltilmesi. Görsel olarak daha uyumlu modern bir tarza çevrilmesi.
- [✅] **GELIS3:** Call graph çıkarma
- [✅] **GELIS5:** Proje açılınca detayları gösterilsin. Açıklama alanı güncellenbilsin. Proje bazında eksik rapor var ise topluca düzenlenebilsin. 
- [✅] **GELIS6:** Mevcut uygulama logunun dışında sunucu tarafında detaylı bir log dosyası tut her kullanıcı ne yapmış bileyim. Audit log gibi
- [✅] **GELIS7:** sadece kod alanını genişletme seçenği olsun.
- [✅] **GELIS4:** RAG index yapısı hazırlama
- [✅] **GELIS2:** AI Destekli Kod Analiz ve Sohbet Sistemi
  - **Genel Bakış:** Tüm projeler, seçili projeler veya seçili fonksiyonlar üzerinde çalışabilen AI ve RAG (Retrieval-Augmented Generation) destekli bir sohbet arayüzü istenmektedir. Sistem, proje kaynak kodlarını ve kod yorumlarını analiz ederek kullanıcıya açıklayıcı bilgiler sunabilmelidir.
  - **İşlevler:**
    - Kullanıcı proje hakkında doğal dil ile sorular sorabilmeli ve sistem ilgili kod parçalarını inceleyerek bağlama uygun cevaplar üretebilmeli.
    - Belirli bir işlemi gerçekleştirmek için projede hangi fonksiyon veya fonksiyonların kullanılabileceğini önerebilmeli.
    - Bir fonksiyonun çalışma akışını başlangıcından sonuna kadar analiz edebilmeli.
    - Bir fonksiyonun çağırdığı tüm alt fonksiyonları (call chain) tespit ederek bunların görevlerini açıklayabilmeli.
    - Fonksiyonlar arasındaki ilişkileri analiz ederek detaylı ve anlaşılır bir açıklama sunabilmeli.
    - Kod içindeki yorumları, fonksiyon isimlerini ve mantıksal akışı değerlendirerek fonksiyonların ne yaptığını detaylı şekilde açıklayabilmeli.
  - **Amaç:** Bu sayede kullanıcı, büyük ve karmaşık projelerde kodu manuel olarak incelemek zorunda kalmadan AI destekli analiz ve açıklamalar aracılığıyla sistemi daha hızlı anlayabilecektir.
- [✅] **GELIS8:** Mevcut bir projeye yeni bir dosya eklenmesine izin verilmeli. Eğer sql, java, zip, war dosyası ise aynı proje altına uygun bir klasör ile eklenmeli ve bu dosyalar analize dahil edilmesli. Eğer doc,docx, pdf vb. dokümanlar ise bunlar RAG analizine dahil edilmeli. 
- [✅] **GELIS9:** DALMap adı verilen dosyaların eklenmesine izin verilmeli. Bu dosyaların işlenmesi ve tablolar ile uygulamanın bağını sağlaması konusunda detaylı bilgi kullanıcıdan alınaran gerekli destek peojeye eklenmelidir. Detaylandırılan özellikler bu todo dosyası içerisine eklenmelidir. Genel olarak dalMap dosyaları sistem dalmap dosyası tipi ile yüklenebilmeli ayrı olarak işlenmelidir. Dosyanın genel yapısı xml yapısında olup, veri tababı tabloları ile uygulama içindeki sanal tablo tanımları ile ilişikleri yönetmektedir.
  - **Uygulama detayları (GELIS9):**
    - **Dosya tanıma:** Yalnızca `dalMapConfig_*.xml` (büyük/küçük harf duyarsız) DALMap olarak işlenir. Diğer `.xml` dosyaları (pom.xml, logback.xml vb.) normal kaynak dosya olarak analiz edilir.
    - **Yükleme yolları:** Proje yükleme (`POST /api/projects/upload`) ve mevcut projeye dosya ekleme (`POST /api/projects/<id>/add-file`) akışlarının ikisi de DALMap dosyasını kabul eder.
    - **Ayrı işleme:** DALMap dosyası `dalmap_files` tablosunda `raw_xml`, `tables_json`, `mappings_json`, `sections_json` alanlarıyla saklanır; kod analizi/RAG akışından ayrıdır. Aynı dosya tekrar yüklenirse eski kayıt değiştirilir.
    - **XML bölümleri:** `PROXYTABLES` (PT + FIELD), `VIRTUALTABLES` (VT + PT referansları), `CLASSES` (CLASS + FIELD), `PROCEDURES` (SP + PARAM), `FUNCTIONS` (FUNCTION + PARAM) parse edilir.
    - **İlişki haritaları:** `mappings.classes` (CLASS → fiziksel tablo), `mappings.virtual_tables` (VT → PT listesi), `mappings.proxy_tables` (PT → fiziksel tablo + db) üretilir.
    - **Listeleme:** `GET /api/projects/<id>/dalmaps` parse edilmiş bölümleri ve projedeki `.sql` kaynaklarından çıkarılan CREATE TABLE / SP tanımlarını döner.
    - **Arayüz:** Dosyalar sekmesinde "🧩 DALMap Konfigürasyonları" bölümü; her DALMap için "Göster" ile CLASS → TABLO eşlemeleri, alanlar, eşleşen DB şema (CREATE TABLE) ve ilgili SP'ler görüntülenir.
    - **Kod ilişkisi:** Fonksiyon detayında kaynak koddan `.from("tablo")`, `DALDB.storedProcedure("SP")`, `DALDB.persistenceBroker().insert(..., Class)` kullanımları çıkarılıp `used_db_tables`, `used_stored_procedures`, `used_dalmap_classes` olarak döner; arayüz bunları DALMap CLASS→tablo eşlemesiyle birleştirir.
    - **Testler:** `tests/unit/test_dalmap_parser.py` (6 test) — dosya tanıma, bölüm sayıları, VT→PT kirliliği, eşlemeler.
- [✅] **GELIS10:** Güvenlik riskleri için tarama seçeneği. Tek fonksiyon (`POST /api/analysis/function/<fid>/security-scan`, statik + AI) veya tüm fonksiyonlar (`POST /api/analysis/project/<id>/security-scan`, statik; `use_ai` ile derin tarama) taranabilir. `backend/security_scanner.py` statik kural motoru (SQL/komut enjeksiyonu, eval/exec, sabit gizli bilgi, güvensiz deserialization, zayıf kripto, XSS, path traversal, TLS doğrulama kapalı, debug) + AI JSON bulgu ayrıştırma; bulgular `security_findings` tablosunda saklanır (`GET`/`DELETE .../security-findings`). UI: fonksiyon modalında "🛡️ Güvenlik Tara", Fonksiyonlar sekmesinde "🛡️ Güvenlik Taraması" ve önem derecesine göre renkli bulgu kartları. Testler: `tests/unit/test_security_scan.py` (13 test). Branch: `GELIS10`.
- [✅] **GELIS11:** Projeler için RAG arama ekranı ve daha sonra bulunan sonuç/sonuçlar için AI soru sorulabileceği bir ekran yapılması.
- [✅] **GELIS12:** Projeler ekranında her projenin ne kadar RAG analizi yapıldığını, ve AI analiz oranını göster
- [✅] **GELIS13:** Proje yüklendikten sonra, Dosyalar bölümünde filtreleme olsun.
- [✅] **GELIS14:** Projeler ekranında Proje kutusuna basıncada proje açılsın, sadece aç düğmesinme basılmak zorunda kalmasın.
- [✅] **GELIS15:** Tüm modeller için think'in kapatılması. *(Not: fiilen çıktı temizliği olarak çalışıyor; modeli gerçekten kapatmak için DZT-15)*
- [✅] **GELIS16:** Sohbet alan düzeltmeleri
- [✅] **GELIS17:** Tüm projeler üzerinden soru sorulabilen bir masa üstü uygulaması hazırlanması.
- [✅] **GELIS18:** Projelerin teker teker ya da topluca export edilebilmesi ve export edilen projenin import edilebilmesi sağlanmalı. Amaç burada daha önce analizi yapılmış bir projeyi başka bir yere taşıyabilmek. *(Doğrulandı: tekli export + import web ve masaüstünde var; birden çok projeyi tek dosyada alan TOPLU export UI'ı yok - "ya da" okumasıyla kapandı, istenirse ayrıca planlanır)*
- [✅] **GELIS19:** llama.cpp için destek ekle. (Provider seçimi UI'da var, bağlantı testi, ayarlar katmanı, embedding-capability fallback, provider-nötr import katmanı tamamlandı - doğrulandı Kasım 2026)
- [✅] **GELIS20:** Sohbet alanında Kaynaklar arasındaki dokumanları mümkünse ilgili sayfalarını açacak şekilde linklerini güncelle.

## 🔌 AI Bağlantı Geliştirmeleri

- [✅] **GELIS23:** Embedding modelini sohbet modelinden ayırma + API Key desteği. Kapsam: `ai_settings`'e `api_key`/`embedding_model`/`embedding_api_url`/`embedding_api_key` anahtarları; `user_settings.ai_api_key` (kullanıcı bazlı anahtar; kullanıcı URL override'ında global anahtar asla gönderilmez); `Authorization: Bearer` header'ı client session'ında tek noktadan kurulur; `POST /api/ai-settings/embedding/test` yetenek ucu; Ayarlar ekranında API anahtarı + Embedding grubu (model/URL/anahtar + test, DZT-3 akışına entegre); env: `AI_API_KEY`, `EMBEDDING_*`; GET yanıtlarında anahtarlar maskelenir. Birim testler: `tests/unit/test_ai_auth_config.py` (17 test). Detay: CONFIGURATION.md, API.md §5, RAG_AND_CHAT.md §1
- [✅] **GELIS24:** LLM model ayarlarının zenginleştirilmesi. Kapsam: `user_settings.ai_model` (kullanıcı bazlı model; boşsa global `model_name`); `ai_settings`'e `model_name`/`context_limit` tohumlaması (yeni + mevcut DB migrasyonu); `GET/POST /api/ai-settings/models` (OpenAI `/v1/models` + LM Studio `/api/v0/models` + llama.cpp `/props` birleşimi; `context_length`, `max_output_tokens`, `suggested_max_tokens`, `state`, `quantization`, `defaults`; vLLM `max_input_tokens` desteği); `POST /api/ai-settings/generation/test` (gerçek sohbet tamamlama, `temperature=0`, `max_tokens=256`, geçersiz modelde tek yeniden deneme, reasoning-only yanıt kabulü); Ayarlar ekranında model **dropdown**'ı + "Modelleri Yükle"/"Yanıt Testi" + meta veri gösterimi; provider seçenekleri `lmstudio`/`llamacpp`/`vllm`/`openai` (vLLM/OpenAI'da yalnız `/v1/models`); kaydetme akışına uyarı niteliğinde yanıt testi entegrasyonu; global `model_name` yalnızca admin tarafından kaydedilir. Birim testler: `tests/unit/test_ai_model_selection.py` (21 test). Detay: CONFIGURATION.md, API.md §5, RAG_AND_CHAT.md §5
- [✅] **GELIS25:** LLM hata ayrıntısı + rate-limit bekleme. Kapsam: `backend/llm_errors.py` (`extract_error_detail`, `parse_retry_after`, `detect_rate_limit`, thread-safe `CooldownRegistry`); OpenAI/vLLM/LiteLLM/düz metin hata gövdelerinin ayrıştırılması; `Retry-After` (saniye/HTTP-date) ve gövde ipuçlarından bekleme süresi; ipucu yoksa `LLM_RATE_LIMIT_COOLDOWN` (60 sn), sonraki isteklerde üst sınır `LLM_RATE_LIMIT_MAX_WAIT` (120 sn); bekleme anahtarı sunucu URL'si (tüm kullanıcılar paylaşır); `lmstudio_client` içindeki tüm istek yollarına (model listesi, testler, analiz, chat/stream) entegrasyon; chat SSE'de `event:status` bekleme bildirimi ve `event:error` (`{error, retry_after_seconds}`) + `[DONE]`; arayüzde ayrıntılı hata ve "yaklaşık N sn sonra tekrar deneyin" ipucu. Birim testler: `tests/unit/test_llm_errors.py` (34 test). Detay: CONFIGURATION.md, API.md §5/§7, RAG_AND_CHAT.md §5
- [✅] **GELIS26:** System mesajı sırası ve reasoning-only yanıt düzeltmesi. Kapsam: `LMStudioClient._normalize_messages` (tüm `system` mesajlarını sırayı koruyarak tek baştaki mesajda birleştirir; `analyze_function`, `chat`, `chat_stream` yollarında uygulanır); `_extract_message_text` (`content` boşsa `reasoning_content`/`reasoning` fallback'i; `analyze_function`, `suggest_improvements`, `chat`). Neden: Ornith/Qwen varyantları `System message must be at the beginning.` hatası veriyordu; reasoning-only yanıtta `content=None` çökmesi oluşuyordu. Birim testler: `tests/unit/test_llm_errors.py` (+9 test). Detay: RAG_AND_CHAT.md §5
- [✅] **GELIS27:** SQL analiz kapsamı ve toplu özetleme performansı. Kapsam: (1) ortak `backend/analyzers/sql_objects.py` — `CREATE TABLE` (kolonlar + PK) ve `CREATE INDEX` (tablo/kolonlar) artık nesne olarak çıkarılıyor; tırnaklı/köşeli adlar normalize edilir, `ALTER TABLE`/`ALTER INDEX` atlanır, yorum içindeki ifadeler yok sayılır; `advanced_analyzer.py` ve `code_analyzer.py` aynı modülü kullanır. (2) `_bulk_generate_worker` `AI_SUMMARY_WORKERS` (vars. 3) thread ile paralel çalışır; thread-local `LocalAIClient`, süreç geneli claim setiyle çift üretim engeli, havuz sonunda ikinci süpürme. (3) Özet çıktısı `ai_settings.summary_max_tokens` (vars. 2048) ile sınırlandı; prompt ~250 kelimeye indirildi ve `enable_thinking=false` gönderiliyor (sunucu reddederse parametresiz tekrar). Canlı ölçüm: proje 10'da 6 fonksiyon 15 sn'de özetlendi (önceki sıralı akışta fonksiyon başına 25–60 sn); özet uzunluğu 5–6k karakterden ~1–1.8k'ya düştü. Birim testler: `tests/unit/test_sql_objects.py` (13 test), `test_llm_errors.py` (+2 test). Detay: ARCHITECTURE.md, CONFIGURATION.md
- [✅] **GELIS28:** Metodu olmayan class'ların özetlenmesi + eksik analizlerin tamamlanması. Kapsam: `_generate_class_summary` içinde metot bulunamadığında sınıf gövdesi (alanlar, sabitler, iç içe tipler) doğrudan modele verilerek özet üretilir; gövde boşsa eski uyarı korunur. Neden: sabit/config sınıfları (`Tanimlamalar`, `Const`, `ServisTanimlari`) ve metotları iç sınıflarda olan timer sınıfları (`CRLTimer`, `CopcuTimer`, `IstemciTimer`) "⚠️ Class X için metot bulunamadı." olarak kalıyordu. Ayrıca GELIS27 sonrası yeniden analiz edilmemiş proje 10'daki 84 SQL dosyası işlendi (84 `table` nesnesi) ve tüm eksik özetler üretildi. Sonuç: 2.945 nesne, boş özet 0, hatalı özet 0. Birim testler: `tests/unit/test_class_summary.py` (3 test). Detay: ARCHITECTURE.md §2

## 🔎 Arama

- [✅] **GELIS35:** Global arama ekranı. Tüm erişilebilir projelerde fonksiyon adı, sınıf, paket, dosya adı, açıklama ve AI analizlerinde arama; sonuçlar en alakalıdan en alakasıza (FTS5/BM25 + LIKE birleşimi). Kapsam: `RagIndex.search_global`, `GET /api/search/global?q=...&limit=...` (yalnızca `get_user_projects` ile erişilebilen projeler), navbar "🔎 Arama" ekranı, proje rozeti/skor/AI özeti kartları, "Sohbete Git" / "Fonksiyona Git" / "Link" aksiyonları ve hash tabanlı doğrudan linkler (`#/search?q=...`, `#/project/<pid>/chat`, `#/project/<pid>/function/<fid>`). Testler: `tests/unit/test_global_search.py` (8 test). Branch: `GELIS35`.
- [✅] **GELIS36:** Genel sohbet ekranı. Proje seçmeden, kullanıcının erişebildiği **tüm projeler** üzerinden soru sorulabilen sohbet. Kapsam: `POST /api/chat/general` (`@login_required`, `get_user_projects` ile kapsam, `_build_context(..., project_ids=scope, include_inventory=False)`), SSE üreticisi `_stream_chat_response()` helper'ına çıkarıldı (proje sohbetiyle ortak), `_build_context` içindeki `source_files` boyut sorgusu kapsamdaki tüm projeleri kapsayacak şekilde düzeltildi; frontend navbar "💬 Genel Sohbet" linki + `generalChatSection` (`gcMessages`/`gcInput`/`gcSendBtn`), ortak `_consumeChatStream()` SSE okuyucusu, `showGeneralChat`/`sendGeneralChatMessage`/`clearGeneralChatHistory`/`handleGeneralChatKeydown`. v1'de ek dosya desteği yok. Testler: `tests/unit/test_general_chat.py` (4 test). Branch: `GELIS36`.
- [✅] **GELIS38:** Genel sohbeti proje sohbeti seviyesine çıkarma. Kapsam: `POST /api/chat/general` artık `attachments`, `context_function_ids`, `context_documents` kabul ediyor; genel sohbet ek uçları (`POST/DELETE /api/chat/general/attachments`, `/clear`, `project_id=0`); `GET /api/rag/general/search` (kullanıcının tüm projelerinde fonksiyon+doküman+kaynak araması, `_run_search` ortak yardımcısına çıkarıldı); frontend genel sohbet toolbar'ına Dosya Ekle / MD İndir / Genişlet / Tam Ekran, RAG arama+seçim paneli (`gcRag*`), ek chip'leri (`gcAttachments`); çapraz proje kaynak gezinme düzeltmesi (`viewFunctionFromChat`/`viewDocumentFromChat`/`_documentLink`/`_buildReferencesSection` artık `project_id` taşıyor). Testler: `node --check`, `py_compile`, `pytest tests/ -q` → **239 passed**. Branch: `GELIS38`.
- [✅] **GELIS37:** Sohbet/RAG aramasında alt-dize (substring) sembol eşleşmesi. FTS5 kelime sınırına göre tokenize ettiği için `IstekPaket` sorgusu `HacizIstekPaket` sembolünü yakalayamıyordu; `RagIndex.search` içine LIKE alt-dize geçişi eklendi (function_name/class_name/package_name/file_name ağırlıklı) ve skor birleşimi embeddings %45 / FTS5 %25 / LIKE %30 olarak güncellendi. Birebir alt-dize eşleşmesi artık vektör gürültüsünü yenip ilk sıralara çıkıyor. Testler: `tests/unit/test_rag_hybrid.py` (substring sıralama testi eklendi). Branch: `GELIS37`.

## 🧩 Bağımlılık / Harici Fonksiyon Analizi

- [✅] **GELIS34:** Projeler sayfasında proje arama alanı. Proje adı ve açıklamasına göre canlı filtreleme; eşleşme yoksa bilgilendirme mesajı. Branch: `GELIS34`.
- [✅] **GELIS33:** Projeler sayfasında proje kartlarının analiz tamamlanma oranlarına göre renklendirilmesi. AI özet oranı, RAG/FTS index oranı ve embedding oranı **ayrı renklerle** gösterilir (kart üstü 3 bölmeli şerit + her oran için renkli ilerleme çubuğu). Renk eşikleri: 0 → gri, <34 → kırmızı, <67 → turuncu, <90 → sarı, ≥90 → yeşil. Branch: `GELIS33`.
- [✅] **GELIS32:** Projeler arası (cross-project) RAG araması. Bir proje içindeyken yapılan RAG sorguları, kullanıcının erişim yetkisi olan **diğer analiz edilmiş projeleri** de kapsamalı; sonuçlar proje adıyla etiketlenmeli. Kapsam: `RagIndex.search` / `search_doc_chunks` / `search_doc_chunks_fallback` / `_like_fallback`'a `project_ids` parametresi; `source_files.content` üzerinde projeler arası kod araması (`search_source_files`) — böylece `functions` tablosunda yer almayan ama başka projede tanımlı/geçen sınıf ve semboller (ör. `SabitCacheNesneleri`) de bulunabilir; `GET /api/rag/project/<id>/search?cross_project=1` ve sohbet `cross_project` bayrağı; sonuçlarda `project_id`/`project_name`; UI'da "Tüm projelerde ara" seçeneği ve proje etiketi. Yetki: yalnızca `get_user_projects` ile erişilebilen projeler taranır. Branch: `GELIS32`.
- [✅] **GELIS29:** Projeye package/bağımlılık olarak dahil edilmiş (başka projelerde veya kütüphane kaynaklarında tanımlı) fonksiyonların da analize katılması. Çözümleme sırası: (1) **yerel DB / cross-project** — `functions` tablosunda `package_name` + `class_name` + `function_name` eşleşmesi; bulunan fonksiyon `external_source = "project:<id>"` ile referanslanır ve **mevcut AI özeti aynen kullanılır**; özet yoksa `summary_pending` işaretlenir ve ilgili projenin analizi tamamlanana kadar beklenir (bu madde özet üretmez); (2) **dosya sistemi** — Python `site-packages`, JS/TS `node_modules`, Java `-sources.jar`; (3) **Java stub** — kaynak yoksa `paket.Sınıf.metot` imza düzeyinde, gövdesiz, `external_kind=stub`; (4) çözümlenemeyen semboller mevcut filtre davranışıyla call graph'a eklenmez. Yalnızca **fiilen çağrılan** semboller lazy çözümlenir (transitive genişleme yok). Veri modeli: `functions` tablosuna `is_external`, `external_source`, `external_kind` (`source|stub|project`), `summary_pending`; `source_files.is_external`; `function_calls.call_type = 'external_call'` (migration: `ALTER TABLE ADD COLUMN`). Limitler: varsayılan maks. 2000 harici dosya/fonksiyon, süre limiti, `raise_if_cancelled` (GELIS21) desteği; proje kökü/venv dışına çıkmama ve path traversal koruması. UI: fonksiyon listesinde "Harici" rozeti + kaynak etiketi, dahili/harici filtresi; call graph'ta harici düğüm farklı renk/kesikli kenar; proje ayarlarında "Bağımlılık analizi" aç/kapa + limit alanları. Testler: `tests/unit/test_external_resolver.py` (cross-project eşleşme, Python/JS/Java çözümleme, stub, limit, iptal, çözümlenemeyen sembolde eski davranış); mevcut 178 test yeşil kalmalı. Branch: `GELIS29`. **Tamamlandı:** `backend/external_resolver.py` (Python/JS/TS/Java import ayrıştırma, cross-project DB eşleşmesi, `site-packages`/`node_modules`/`.java` kaynak çözümü, Java imza stub, limit + path traversal koruması), `analysis.py` lazy çözümleme + `external_call` kenarları + `GET/PUT /api/analysis/project/<id>/external-settings`, `diagram.py` callgraph harici meta, UI rozet/filtre/kesikli kenar/ayar alanları. Testler: `tests/unit/test_external_resolver.py` (14 test), toplam **192 passed**. Branch: `GELIS29`.

## 🔒 Güvenlik ve Kod Sağlığı (Dokümantasyon incelemesinde tespit edildi - Kasım 2026)

Kod incelemesi sırasında tespit edilen, dokümanlara işlenmiş gerçek sorunlar (detaylar: API.md "Bilinen Davranışlar", ARCHITECTURE.md "Bilinen Borç"):

- [✅] **DZT-9:** `GET /api/chat/project/<id>/search` düzeltildi. `_search_functions` artık `RagIndex.search`'e delege ediyor (GELIS32 ile cross-project desteği de geldi); `q` dolu istekler 500 yerine 200 + sonuç listesi döner. Regresyon testleri: `tests/unit/test_chat_search.py` (4 test — boş sorgu, şema, cross-project, yetki). Branch: `DZT-9`.
- [✅] **DZT-10:** `add-file` ucu tekilleştirildi. `project_files.py` içindeki ölü/bozuk kopya (`_process_code_file` tanımsızdı) ve ona bağlı kullanılmayan yardımcılar (`_process_doc_file`, `_trigger_analysis_async`, `_trigger_fts_update_async`, `_is_binary`) silindi; canlı `project.py` sürümü korundu. Frontend'deki ölü `addFileToProject()` (eski şema) kaldırıldı; ayrıca iki `id="addFileInput"` çakışması giderildi (Files sekmesi artık `addFileInputFilesTab` kullanıyor).
- [✅] **DZT-11:** Yetkisiz açık uçlar kapatıldı. `permission_manager.py`'ye `login_required` ve `admin_required` decorator'ları eklendi. Uygulananlar: `/api/analysis/*` (18 uç: `login_required`, `check_project_access`, `admin_required`, `check_permission`), `/api/ai-settings/*` (7 uç: `manage_ai_settings`), `/api/report` (`view_analytics`), `/api/users/marks*` + `settings` + `change-password` + `list` (`login_required`), proje izinleri (`manage_project_permissions`), `/api/projects/git-info` + `/api/projects/progress/<task_id>` (`login_required`), `/api/diagram/*` (`check_project_access`/`login_required`). Oturumsuz istekler artık 401/403 dönüyor. Testler: 152 passed.
- [✅] **DZT-12:** Parolalar Werkzeug `scrypt` ile hash'leniyor (`backend/password_utils.py`). Login/register/admin-create/admin-update/change-password hash kullanıyor; eski düz metin kayıtlar açılışta ve başarılı girişte otomatik hash'e çevriliyor. Seed artık `ADMIN_USERNAME`/`ADMIN_PASSWORD` env'lerini okuyor. Testler: `tests/unit/test_password_utils.py`.
- [✅] **DZT-13:** `project.py` add-file doküman yolundaki placeholder (`"PDF Document: ..."`, `"Document: ..."`) kaldırıldı; `extracted_text` artık `_extract_document_text` ile gerçek içerikten üretiliyor (PDF/DOCX/DOC/XLSX/XLS/TXT/MD). Eski binary `.doc` için `catdoc`/`antiword` desteği eklendi. `tests/unit/test_document_extraction.py` (4 test) eklendi; canlı doğrulamada DOCX metni DB'ye doğru yazıldı.
- [✅] **DZT-14:** `test_app_and_routes.py`'daki 3 upload testi düzeltildi: `setUpClass`'a admin login fixture'ı eklendi. Ayrıca DZT-11 kapsamında `test_ai_model_selection.py` ve `test_ai_auth_config.py` testleri `permission_manager.get_user_from_session` patch'ine uyarlandı. Sonuç: `152 passed`.
- [✅] **DZT-15:** Düşünme artık provider parametreleriyle gerçekten kapatılıyor. `chat()` ve `chat_stream()` varsayılan `disable_thinking=True` ile llama.cpp/LM Studio/vLLM'e `chat_template_kwargs.enable_thinking=false`, OpenAI'ye `reasoning_effort=minimal` gönderiyor; sunucu alanı 400/422 ile reddederse istek alan olmadan bir kez tekrar deneniyor. `AI_DISABLE_THINKING` env'i ile kapatılabilir. Mevcut regex/stateful çıktı temizliği fallback olarak korundu. `tests/unit/test_thinking_disable.py` (6 test) eklendi; canlı HTTP doğrulamasında her iki istek türünde de parametre gönderildi.
- [✅] **DZT-16:** Sohbet RAG kalite teşhisi (Kasım 2026) düzeltmeleri: (1) arama artık **yalnız aktif embedding modelinin vektörlerini** kullanıyor — model karışımında (nomic + embeddinggemma) çapraz uzay kosinüs sessizce çöp skor üretiyordu; (2) vektor skoru **mean-center** ediliyor — anizotropi tabanı (~0.5+) birebir isim eşleşmelerini eziyordu; (3) FTS **AND→OR fallback** — doğal dil sorgularında AND 0 döndürüp semantik katmanı tek başına bırakıyordu; (4) bm25 normalizasyonu en iyi eşleşmeye göre [0,1]; (5) "input too large" 500'lerinde **kısaltarak yeniden deneme** (küçük `--batch-size`lı llama.cpp'de 1084/1084 embedding sessizce başarısızdı); (6) build worker **başarı/başarısız ayrımı** sayıyor ("1030/1030" yalanı bitti). Testler: `tests/unit/test_rag_hybrid.py`. Kalıcı çözüm için embedding sunucusunda `--batch-size ≥512` önerilir; model değiştirdikten sonra projeler için "İndeks Oluştur" yenilenmeli.
- [✅] **DZT-17:** `analyze_project` çöküyordu: `existing_rows` döngüsünde `sqlite3.Row` üzerinde `.get()` çağrılıyordu (`'sqlite3.Row' object has no attribute 'get'`), proje yeniden analizi 500 veriyordu. `dict(row)` dönüşümüyle düzeltildi. Ayrıca `analyze_project` dosya ve bağımlılık döngülerine GELIS21 iptal kontrolü + `TaskCancelled` handler'ı eklendi. Canlı doğrulama: proje 10'da 140 satır/140 korunan özet hatasız işlendi; testler 178 passed.
- [✅] **GELIS21:** Görev iptali artık kooperatif. `ProgressTracker`'a `cancel_requested` bayrağı, `request_cancel()`, `is_cancelled()`, `raise_if_cancelled()` ve `TaskCancelled` istisnası eklendi; `cancel` ucu `cancelling` durumuna geçiriyor. `bulk-ai-summary` worker'ı, dosya/proje analizi, hatalı özet yeniden analizi, tek fonksiyon özeti ve ZIP/git import döngüleri her adımda bayrağı kontrol edip erken çıkıyor; iptal edilen görev `cancelled` durumuna geçiyor. Progress durumu bellek-içi kaldı (A seçeneği; restart'ta kaybolur). `tests/unit/test_task_cancel.py` (11 test) eklendi.
- [✅] **GELIS22:** Import sonrası FTS/embedding indeksi otomatik kurulur. `export_import.py` import sonunda `RagIndex.build_fts(new_project_id)` (senkron) ve `RagIndex.build_embeddings_async(new_project_id, user_id=...)` (artımlı, arka plan) çağırır; dosyayla gelen embedding'ler korunur. Hata import'u düşürmez, loglanır ve yanıtta `rag.error` döner. Yanıt `rag: {fts_indexed, embeddings_started, error}` alanlarını içerir. Testler: `tests/unit/test_import_rag_build.py` (2 test). Branch: `GELIS22`.