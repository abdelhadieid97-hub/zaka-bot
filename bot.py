import os
import re
import io
import json
import zipfile
import tempfile
import subprocess
import traceback
import requests
import asyncio
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
GH_TOKEN = os.environ.get("GH_TOKEN", "")
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-chat")

GH_USER = "abdelhadieid97-hub"
TEMPLATE_REPO = "Raonsonapp/telegram_bot"  # fallback template if needed

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك! ابعتلي وصف التطبيق اللي عايزه بالبلدي وأنا أبني وأبعتلك الـ APK."
    )

async def generate_flutter_code(description: str) -> str:
    prompt = f"""You are an expert Flutter developer. Generate a complete, working single-file Flutter app (lib/main.dart) based on the user's request.

User request:
{description}

Return ONLY the full Dart code for lib/main.dart, no markdown fences, no explanations.
The app must be self-contained, use only standard Flutter material widgets, and compile with Flutter 3.22+.
"""
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": OPENROUTER_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        },
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    code = data["choices"][0]["message"]["content"]
    code = re.sub(r"^```[a-zA-Z]*\n", "", code.strip())
    code = re.sub(r"\n```$", "", code)
    return code

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    description = update.message.text
    await update.message.reply_text("تمام، جاري توليد الكود...")

    try:
        code = await generate_flutter_code(description)
    except Exception as e:
        await update.message.reply_text(f"خطأ في توليد الكود: {e}")
        return

    await update.message.reply_text("الكود جاهز، جاري بناء الـ APK...")

    try:
        apk_path = await build_apk(code)
        with open(apk_path, "rb") as f:
            await update.message.reply_document(document=f, filename="app-release.apk", caption="التطبيق جاهز!")
    except Exception as e:
        await update.message.reply_text(f"خطأ في البناء: {e}\n{traceback.format_exc()[:500]}")
    finally:
        pass

async def build_apk(dart_code: str) -> str:
    # Build via GitHub Actions dispatch on template repo
    headers = {
        "Authorization": f"Bearer {GH_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
    # Trigger workflow
    url = f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/workflows/build_apk.yml/dispatches"
    payload = {
        "ref": "main",
        "inputs": {"dart_code": dart_code}
    }
    r = requests.post(url, headers=headers, json=payload, timeout=60)
    r.raise_for_status()
    # Poll for run
    for _ in range(60):
        await asyncio.sleep(10)
        runs = requests.get(
            f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/runs",
            headers=headers, timeout=60
        ).json()
        for run in runs.get("workflow_runs", [])[:5]:
            if run["status"] == "completed" and run["conclusion"] == "success":
                artifacts = requests.get(
                    f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/runs/{run['id']}/artifacts",
                    headers=headers, timeout=60
                ).json()
                for art in artifacts.get("artifacts", []):
                    if "apk" in art["name"].lower():
                        dl = requests.get(
                            f"https://api.github.com/repos/{GH_USER}/{TEMPLATE_REPO}/actions/artifacts/{art['id']}/zip",
                            headers=headers, timeout=120
                        )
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
    raise RuntimeError("لم يتم العثور على APK في مخرجات البناء")

def main():
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()

if __name__ == "__main__":
    main()
