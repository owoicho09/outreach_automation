#!/usr/bin/env python3
"""
Cold Outreach Email Generator (GPT-powered, standalone)
=======================================================
Generates and sends personalized cold emails for leads using GPT.
"""

import os, re, time, random, logging, csv
from datetime import datetime
from typing import Optional, Tuple, List, Dict, Any
from dataclasses import dataclass
from dotenv import load_dotenv
from openai import OpenAI
import smtplib
from email.mime.text import MIMEText


# =======================
# CONFIG & MODELS
# =======================

@dataclass
class SMTPConfig:
    provider: str
    host: str
    port: int
    use_tls: bool
    username: str
    password: str

@dataclass
class Lead:
    email: str
    name: str
    niche: str
    location: str = ""
    email_sent: bool = False
    email_provider_used: str = ""


# =======================
# MANAGER
# =======================

class EmailOutreachManager:
    def __init__(self, openai_api_key: str, smtp_configs: List[SMTPConfig]):
        self.client = OpenAI(api_key=openai_api_key)
        self.smtp_configs = smtp_configs
        self.logger = self._setup_logging()
        self.smtp_index = 0  # round-robin

    def _setup_logging(self) -> logging.Logger:
        logger = logging.getLogger(__name__)
        logger.setLevel(logging.INFO)
        if logger.handlers:  # prevent duplicate
            return logger
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        fh = logging.FileHandler('outreach.log')
        fh.setFormatter(formatter)
        logger.addHandler(fh)
        ch = logging.StreamHandler()
        ch.setFormatter(formatter)
        logger.addHandler(ch)
        return logger

    def build_email_prompt(self, lead: Lead) -> str:
        return f"""
        You’re writing short, friendly cold emails that feel like one person reaching out to another.

        Lead:
        - Name: {lead.name}
        - Niche: {lead.niche}
        - Location: {lead.location}

        Rules:
        - Keep it casual, human, and under 70 words.
        - Subject: lowercase, curiosity-driven (≤30 words).
        - Body: 3 sentences max (compliment → problem → hint solution).
        - End with a soft CTA (“want a quick peek?”).

        Format:
        subject line

        Body here
        """

    def generate_personalized_email(self, lead: Lead, retries: int = 3) -> Tuple[Optional[str], Optional[str]]:
        prompt = self.build_email_prompt(lead)
        for attempt in range(retries):
            try:
                response = self.client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.9,
                    max_tokens=300
                )
                raw = response.choices[0].message.content
                subject, body = self._parse_email_response(raw)
                if subject and body:
                    return subject, body
            except Exception as e:
                self.logger.error(f"OpenAI API error ({lead.email}): {e}")
                time.sleep(2 ** attempt)
        return None, None

    def _parse_email_response(self, raw: str) -> Tuple[Optional[str], Optional[str]]:
        lines = [l.strip() for l in raw.strip().splitlines() if l.strip()]
        if not lines: return None, None
        subject = lines[0]
        body = "\n".join(lines[1:]) if len(lines) > 1 else ""
        return subject, body

    def send_email(self, subject: str, body: str, to_email: str, smtp_config: SMTPConfig) -> bool:
        try:
            msg = MIMEText(body, "plain")
            msg["Subject"] = subject
            msg["From"] = smtp_config.username
            msg["To"] = to_email

            with smtplib.SMTP(smtp_config.host, smtp_config.port) as server:
                if smtp_config.use_tls:
                    server.starttls()
                server.login(smtp_config.username, smtp_config.password)
                server.sendmail(smtp_config.username, [to_email], msg.as_string())

            self.logger.info(f"Sent to {to_email} via {smtp_config.provider}")
            return True
        except Exception as e:
            self.logger.error(f" Failed to send to {to_email}: {e}")
            return False

    def process_leads(self, leads: List[Lead], delay_minutes: int = 5):
        for i, lead in enumerate(leads):
            smtp = self.smtp_configs[self.smtp_index % len(self.smtp_configs)]
            self.smtp_index += 1

            subject, body = self.generate_personalized_email(lead)
            if not subject or not body:
                self.logger.warning(f"Skipped {lead.email} — GPT failed.")
                continue

            if self.send_email(subject, body, lead.email, smtp):
                lead.email_sent = True
                lead.email_provider_used = smtp.username

            if i < len(leads) - 1:
                self.logger.info(f" Waiting {delay_minutes} minutes before next send...")
                time.sleep(delay_minutes * 60)


# =======================
# HELPERS
# =======================

def load_smtp_configs() -> List[SMTPConfig]:
    load_dotenv()
    configs = []
    if os.getenv("ZOHO_EMAIL") and os.getenv("zoho_app_password"):
        configs.append(SMTPConfig("zoho", "smtp.zoho.com", 587, True,
                                  os.getenv("ZOHO_EMAIL"), os.getenv("zoho_app_password")))
    if os.getenv("zoho_email_1") and os.getenv("zoho_app_password_1"):
        configs.append(SMTPConfig("zoho-1", "smtp.zoho.com", 587, True,
                                  os.getenv("zoho_email_1"), os.getenv("zoho_app_password_1")))
    if os.getenv("EMAIL_HOST_USER") and os.getenv("EMAIL_HOST_PASSWORD"):
        configs.append(SMTPConfig("gmail-2", "smtp.gmail.com", 587, True,
                                  os.getenv("EMAIL_HOST_USER"), os.getenv("EMAIL_HOST_PASSWORD")))
    if not configs:
        raise ValueError(" No SMTP configs found in .env")
    return configs

def load_leads_from_csv(path="leads.csv") -> List[Lead]:
    leads = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            leads.append(Lead(
                name=row["Name"],
                email=row["Email"],
                niche=row["Niche"],
                location=row.get("Location", "")
            ))
    return leads


# =======================
# MAIN
# =======================

def main():
    smtp_configs = load_smtp_configs()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError(" OPENAI_API_KEY missing in .env")

    manager = EmailOutreachManager(api_key, smtp_configs)
    leads = load_leads_from_csv("leads.csv")
    manager.process_leads(leads, delay_minutes=1)  # adjust to 10 for production


if __name__ == "__main__":
    main()
