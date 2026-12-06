"""Email one chart as an attachment, with the SMTP settings in KEYS/email.env.

KEYS/email.env holds KEY=VALUE lines (# starts a comment): SENDER_EMAIL, SENDER_PASSWORD (a
Gmail app password), RECIPIENT_EMAIL, and optionally SMTP_SERVER and SMTP_PORT.

Usage: uv run tools/email_chart.py <png> <subject> [body]
"""

import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent.parent / "KEYS" / "email.env"
DEFAULT_SERVER, DEFAULT_PORT = "smtp.gmail.com", 587
REQUIRED = ("SENDER_EMAIL", "SENDER_PASSWORD", "RECIPIENT_EMAIL")

args = sys.argv[1:]
if len(args) not in {2, 3}:
    sys.exit("Usage: uv run tools/email_chart.py <png> <subject> [body]")
chart, subject, body = Path(args[0]), args[1], "".join(args[2:])
if not chart.is_file():
    sys.exit(f"No chart at {chart}")

settings = {}
for line in SETTINGS.read_text().splitlines():
    text = line.strip()
    if text and not text.startswith("#") and "=" in text:
        key, value = text.split("=", maxsplit=1)
        settings[key.strip()] = value.strip().strip("'\"")
missing = [key for key in REQUIRED if not settings.get(key)]
if missing:
    sys.exit(f"{SETTINGS} lacks {', '.join(missing)}")

message = EmailMessage()
message["From"] = settings["SENDER_EMAIL"]
message["To"] = settings["RECIPIENT_EMAIL"]
message["Subject"] = subject
message.set_content(body)
message.add_attachment(chart.read_bytes(), maintype="image", subtype="png", filename=chart.name)

server_name = settings.get("SMTP_SERVER", DEFAULT_SERVER)
port = int(settings.get("SMTP_PORT", DEFAULT_PORT))
with smtplib.SMTP(server_name, port) as server:
    server.starttls()
    server.login(settings["SENDER_EMAIL"], settings["SENDER_PASSWORD"])
    server.send_message(message)
print(f"Sent {chart.name} to {settings['RECIPIENT_EMAIL']}")
