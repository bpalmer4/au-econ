"""Email one or more charts as attachments, in the order given, with the SMTP settings in KEYS/email.env.

KEYS/email.env holds KEY=VALUE lines (# starts a comment): SENDER_EMAIL, SENDER_PASSWORD (a
Gmail app password), RECIPIENT_EMAIL, and optionally SMTP_SERVER and SMTP_PORT.

Usage: uv run tools/email_chart.py <png> [png ...] <subject> [body]
  Arguments ending .png are the charts; the others are the subject and the body.
"""

import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent.parent / "KEYS" / "email.env"
DEFAULT_SERVER, DEFAULT_PORT = "smtp.gmail.com", 587
REQUIRED = ("SENDER_EMAIL", "SENDER_PASSWORD", "RECIPIENT_EMAIL")

args = sys.argv[1:]
charts = [Path(arg) for arg in args if arg.endswith(".png")]
texts = [arg for arg in args if not arg.endswith(".png")]
if not charts or len(texts) not in {1, 2}:
    sys.exit("Usage: uv run tools/email_chart.py <png> [png ...] <subject> [body]")
subject, body = texts[0], "".join(texts[1:])
absent = [str(chart) for chart in charts if not chart.is_file()]
if absent:
    sys.exit(f"No chart at {', '.join(absent)}")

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
for chart in charts:
    message.add_attachment(chart.read_bytes(), maintype="image", subtype="png", filename=chart.name)

server_name = settings.get("SMTP_SERVER", DEFAULT_SERVER)
port = int(settings.get("SMTP_PORT", DEFAULT_PORT))
with smtplib.SMTP(server_name, port) as server:
    server.starttls()
    server.login(settings["SENDER_EMAIL"], settings["SENDER_PASSWORD"])
    server.send_message(message)
print(f"Sent {', '.join(chart.name for chart in charts)} to {settings['RECIPIENT_EMAIL']}")
