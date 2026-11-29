try:
    from pydantic_settings import BaseSettings
except ImportError:
    from pydantic import BaseSettings

DEFAULT_SECRET_KEY = "pharmforyou-secret-key-change-in-production"
DEFAULT_ENCRYPTION_KEY = "default-encryption-key-32-bytes"


class Settings(BaseSettings):
    PROJECT_NAME: str = "PharmForYou"
    VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"  # development, test, production
    DEMO_MODE: bool = False
    API_V1_STR: str = "/api/v1"
    DATABASE_URL: str = "sqlite:///./pharmforyou.db"
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    ENCRYPTION_KEY: str = DEFAULT_ENCRYPTION_KEY
    UPLOAD_DIR: str = "uploads/prescriptions"
    ALLOWED_EXTENSIONS: str = "pdf,jpg,jpeg,png"
    CORS_ORIGINS: str = "*"
    RATE_LIMIT_PER_MINUTE: int = 60
    TAX_RATE: float = 0.08
    DEFAULT_CURRENCY: str = "KES"

    # M-Pesa Daraja Configuration
    MPESA_CONSUMER_KEY: str = ""
    MPESA_CONSUMER_SECRET: str = ""
    MPESA_PASSKEY: str = ""
    MPESA_SHORTCODE: str = ""
    MPESA_ENVIRONMENT: str = "sandbox"  # sandbox or production
    MPESA_CALLBACK_URL: str = ""
    MPESA_CALLBACK_SECRET: str = ""
    MPESA_STK_PUSH_URL: str = "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest"
    MPESA_AUTH_URL: str = "https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"

    # Payment Gateway Configuration (for cards)
    PAYMENT_GATEWAY_API_KEY: str = ""
    PAYMENT_GATEWAY_SECRET: str = ""
    PAYMENT_GATEWAY_URL: str = ""
    PAYMENT_GATEWAY_ENVIRONMENT: str = "sandbox"

    # Payment Retry Configuration
    PAYMENT_MAX_RETRIES: int = 3
    PAYMENT_RETRY_DELAY_SECONDS: int = 60
    PAYMENT_WEBHOOK_TIMEOUT_SECONDS: int = 30

    # Delivery Receipt Configuration
    DELIVERY_VERIFICATION_CODE_EXPIRY_HOURS: int = 48

    def validate_production_settings(self) -> None:
        """Fail fast if insecure defaults are left enabled in production."""
        if self.ENVIRONMENT.lower() != "production":
            return
        if self.SECRET_KEY == DEFAULT_SECRET_KEY or len(self.SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be set to a strong (>=32 char) secret in production.")
        if self.ENCRYPTION_KEY == DEFAULT_ENCRYPTION_KEY or len(self.ENCRYPTION_KEY) < 32:
            raise RuntimeError("ENCRYPTION_KEY must be set to a strong (>=32 char) key in production.")

    class Config:
        env_file = ".env"


settings = Settings()
settings.validate_production_settings()
