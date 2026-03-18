from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_TITLE: str = "Bybit Auto Trader Pro"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    SECRET_KEY: str = "change_me"

    BYBIT_API_KEY: str = ""
    BYBIT_API_SECRET: str = ""
    USE_TESTNET: bool = True
    BYBIT_CATEGORY: str = "linear"
    BYBIT_SYMBOL: str = "BTCUSDT"

    MODE: str = "aggressive"
    TIMEFRAME: int = 5
    HTF_TIMEFRAME: int = 15
    FAST_EMA: int = 9
    SLOW_EMA: int = 21
    RSI_PERIOD: int = 14
    BREAKOUT_LOOKBACK: int = 20
    RISK_PERCENT: float = 1.0
    STOP_ATR_MULT: float = 1.4
    TAKE_PROFIT_RR: float = 1.8
    MAX_LEVERAGE: int = 3
    ALLOW_LONG: bool = True
    ALLOW_SHORT: bool = True
    MAX_DAILY_LOSS_PERCENT: float = 5.0
    MAX_TRADES_PER_DAY: int = 8
    COOLDOWN_MINUTES: int = 20
    POLL_SECONDS: int = 15

    TELEGRAM_ENABLED: bool = False
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    TELEGRAM_ALLOW_COMMANDS: bool = True


settings = Settings()
