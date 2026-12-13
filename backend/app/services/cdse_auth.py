"""Copernicus Data Space Ecosystem (CDSE) OData OIDC password-grant authentication service."""

import threading
import time
from dataclasses import dataclass

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings

CDSE_PUBLIC_CLIENT_ID = 'cdse-public'


@dataclass
class _CachedToken:
    access_token: str
    expires_at_monotonic: float
    refresh_token: str | None = None
    refresh_expires_at_monotonic: float = 0.0


class CdseAuthService:
    """Manages OIDC tokens for CDSE OData downloads using the cdse-public password grant."""

    _EXPIRY_SAFETY_MARGIN_SECONDS = 60.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached: _CachedToken | None = None

    def clear_cache(self) -> None:
        with self._lock:
            self._cached = None

    def get_access_token(self, *, force_refresh: bool = False) -> str:
        settings = get_settings()
        username = (settings.cdse_username or '').strip()
        password = (settings.cdse_password or '').strip()

        if not username or not password:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    'CDSE credentials are not configured. Set CDSE_USERNAME and '
                    'CDSE_PASSWORD in backend/.env to enable raster downloads.'
                ),
            )

        now = time.monotonic()
        refresh_token: str | None = None

        with self._lock:
            if force_refresh:
                self._cached = None
            elif self._cached is not None:
                if now < self._cached.expires_at_monotonic - self._EXPIRY_SAFETY_MARGIN_SECONDS:
                    return self._cached.access_token
                if (
                    self._cached.refresh_token
                    and now < self._cached.refresh_expires_at_monotonic - self._EXPIRY_SAFETY_MARGIN_SECONDS
                ):
                    refresh_token = self._cached.refresh_token

        token_data: tuple[str, int, str | None, int] | None = None

        if refresh_token is not None:
            try:
                token_data = self._post_token_request(
                    token_url=settings.cdse_token_url,
                    form_data={
                        'grant_type': 'refresh_token',
                        'client_id': CDSE_PUBLIC_CLIENT_ID,
                        'refresh_token': refresh_token,
                    },
                    timeout_seconds=settings.cdse_timeout_seconds,
                )
            except HTTPException as exc:
                # Refresh token expired or revoked; fall back to full password grant.
                if exc.status_code != status.HTTP_401_UNAUTHORIZED:
                    raise

        if token_data is None:
            token_data = self._post_token_request(
                token_url=settings.cdse_token_url,
                form_data={
                    'grant_type': 'password',
                    'client_id': CDSE_PUBLIC_CLIENT_ID,
                    'username': username,
                    'password': password,
                },
                timeout_seconds=settings.cdse_timeout_seconds,
            )

        access_token, expires_in, new_refresh_token, refresh_expires_in = token_data
        issued_at = time.monotonic()

        with self._lock:
            self._cached = _CachedToken(
                access_token=access_token,
                expires_at_monotonic=issued_at + max(0.0, float(expires_in)),
                refresh_token=new_refresh_token,
                refresh_expires_at_monotonic=(
                    issued_at + max(0.0, float(refresh_expires_in))
                    if new_refresh_token
                    else 0.0
                ),
            )
        return access_token

    def _post_token_request(
        self,
        *,
        token_url: str,
        form_data: dict[str, str],
        timeout_seconds: float,
    ) -> tuple[str, int, str | None, int]:
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.post(
                    token_url,
                    data=form_data,
                    headers={'Content-Type': 'application/x-www-form-urlencoded'},
                )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail='Timed out connecting to Copernicus Data Space identity provider.',
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail='Network error contacting Copernicus Data Space identity provider.',
            ) from exc

        if response.status_code in (400, 401, 403):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail='Copernicus Data Space authentication failed (invalid username or password).',
            )

        if response.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f'Copernicus Data Space identity provider returned HTTP {response.status_code}.',
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail='Invalid JSON response from Copernicus Data Space identity provider.',
            ) from exc

        access_token = payload.get('access_token')
        if not isinstance(access_token, str) or not access_token:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail='Copernicus Data Space token response did not include an access_token.',
            )

        expires_in = _parse_int(payload.get('expires_in'), default=600)
        refresh_token = payload.get('refresh_token')
        if not isinstance(refresh_token, str) or not refresh_token:
            refresh_token = None
        refresh_expires_in = _parse_int(payload.get('refresh_expires_in'), default=1800)

        return access_token, expires_in, refresh_token, refresh_expires_in


def _parse_int(value: object, *, default: int) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


cdse_auth_service = CdseAuthService()
