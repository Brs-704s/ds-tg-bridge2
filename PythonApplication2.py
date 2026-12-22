import html
import io
import json
import threading
import time
import requests
import telebot
import websocket

# === ВПИШИТЕ СВОИ ДАННЫЕ ===
TG_TOKEN = "ВСТАВЬТЕ_СЮДА_ВАШ_ТОКЕН_ТЕЛЕГРАМ"
TG_CHAT_ID = ----------  # Вставьте сюда ID вашей группы или канала в ТГ (числом)

DS_TOKEN = "ВСТАВЬТЕ_СЮДА_ВАШ_ТОКЕН_ДИСКОРД"
DS_CHANNEL_ID = "ВСТАВЬТЕ_СЮДА_ID_КАНАЛА_ДС"  # Вставьте сюда ID канала в ДС (обязательно в кавычках!)
# ============================

bot = telebot.TeleBot(TG_TOKEN)
DS_MSG_URL = "/".join(["https:/", "discord.com", "api", "v10", "channels", DS_CHANNEL_ID, "messages"])
DS_GW_URL = "/".join(["wss:/", "gateway.discord.gg", "?v=10&encoding=json"])


# 1. Из Telegram в Discord (текст + фото + файлы)
@bot.message_handler(content_types=['text', 'photo', 'document', 'video', 'voice', 'audio'])
def tg_to_ds(message):
    if message.chat.id != TG_CHAT_ID:
        return

    sender = message.from_user.first_name or "User"
    text = message.text or message.caption or ""
    content = f"**[TG] {sender}:** {text}".strip()
    headers = {"Authorization": f"Bot {DS_TOKEN}"}

    try:
        file_id = None
        filename = "file.bin"

        if message.photo:
            file_id = message.photo[-1].file_id
            filename = "photo.jpg"
        elif message.document:
            file_id = message.document.file_id
            filename = message.document.file_name or "document"
        elif message.video:
            file_id = message.video.file_id
            filename = message.video.file_name or "video.mp4"
        elif message.voice:
            file_id = message.voice.file_id
            filename = "voice.ogg"
        elif message.audio:
            file_id = message.audio.file_id
            filename = message.audio.file_name or "audio.mp3"

        if file_id:
            file_info = bot.get_file(file_id)
            downloaded = bot.download_file(file_info.file_path)
            files = {"files[0]": (filename, downloaded)}
            payload = {"payload_json": json.dumps({"content": content})}
            res = requests.post(DS_MSG_URL, headers=headers, data=payload, files=files, timeout=30)
        else:
            headers["Content-Type"] = "application/json"
            res = requests.post(DS_MSG_URL, headers=headers, json={"content": content}, timeout=10)

        if res.status_code not in (200, 201):
            print(f"[Ошибка ТГ -> ДС] Код {res.status_code}: {res.text}")
        else:
            print(f"[ТГ -> ДС] Переслано от {sender}")
    except Exception as e:
        print("[Ошибка сети ТГ -> ДС]:", e)


# 2. Из Discord в Telegram (текст + картинки + любые файлы)
def ds_to_tg():
    while True:
        try:
            ws = websocket.WebSocket()
            ws.connect(DS_GW_URL)
            event = json.loads(ws.recv())
            heartbeat_interval = event['d']['heartbeat_interval'] / 1000

            ws.send(json.dumps({
                "op": 2,
                "d": {
                    "token": DS_TOKEN,
                    "intents": 33281,
                    "properties": {"os": "windows", "browser": "chrome", "device": "pc"}
                }
            }))

            def heartbeat():
                while True:
                    time.sleep(heartbeat_interval)
                    try:
                        ws.send(json.dumps({"op": 1, "d": None}))
                    except Exception:
                        break

            threading.Thread(target=heartbeat, daemon=True).start()
            print("Подключено к Discord! Жду сообщения и файлы...")

            while True:
                raw_data = ws.recv()
                if not raw_data:
                    continue
                data = json.loads(raw_data)

                if data.get('t') == 'MESSAGE_CREATE':
                    msg = data['d']
                    if msg['author'].get('bot') or msg['channel_id'] != DS_CHANNEL_ID:
                        continue

                    author = html.escape(msg['author'].get('global_name') or msg['author']['username'])
                    text = msg.get('content', '')
                    attachments = msg.get('attachments', [])
                    caption = f"<b>[DS] {author}:</b> {html.escape(text)}" if text else f"<b>[DS] {author}:</b>"

                    # Если прикреплены картинки или файлы
                    if attachments:
                        for i, att in enumerate(attachments):
                            file_url = att['url']
                            fname = att.get('filename', 'file')
                            ctype = att.get('content_type', '')
                            cur_caption = caption if i == 0 else None

                            file_bytes = requests.get(file_url, timeout=30).content
                            bio = io.BytesIO(file_bytes)
                            bio.name = fname

                            if ctype.startswith('image/') and not fname.lower().endswith('.gif'):
                                bot.send_photo(TG_CHAT_ID, bio, caption=cur_caption, parse_mode="HTML")
                            else:
                                bot.send_document(TG_CHAT_ID, bio, caption=cur_caption, parse_mode="HTML")
                        print(f"[ДС -> ТГ] Переслано вложений: {len(attachments)} от {author}")
                    elif text:
                        bot.send_message(TG_CHAT_ID, caption, parse_mode="HTML")
                        print(f"[ДС -> ТГ] Текст от {author}: {text}")

        except Exception as e:
            print("Переподключение к ДС через 5 сек. Ошибка:", e)
            time.sleep(5)


threading.Thread(target=ds_to_tg, daemon=True).start()
print("Бот запущен в обе стороны!")
bot.infinity_polling(skip_pending=True)
