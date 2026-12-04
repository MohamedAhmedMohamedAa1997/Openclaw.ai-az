#!/usr/bin/env python3
"""Re-check the 4 failed items from gate_nocost.py with corrected expectations:
- revert restores the immediately-previous version (v2), not v1
- delivered file found via the deliver message, not the safe_name filename
- dostour anchor uses a real Arabic phrase
- CSS selector is .box-body.code
"""
import hashlib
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


TEST = "اختبار_البوابة2"
v1 = "سطر أول: الفكرة عن الصبر.\nسطر ثاني: النهاية دعاء."
B._tool_save_prompt({"name": TEST, "text": v1, "note": "نسخة أولى"})
B._tool_edit_prompt({"name": TEST, "old_text": "الفكرة عن الصبر",
                     "new_text": "الفكرة عن الصبر على البلاء", "note": "تعديل 1"})
B._tool_edit_prompt({"name": TEST, "old_text": "النهاية دعاء",
                     "new_text": "النهاية دعاء بالفرج", "note": "تعديل 2"})
exp_v3 = "سطر أول: الفكرة عن الصبر على البلاء.\nسطر ثاني: النهاية دعاء بالفرج."
d = B._tool_deliver_prompt({"name": TEST})
msgs = B.load_messages()
fmsg = [m for m in msgs if m.get("kind") == "file"
        and (m.get("text") or "").startswith(f"البرومبت «{TEST}»")]
delivered = None
if fmsg:
    fid = fmsg[-1]["file"]["id"]
    p = list(B.UPLOADS.glob(fid + "_*"))
    delivered = p[0].read_bytes().decode("utf-8") if p else None
    print("delivered file:", p[0].name if p else None)
check("G13 delivered file byte-identical to v3", delivered == exp_v3,
      f"len={None if delivered is None else len(delivered)}")
r1 = B._tool_revert_prompt({"name": TEST})
prompts = B._load_prompts()
exp_v2 = "سطر أول: الفكرة عن الصبر على البلاء.\nسطر ثاني: النهاية دعاء."
check("G13 revert restores immediately-previous version (v2)",
      B._prompt_current(prompts[TEST]) == exp_v2, r1)
prompts = B._load_prompts()
prompts.pop(TEST, None)
B._save_prompts(prompts)

# dostour sync with a real Arabic anchor
dostour = HOME / "workspace/dostour_alqanah.txt"
orig_sha = hashlib.sha256(dostour.read_bytes()).hexdigest()
text = dostour.read_text(encoding="utf-8")
anchor = "فيديو 65 اتسلّم 11:47"
check("G13 dostour anchor unique", text.count(anchor) == 1, f"count={text.count(anchor)}")
ed = B._tool_edit_prompt({"name": "dostour", "old_text": anchor,
                          "new_text": anchor + "\n[اختبار وكيل 2026-12-01: سطر تجريبي — يُحذف بالرجوع]",
                          "note": "اختبار مزامنة"})
check("G13 dostour edit ok", "تم التعديل" in ed, ed)
check("G13 dostour edit lands in file",
      "[اختبار وكيل 2026-12-01" in dostour.read_text(encoding="utf-8"))
rv = B._tool_revert_prompt({"name": "dostour"})
after_sha = hashlib.sha256(dostour.read_bytes()).hexdigest()
check("G13 dostour revert restores file byte-identical", after_sha == orig_sha, rv)
check("G13 dostour marker gone after revert",
      "[اختبار وكيل 2026-12-01" not in dostour.read_text(encoding="utf-8"))

ui = (HOME / "workspace/android-app/bridge/ui.html").read_text(encoding="utf-8")
check("G14 UI wiring: .box-body.code selector", ".box-body.code" in ui)
check("G14 UI wiring: box-body code branch",
      'box-body ${b.type === "code" ? "code" : ""}' in ui)

print()
print("FAILURES:", fails if fails else "none")
raise SystemExit(1 if fails else 0)
