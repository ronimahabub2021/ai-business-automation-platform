import os


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./automation.db")
    # Development default only. Set a long random ADMIN_API_KEY in production.
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "change-me-dev-key")
    cors_origins: list[str] = [
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:8000").split(",") if o.strip()
    ]
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_from: str = os.getenv("SMTP_FROM", "")
    notify_email_to: str = os.getenv("NOTIFY_EMAIL_TO", "")


settings = Settings()
