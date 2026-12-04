import json, urllib.request
tok = open('/home/hatch/.openclaw/.gateway-token').read().strip()
body = json.dumps({"model": "openclaw/default",
                   "messages": [{"role": "user", "content": "قول تمام بس"}],
                   "stream": False, "max_tokens": 50}).encode()
req = urllib.request.Request("http://127.0.0.1:18789/v1/chat/completions", data=body,
    headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, method="POST")
with urllib.request.urlopen(req, timeout=300) as r:
    data = json.load(r)
print("response model field:", data.get("model"))
print("reply:", (data["choices"][0]["message"]["content"] or "")[:200])
