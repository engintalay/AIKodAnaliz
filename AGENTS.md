# AIKodAnaliz — Geliştirme İş Akışı

Bu dosya, projedeki TODO maddelerinin nasıl geliştirileceğini tanımlar.
OpenCode bu kurallara uyar.

## Branch Politikası (TODO bazlı)

1. **Her TODO maddesi kendi branch'inde geliştirilir.**
   - Branch adı, TODO kimliğidir: `GELIS9`, `GELIS10`, `DZT-9`, `DZT-10`, ...
   - Örnek: GELIS9 işine başlarken `git switch GELIS9` (yoksa `git switch -c GELIS9 main`).
2. **Tüm kod yazma / düzeltme işi o branch'te yapılır.** `main` üzerinde doğrudan
   geliştirme yapılmaz.
3. Branch zaten varsa:
   - Önce `git switch <TODO-ID>` yapılır.
   - `main` ile fark varsa `git merge main` (veya rebase) ile güncellenir.
   - Çakışma varsa kullanıcıya bildirilir.
4. İş bitince branch'te commit edilir ve `origin`'e push edilir.

## Test ve Başarı Oranı Takibi

- Her anlamlı değişiklikten sonra ilgili testler çalıştırılır.
- Test sonucu (geçen/toplam, başarı oranı) commit mesajında veya iş özetinde raporlanır.
- Testler kırıksa merge talebi yapılmaz; önce düzeltilir.
- Mevcut test komutları:
  - `./venv/bin/python -m pytest tests/ -q` (veya projedeki test runner)
  - `node --check frontend/js/main.js`
  - `./venv/bin/python -m py_compile <değişen dosyalar>`

## Merge Kuralı

- **Kullanıcı açıkça onay vermeden `main`'e merge YAPILMAZ.**
- Kullanıcı "tamam, yeterince olgunlaştı, merge et" dediğinde:
  1. Branch'in testleri yeşil mi doğrulanır.
  2. `git switch main && git pull`
  3. `git merge <TODO-ID>`
  4. Çakışma/hata yoksa `git push origin main`
  5. Branch **silinmez**. Kullanıcı ayrıca ve açıkça söylemeden yerel veya uzak (`origin`) hiçbir branch silinmez; merge sonrası da branch'ler korunur.
- Onay gelmeden sadece branch üzerinde çalışılır; `main`'e dokunulmaz.

## Commit Kuralları

- Commit mesajı TODO kimliğiyle başlar: `GELIS9: ...`, `DZT-9: ...`.
- Küçük ve anlamlı commit'ler tercih edilir.
- Commit öncesi `git status` kontrol edilir; ilgisiz dosyalar eklenmez.

## İzole Geliştirme Ortamı Kuralı (Büyük Değişiklikler)

Büyük değişiklikler (şema/migration, çoklu kullanıcı, ekip/org, auth,
eşzamanlılık vb.) CANLI kod ve CANLI veritabanı üzerinde geliştirilemez.

