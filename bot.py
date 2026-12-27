import os
import re
import time
import tempfile
import zipfile
import requests

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
GH_TOKEN = os.environ.get("GH_TOKEN", "")
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-chat")

GH_USER = "abdelhadieid97-hub"
TEMPLATE_REPO = "Raonsonapp/telegram_bot"

API = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"

def send_message(chat_id, text):
    requests.post(f"{API}/sendMessage", json={"chat_id": chat_id, "text": text[:4096]}, timeout=30)

def send_document(chat_id, filepath, caption=""):
    with open(filepath, "rb") as f:
        requests.post(f"{API}/sendDocument", data={"chat_id": chat_id, "caption": caption}, files={"document": f}, timeout=120)

def get_updates(offset):
    r = requests.get(f"{API}/getUpdates", params={"offset": offset, "timeout": 0}, timeout=30)
    return r.json().get("result", [])

def generate_flutter_code(description):
    prompt = f"""You are an expert Flutter developer. Generate a complete, working single-file Flutter app (lib/main.dart) based on the user's request.

User request:
{description}

Return ONLY the full Dart code for lib/main.dart, no markdown fences, no explanations.
The app must be self-contained, use only standard Flutter material widgets, and compile with Flutter 3.22+.
"""
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"},
        json={"model": OPENROUTER_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0.3},
        timeout=120,
    )
    resp.raise_for_status()
    code = resp.json()["choices"][0]["message"]["content"]
    code = re.sub(r"^```[a-zA-Z]*\n", "", code.strip())
    code = re.sub(r"\n```$", "", code)
    return code

def build_apk(dart_code):
    headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
    url = f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/workflows/build_apk.yml/dispatches"
    requests.post(url, headers=headers, json={"ref": "main", "inputs": {"dart_code": dart_code}}, timeout=60).raise_for_status()
    for _ in range(30):
        time.sleep(10)
        runs = requests.get(f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/runs", headers=headers, timeout=60).json()
        for run in runs.get("workflow_runs", [])[:5]:
            if run["status"] == "completed" and run["conclusion"] == "success":
                arts = requests.get(f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/runs/{run['id']}/artifacts", headers=headers, timeout=60).json()
                for art in arts.get("artifacts", []):
                    if "apk" in art["name"].lower():
                        dl = requests.get(f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/artifacts/{art['id']}/zip", headers=headers, timeout=120)
                        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
                        tmp.write(dl.content)
                        tmp.close()
                        with zipfile.ZipFile(tmp.name) as z:
                            for name in z.namelist():
                                if name.endswith(".apk"):
                                    out = tempfile.NamedTemporaryFile(delete=False, suffix=".apk")
                                    out.write(z.read(name))
                                    out.close()
                                    return out.name
    raise RuntimeError("APK not found")

def main():
    offset = 0
    if os.path.exists(".offset"):
        try:
            offset = int(open(".offset").read().strip())
        except Exception:
            offset = 0
    updates = get_updates(offset)
    for upd in updates:
        offset = upd["update_id"] + 1
        msg = upd.get("message")
        if not msg or "text" not in msg:
            continue
        chat_id = msg["chat"]["id"]
        text = msg["text"]
        if text.startswith("/start"):
            send_message(chat_id, "أهلاً! ابعتلي وصف التطبيق اللي عايزه.")
            continue
        send_message(chat_id, "تمام، جاري توليد الكود...")
        try:
            code = generate_flutter_code(text)
            send_message(chat_id, "الكود جاهز، جاري بناء الـ APK...")
            apk = build_apk(code)
            send_document(chat_id, apk, "التطبيق جاهز!")
        except Exception as e:
            send_message(chat_id, f"خطأ: {e}")
    with open(".offset", "w") as f:
        f.write(str(offset))

if __name__ == "__main__":
    main()
