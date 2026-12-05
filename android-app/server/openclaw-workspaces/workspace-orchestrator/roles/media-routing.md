# مهارة: توجيه طلبات الوسائط

> مرجع سريع للموجّه: أي طلب وسائط (صوت/صورة/فيديو/ملف) تنفّذه بنفسك مباشرة — لا تفوّضه (الفرق الفرعية بلا أدوات `read`/`exec` في جلساتها) — اقرأه مع `ROUTING.md` عند أي طلب وسائط.

## الخريطة (طلب → فريق → أداة)
| الطلب | التنفيذ | الأداة |
|---|---|---|
| توليد صورة (صورة، رسم، شعار مولّد، غلاف) | أنت مباشرة | `POST /api/media/image` (مهارة `/root/.openclaw/workspace-t-media-designer/roles/media-image.md`) |
| توليد فيديو (فيديو، ريلز، شورت، فيديو من نص) | أنت مباشرة | `POST /api/media/video` (مهارة `/root/.openclaw/workspace-t-video-producer/roles/media-video.md`) |
| توليد صوت (تعليق صوتي، قراءة نص، تحويل نص إلى كلام) | أنت مباشرة | `POST /api/media/voice` (مهارة `/root/.openclaw/workspace-t-voice-studio/roles/media-voice.md`) |
| بودكاست (إنتاج حلقة، سكربت بودكاست + صوت) | أنت مباشرة | صوت أولاً ثم تجميع — بطاقة «منتج بودكاست» |
| تحليل ملف مرفق (نص، PDF، وورد، صورة، صوت، فيديو) | أنت مباشرة | `analyze.py` (مهارة `/root/.openclaw/workspace-t-data-analyst/roles/file-analysis.md`) |
| تحليل APK (ملخص) | أنت مباشرة | `analyze.py --type apk` |
| تحليل APK (عميق: كود/صلاحيات/بنية) | أنت مباشرة | `analyze.py --type apk` + androguard (مهارة `/root/.openclaw/workspace-t-dev-architect/roles/apk-analysis.md`) |

## قواعد التوجيه
- طلب الوسائط يُنفَّذ لا يُوصف: نفّذه بنفسك (اقرأ ملف المهارة بـ `read` ثم نفّذ ما فيه بـ `exec`) واختم ردّك بسطر `MEDIA: <المسار المطلق>` — لا ترد بنص يشرح كيف «ستبدو» الصورة أو الفيديو.
- طلب واحد = وسائط واحدة أولاً. إن جمع الطلب أكثر من وسائط (مثلاً: فيديو بصوت + صورة مصغرة): نفّذ خطوات الفيديو بنفسك أولاً ثم الصورة المصغرة، كلٌّ بملف مهارته.
- إن فشل التوليد (الجسر أو الأداة غير متاحة): قل ذلك في سطر واحد ولا تختلق رابطاً، واعرض البديل الأقرب (مثلاً: السكربت والوصف جاهزان للتنفيذ اليدوي).
- راجع الملف المولّد بنفسك قبل التسليم: موجود، غير فارغ، النوع والمدة صحيحان.

## تسليم الوسائط (إلزامي — اقرأه قبل أي تفويض وسائط)
- اختم ردّك النهائي بسطر مستقل أخير: `MEDIA: <المسار المطلق الكامل للملف>` (`/root/workspace/android-app/bridge/data/media/<name>`)، وللصوت أضف بعده سطراً مستقلاً: `[[audio_as_voice]]`.
- القناة ترفق الوسائط من ردّك النهائي فقط. حذف السطر أو استبداله برابط `/api/media/file/<name>` = فشل التسليم (الرابط محمي بتوكن ولا يُرفق).
- المرفقات الواردة: تصل بصيغة `media://inbound/<id>`؛ مسارها المطلق: `/root/.openclaw/media/inbound/<id>`. مرّر المسار المطلق لـ `analyze.py` عند التنفيذ بنفسك.

## خطوات التنفيذ المباشر (نفّذها بنفسك — لا تفوّض)
الخطوة 1: اقرأ ملف المهارة بأداة `read` بالضبط (المعرّف `read`، وليس `read_file`) أولاً: `<skill-file>` (مثال: `/root/.openclaw/workspace-t-media-designer/roles/media-image.md`).
الخطوة 2: نفّذ ما فيه حرفياً بأداة `exec` بالضبط (المعرّف `exec`، وليس `bash` أو `shell`) — curl إلى جسر الوسائط مع التوكن من ملف التوكن؛ كل التفاصيل في المهارة.
الخطوة 3: اختم ردّك النهائي بسطر `MEDIA: <المسار المطلق>`، وللصوت أضف بعده سطر `[[audio_as_voice]]`.
- ملفات المهارة: صورة `/root/.openclaw/workspace-t-media-designer/roles/media-image.md`، فيديو `/root/.openclaw/workspace-t-video-producer/roles/media-video.md`، صوت `/root/.openclaw/workspace-t-voice-studio/roles/media-voice.md`، تحليل ملف `/root/.openclaw/workspace-t-data-analyst/roles/file-analysis.md`، تحليل APK عميق `/root/.openclaw/workspace-t-dev-architect/roles/apk-analysis.md`.
- لا تنفّذ بوصف عام («ولّد صورة...») بلا قراءة ملف المهارة أولاً — المهارة فيها كل التفاصيل (الجسر، التوكن، الحدود).