1. Her büyük değişiklik için izole ortam hazırlanır:
   - Ayrı git worktree (canlı dizin `main`'de kalır)
   - Ayrı port (canlı 5000; dev 5001, 5002, ...)
   - Ayrı veritabanı kopyası (canlı DB'ye yazılmaz)
   - Ayrı uploads dizini
   - Ayrı venv ve ayrı `.env` (farklı `SECRET_KEY`)
2. Geliştirme ve tüm testler izole ortamda yapılır.
3. İzole ortamda testler tamamlanmadan ana koda migration YAPILMAZ.
4. Ana koda migration (merge + canlı DB migration) için
   KULLANICIDAN AÇIK ONAY alınmadan hiçbir işlem yapılmaz.
5. Onay sonrası sıra: yedek → canlı DB migration (additive) →
   doğrulama → merge → smoke test → gerekirse geri alma.

### İzole Ortam Script'leri

| Script | Görev |
| --- | --- |
| `scripts/dev-env.sh <TODO-ID> <PORT>` | Worktree açar, venv kurar, DB+uploads kopyalar, `.env` yazar |
| `scripts/dev-start.sh <TODO-ID>` | Dev sunucuyu ilgili portta başlatır (canlı 5000'e dokunmaz) |
| `scripts/dev-stop.sh <TODO-ID>` | Sadece dev portunu durdurur |
| `scripts/dev-status.sh` | Canlı + tüm dev ortamlarının port/DB/branch durumu |
| `scripts/promote.sh <TODO-ID>` | **Onay sorar**, yedek alır, canlı DB migration + merge yapar |

<!-- gitnexus:start -->
# GitNexus — Code Intelligence

This project is indexed by GitNexus as **AIKodAnaliz** (2278 symbols, 5637 relationships, 186 execution flows).

> Index stale? Run `node .gitnexus/run.cjs analyze --index-only` from the project root — it auto-selects an available runner. No `.gitnexus/run.cjs` yet? Bootstrap with `npx`, `bunx`, or `pnpm dlx` — e.g. `bunx gitnexus@latest analyze` (npm 11 npx crash; #1939).

## Always Do

- **MUST run impact before editing.** Use `impact({target: "symbolName", direction: "upstream"})` or `node .gitnexus/run.cjs impact "symbolName" --direction upstream --repo .`; report callers, processes, and risk. Never substitute grep for graph analysis.
- **MUST analyze graph changes before committing.** Use `detect_changes({scope: "all"})` (MCP) or `node .gitnexus/run.cjs detect-changes --scope all --repo .` (CLI fallback). `partial: true` or `truncated: true` is not a clean check — a zero means unseen, not unaffected; re-run it. For regression review: `detect_changes({scope: "compare", base_ref: "main"})` or `node .gitnexus/run.cjs detect-changes --scope compare --base-ref "main" --repo .`.
- MUST warn on HIGH/CRITICAL `risk` pre-edit; never use `riskSharedAxes` to waive a HIGH/CRITICAL `risk` warning. Compare File/symbol: MCP File omits axes; Graph-RAG expands File.
- **MUST treat `risk: UNKNOWN` as unresolved, not as low.** An empty caller set is not evidence the symbol is unused — it can also mean the callers are not resolvable by the index (plain-object property access, dynamic dispatch, cross-language calls). `impact` pairs `UNKNOWN` with a `riskNote` saying so. Confirm with a text search before treating the symbol as safe to change or delete; do not proceed on the strength of a zero.
- **MUST use `query({search_query: "concept"})` for concepts/flows, `context({name: "symbolName"})` for a named symbol, or `impact` for blast radius, on read-only callers, dependencies, imports, or execution flow.** Graph first; text search only for empty/`UNKNOWN`/literals.
- For security review, `explain({target: "fileOrSymbol"})` lists taint findings (source→sink flows; needs `analyze --pdg`).

## Never Do

- NEVER edit a function, class, or method before MCP/CLI impact analysis.
- NEVER ignore HIGH or CRITICAL risk warnings from impact analysis, and never read `UNKNOWN` as an all-clear — it means the walk could not answer, which is the one verdict that requires confirming by other means.
- NEVER rename symbols with find-and-replace — use `rename` which understands the call graph.
- NEVER commit before MCP/CLI graph change analysis.

## Resources

| Resource | Use for |
| --- | --- |
| `gitnexus://repo/AIKodAnaliz/context` | Codebase overview, check index freshness |
| `gitnexus://repo/AIKodAnaliz/clusters` | All functional areas |
| `gitnexus://repo/AIKodAnaliz/processes` | All execution flows |
| `gitnexus://repo/AIKodAnaliz/process/{name}` | Step-by-step execution trace |

## CLI

| Task | Read this skill file |
| --- | --- |
| Understand architecture / "How does X work?" | `.claude/skills/gitnexus-exploring/SKILL.md` |
| Blast radius / "What breaks if I change X?" | `.claude/skills/gitnexus-impact-analysis/SKILL.md` |
| Trace bugs / "Why is X failing?" | `.claude/skills/gitnexus-debugging/SKILL.md` |
| Rename / extract / split / refactor | `.claude/skills/gitnexus-refactoring/SKILL.md` |
| Tools, resources, schema reference | `.claude/skills/gitnexus-guide/SKILL.md` |
| Index, status, clean, wiki CLI commands | `.claude/skills/gitnexus-cli/SKILL.md` |

<!-- gitnexus:end -->
