from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config=SettingsConfigDict(env_file=".env",extra="ignore")
    app_env:str="development"
    database_path:str="data/rnasaks.db"
    webhook_secret:str=""
    telegram_bot_token:str=""
    telegram_chat_id:str=""
    telegram_webhook_secret:str=""
    cron_secret:str=""
    scan_top_n:int=50
    scan_timeframes:str="1d,4h,1h,15m"
    min_confluence_score:int=78
    max_webhook_age_seconds:int=180
    paper_equity_usdt:float=10000
    risk_fraction:float=.005
    max_risk_fraction:float=.01
    max_open_paper_positions:int=5
    cash_buffer_fraction:float=.30
    taker_fee_bps:float=10
    slippage_bps:float=8
    spread_bps:float=5
    alerts_enabled:bool=False

settings=Settings()
