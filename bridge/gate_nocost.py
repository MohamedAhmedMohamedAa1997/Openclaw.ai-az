#!/usr/bin/env python3
"""Zero-model-cost gate checks (direct tool-function tests, no OpenRouter calls):
G10 delegate budget guard, G13 prompt edit x2/deliver/revert + dostour sync,
G14 text/code/narration boxes byte-identical, G5 video-build preparation.
Prints PASS/FAIL per check. Run: python3 gate_nocost.py
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/hatch/workspace/android-app/bridge")
import bridge as B  # noqa: E402

HOME = Path("/home/hatch")
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not ok:
        fails.append(name)


# ---------- G10: delegate budget guard (live quota ~1) ----------
job = {"id": "test-g10", "steps": [], "requests_used": 0, "quota_remaining": None,
       "warnings": [], "delegate_summary": None}
res = B._delegate_tasks(job, [
    {"role": "script_writer", "task": "اكتب سكربت عن الصبر"},
    {"role": "script_writer", "task": "اكتب سكربت عن بر الوالدين"},
    {"role": "script_writer", "task": "اكتب سكربت عن الصدق"},
])
check("G10 delegate refuses 3-way fan-out on quota=1",
      "رفضت توزيع المهام" in res, res[:120])
check("G10 refusal step recorded",
      any(s.get("label") == "توزيع المهام" and s.get("status") == "refused"
          for s in job["steps"]))

# ---------- G13: prompt library ----------
TEST = "اختبار_البوابة"
v1 = "سطر أول: الفكرة عن الصبر.\nسطر ثاني: النهاية دعاء."
v1r = B._tool_save_prompt({"name": TEST, "text": v1, "note": "نسخة أولى"})
check("G13 save v1", "v1" in v1r, v1r)
e1 = B._tool_edit_prompt({"name": TEST, "old_text": "الفكرة عن الصبر",
                          "new_text": "الفكرة عن الصبر على البلاء", "note": "تعديل 1"})
check("G13 edit 1 -> v2", "v2" in e1, e1)
e2 = B._tool_edit_prompt({"name": TEST, "old_text": "النهاية دعاء",
                          "new_text": "النهاية دعاء بالفرج", "note": "تعديل 2"})
check("G13 edit 2 -> v3", "v3" in e2, e2)
prompts = B._load_prompts()
cur = B._prompt_current(prompts[TEST])
exp_v3 = "سطر أول: الفكرة عن الصبر على البلاء.\nسطر ثاني: النهاية دعاء بالفرج."
check("G13 current text == v3", cur == exp_v3, repr(cur[:60]))
d = B._tool_deliver_prompt({"name": TEST})
check("G13 deliver ok", "جاهز للتحميل" in d, d)
msgs = B.load_messages()
fmsg = [m for m in msgs if m.get("kind") == "file" and TEST in (m.get("file") or {}).get("name", "")]
delivered = None
if fmsg:
    fid = fmsg[-1]["file"]["id"]
    p = list((B.UPLOADS).glob(fid + "_*"))
    delivered = p[0].read_bytes().decode("utf-8") if p else None
check("G13 delivered file byte-identical to v3", delivered == exp_v3,
      f"delivered={None if delivered is None else len(delivered)} chars")
r1 = B._tool_revert_prompt({"name": TEST})
check("G13 revert ok", "تم الرجوع" in r1, r1)
prompts = B._load_prompts()
check("G13 after revert current == v1",
      B._prompt_current(prompts[TEST]) == v1)

# dostour sync: edit -> file changes -> revert -> file byte-identical
dostour = HOME / "workspace/dostour_alqanah.txt"
orig_sha = hashlib.sha256(dostour.read_bytes()).hexdigest()
marker_old = "فيديوهات 1–65 ALL DELIVERED"
# find a unique anchor line in the dostour for the marker edit
text = dostour.read_text(encoding="utf-8")
anchor = "Videos 1–65 ALL DELIVERED" if "Videos 1–65 ALL DELIVERED" in text else None
if anchor is None:
    # fall back: first line containing '65' + 'DELIVERED'
    for line in text.splitlines():
        if "65" in line and "DELIVERED" in line:
            anchor = line.strip()
            break
if anchor:
    ed = B._tool_edit_prompt({"name": "dostour", "old_text": anchor,
                              "new_text": anchor + "\n[اختبار وكيل 2026-12-01: سطر تجريبي — يُحذف بالرجوع]",
                              "note": "اختبار مزامنة"})
    new_text = dostour.read_text(encoding="utf-8")
    check("G13 dostour edit lands in file", "[اختبار وكيل 2026-12-01" in new_text, ed)
    rv = B._tool_revert_prompt({"name": "dostour"})
    after_sha = hashlib.sha256(dostour.read_bytes()).hexdigest()
    check("G13 dostour revert restores file byte-identical", after_sha == orig_sha,
          f"revert={rv}")
else:
    check("G13 dostour anchor found", False, "no anchor line")
# cleanup test prompt
prompts = B._load_prompts()
prompts.pop(TEST, None)
B._save_prompts(prompts)
check("G13 test prompt cleaned up", TEST not in B._load_prompts())

# ---------- G14: boxes ----------
script66 = (HOME / "workspace/tasak_videos/video66_script.txt").read_text(encoding="utf-8")
n_before = len(B.load_messages())
r = B._tool_send_box({"box_type": "text", "title": "سكربت فيديو 66", "content": script66})
check("G14 text box sent", "تم إرسال الصندوق" in r, r)
r = B._tool_send_box({"box_type": "code", "title": "أمر تيرمينال",
                      "content": "curl -s http://127.0.0.1:18791/healthz",
                      "language": "bash"})
check("G14 code box sent", "تم إرسال الصندوق" in r, r)
voice_prompt = ""
style = B.VOICE_STYLE_DIR / "achird_style.txt" if B.VOICE_STYLE_DIR else None
if style and style.exists():
    voice_prompt = style.read_text(encoding="utf-8").strip()
r = B._tool_send_narration_box({"voice": "achird", "script_text": script66})
check("G14 narration box sent", "تم إرسال صندوق السرد" in r, r)
msgs = B.load_messages()
boxes = [m for m in msgs[n_before:] if m.get("kind") == "box"]
check("G14 three box messages stored", len(boxes) == 3, f"got {len(boxes)}")
if len(boxes) == 3:
    check("G14 text box content byte-identical to script66",
          boxes[0]["box"]["content"] == script66)
    check("G14 code box content exact",
          boxes[1]["box"]["content"] == "curl -s http://127.0.0.1:18791/healthz"
          and boxes[1]["box"].get("type") == "code")
    nb = boxes[2]["box"]["content"]
    check("G14 narration box has instruction + النص: + verbatim script",
          voice_prompt in nb and "\nالنص:\n" in nb and nb.endswith(script66),
          f"len={len(nb)}")
# UI wiring present
ui = (HOME / "workspace/android-app/bridge/ui.html").read_text(encoding="utf-8")
for needle in ["function boxHtml", "function copyBox", "MuseClawClipboard",
               "window.MuseClawClipboard.copy", "copy-btn", "box-body code"]:
    check(f"G14 UI wiring: {needle}", needle in ui)

# ---------- G5: video prep ----------
p66 = B._tool_prepare_video_build({"video_number": 66})
check("G5 video 66 honest prep report (no template)",
      "لا يوجد قالب" in p66, p66.splitlines()[0] if p66 else "")
p65 = B._tool_prepare_video_build({"video_number": 65})
check("G5 video 65 status lists files", "script" in p65 and "template" in p65)

print()
print("FAILURES:", fails if fails else "none")
raise SystemExit(1 if fails else 0)
