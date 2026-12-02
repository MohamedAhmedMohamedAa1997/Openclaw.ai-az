# Skill Gate — قاعدة تثبيت السكيلز

**القاعدة: مفيش سكيل بتتثبت من غير فحص. أي سكيل جديدة — مني، من أي agent، من الهَب — لازم تنزل في `skills-pending/` الأول، وتتفحص، وبعدين بس تتثبت.**

الفكرة من Hermes (بيصنع سكيلز لوحده) بس بأمان: عندنا الفحص إجباري، مش اختياري.

## التدفق

1. **حط السكيل في الانتظار:** انسخ مجلد السكيل كاملًا إلى `skills-pending/<name>/` (لازم يكون فيه `SKILL.md` فيه `name:` و`description:`).
2. **افحص:** `bin/skill_gate.sh vet <name>`
   - بيعمل scan آلي لقايمة الـ red flags بتاعة skill-vetter (تحميل من روابط مجهولة، base64، `eval`/`exec`، قراءة `~/.ssh` أو `~/.aws` أو `.env` أو ملفات الذاكرة، `sudo`، روابط IP، كوكيز/سيشنز).
   - بيكتب تقرير `skills-pending/<name>/.vet-report.txt` فيه الحكم `PASS` أو `FAIL` والملفات اللي اتفحصت.
   - الفحص الآلي ده الجزء الأول بس: الـ agent اللي بيفحص لازم يقرا كل ملفات السكيل بنفسه (Step 2 بتاعة skill-vetter) قبل ما يوافق.
3. **وافق أو ارفض:**
   - `bin/skill_gate.sh approve <name>` — بيرفض لو مفيش تقرير `PASS`، أو لو السكيل اتغيرت بعد الفحص (لازم إعادة فحص). بيثبّت عبر `openclaw.mjs skills install <path>`، ويتأكد إنها ظهرت في `skills list`، وبعدين يمسح نسخة الـ pending.
   - `bin/skill_gate.sh reject <name>` — بيمسح السكيل من الـ pending نهائيًا.
4. **شوف الانتظار:** `bin/skill_gate.sh list` — بيعرض كل سكيل وحالتها (فيها SKILL.md؟ اتفحصت؟ الحكم إيه؟).

## لو skill-vetter نفسه مش متثبت

البوابة بتشتغل بفحص يدوي موثق لحد ما يتثبت: الـ agent يقرا كل ملف ويطبق الـ checklist من `~/.openclaw/skills/skill-vetter/SKILL.md` (أو من ClawHub)، ويسجّل الحكم والسبب في `.vet-report.txt` بنفس الصيغة (`Verdict: PASS/FAIL`) قبل أي `approve`.

## سجل

كل عمليات الفحص والموافقة والرفض بتتسجل في `skills-pending/.gate.log`.

## اختبار البوابة (2026-12-02)

سكيل اختبار تافهة `gate-test` (ملف SKILL.md بس، مفيش كود): pending ← vet (PASS) ← approve (ظهرت في skills list كـ ready) ← اتمسحت تمامًا بعد الاختبار (من الـ installed ومن الـ pending).
