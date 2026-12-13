from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore',
    )

    app_name: str = 'REEFGUARD / COASTWISE Geospatial API'
    app_version: str = '0.1.0'
    api_prefix: str = '/api'
    database_url: str = 'postgresql+psycopg://reefguard:reefguard_dev@localhost:5432/reefguard_db'
    enable_pgvector: bool = False
    db_echo: bool = False
    cors_origins: list[str] = [
        'http://localhost:5173',
        'http://127.0.0.1:5173',
    ]

    # Copernicus Data Space Ecosystem (CDSE) STAC & OData/OIDC Download
    cdse_stac_url: str = 'https://stac.dataspace.copernicus.eu/v1'
    cdse_token_url: str = (
        'https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token'
    )
    cdse_collection_s2_l2a: str = 'sentinel-2-l2a'
    cdse_timeout_seconds: float = 20.0
    cdse_download_connect_timeout_seconds: float = 15.0
    cdse_download_read_timeout_seconds: float = 120.0
    cdse_username: str | None = None
    cdse_password: str | None = None
    satellite_storage_dir: str = 'data/satellite'
    processed_storage_dir: str = 'data/processed'


@lru_cache
def get_settings() -> Settings:
    return Settings()
