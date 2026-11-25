"""Tebar.app Social Media Management & Distribution Platform Integration.

Provides client and workflow helpers to distribute rendered vertical video clips
(Shorts, Reels, TikTok, Threads, X) directly to social media accounts via Tebar's REST API.
API Reference: https://docs.tebar.app
"""

import os
import uuid
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from autoclip.core.config import get_settings


class TebarAPIError(Exception):
    """Exception raised for errors during Tebar API requests."""

    def __init__(self, message: str, status_code: Optional[int] = None, response_body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class TebarClient:
    """Client for Tebar.app API v1.

    Supports:
    - Listing connected social media accounts (TikTok, Instagram, YouTube, etc.)
    - 3-step presigned media upload (initiate -> streaming S3 upload -> complete)
    - Creating and scheduling posts with idempotency protection
    - End-to-end clip publishing helper
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: int = 60,
    ):
        settings = get_settings()
        if api_key is not None:
            self.api_key = api_key.strip()
        else:
            self.api_key = (os.getenv("TEBAR_API_KEY") or getattr(settings, "tebar_api_key", "") or "").strip()
        raw_base = (
            base_url
            or os.getenv("TEBAR_API_BASE")
            or getattr(settings, "tebar_api_base", "https://api.tebar.app/v1")
        )
        self.base_url = raw_base.rstrip("/")
        self.timeout = timeout

    def is_configured(self) -> bool:
        """Checks if a valid Tebar API key is configured."""
        return bool(self.api_key)

    def _require_configured(self) -> None:
        if not self.is_configured():
            raise TebarAPIError(
                "Tebar API key is not configured. Set the TEBAR_API_KEY environment variable "
                "or configure it in your settings. Visit https://docs.tebar.app for details."
            )

    def _get_headers(self, idempotency_key: Optional[str] = None) -> Dict[str, str]:
        self._require_configured()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AutoClip-Studio/1.0",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _request(
        self,
        method: str,
        path: str,
        json_data: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Internal helper to dispatch JSON API requests to Tebar."""
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = self._get_headers(idempotency_key=idempotency_key)
        if extra_headers:
            headers.update(extra_headers)

        try:
            resp = requests.request(
                method=method,
                url=url,
                json=json_data,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as e:
            raise TebarAPIError(f"Network error connecting to Tebar ({url}): {e}") from e

        if not resp.ok:
            error_msg = f"Tebar API {resp.status_code} Error: {resp.text}"
            try:
                body = resp.json()
                if isinstance(body, dict):
                    error_msg = body.get("message") or body.get("error") or error_msg
            except Exception:
                body = resp.text
            raise TebarAPIError(error_msg, status_code=resp.status_code, response_body=body)

        try:
            return resp.json()
        except Exception:
            return {"raw_text": resp.text}

    def list_accounts(self) -> List[Dict[str, Any]]:
        """Lists connected social media accounts (TikTok, Instagram, YouTube, etc.).

        Returns:
            List of account dictionaries.
        """
        data = self._request("GET", "/accounts")
        # Handle responses returning list directly or wrapped in {"data": [...]} or {"accounts": [...]}
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            if "data" in data and isinstance(data["data"], list):
                return data["data"]
            if "accounts" in data and isinstance(data["accounts"], list):
                return data["accounts"]
        return [data] if isinstance(data, dict) else []

    def start_presigned_upload(
        self,
        mime_type: str = "video/mp4",
        size_bytes: int = 0,
    ) -> Dict[str, Any]:
        """Initiates a media upload session.

        POST /v1/media

        Returns:
            Dictionary containing media id, presigned upload URL, and optional upload headers.
        """
        payload = {
            "mime_type": mime_type,
            "size_bytes": size_bytes,
        }
        res = self._request("POST", "/media", json_data=payload)
        # Unwrap if nested under 'data'
        return res.get("data", res) if isinstance(res, dict) else {}

    def upload_file_data(
        self,
        upload_url: str,
        file_path: Path | str,
        upload_headers: Optional[Dict[str, str]] = None,
        mime_type: str = "video/mp4",
    ) -> None:
        """Uploads file content to the presigned S3/storage URL using streaming transfer.

        Streaming avoids loading entire video into RAM, keeping resource usage
        well within low-memory (2 GB RAM) environments.
        """
        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"File not found for upload: {file_path}")

        headers = {"Content-Type": mime_type}
        if upload_headers:
            headers.update(upload_headers)

        try:
            with open(p, "rb") as f:
                resp = requests.put(
                    upload_url,
                    data=f,
                    headers=headers,
                    timeout=max(self.timeout, 180),
                )
        except requests.RequestException as e:
            raise TebarAPIError(f"Failed to stream media payload to storage URL: {e}") from e

        if not resp.ok:
            raise TebarAPIError(
                f"Storage upload failed with HTTP {resp.status_code}: {resp.text}",
                status_code=resp.status_code,
                response_body=resp.text,
            )

    def complete_upload(self, media_id: str) -> Dict[str, Any]:
        """Finalizes the media upload session.

        POST /v1/media/{media_id}/complete
        """
        res = self._request("POST", f"/media/{media_id}/complete")
        return res.get("data", res) if isinstance(res, dict) else {}

    def upload_media(self, file_path: Path | str, mime_type: Optional[str] = None) -> str:
        """Convenience method executing the 3-step upload process.

        Returns:
            Uploaded media ID string.
        """
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"Clip file not found: {file_path}")

        if not mime_type:
            guessed, _ = mimetypes.guess_type(str(path))
            mime_type = guessed or "video/mp4"

        size_bytes = path.stat().st_size

        # Step 1: Initiate upload
        init_res = self.start_presigned_upload(mime_type=mime_type, size_bytes=size_bytes)
        media_id = init_res.get("id") or init_res.get("media_id")
        upload_url = init_res.get("upload_url") or init_res.get("url")
        upload_headers = init_res.get("upload_headers") or {}

        if not media_id or not upload_url:
            raise TebarAPIError(
                f"Invalid initiation response from Tebar (missing media_id or upload_url): {init_res}"
            )

        # Step 2: Stream file to presigned URL
        self.upload_file_data(
            upload_url=upload_url,
            file_path=path,
            upload_headers=upload_headers,
            mime_type=mime_type,
        )

        # Step 3: Complete upload
        self.complete_upload(media_id)
        return str(media_id)

    def resolve_account_ids(self, identifiers: List[str]) -> List[str]:
        """Resolves account handles/usernames (e.g. 'creator.handle' or '@creator.handle') to UUIDs."""
        accounts = self.list_accounts()
        resolved: List[str] = []
        for ident in identifiers:
            ident_clean = ident.strip().lstrip("@").lower()
            matched = False
            for acc in accounts:
                acc_id = str(acc.get("id"))
                acc_username = str(acc.get("username", "")).lstrip("@").lower()
                acc_name = str(acc.get("name", "")).lower()
                acc_display = str(acc.get("display_name", "")).lower()
                if (
                    ident == acc_id
                    or ident_clean == acc_username
                    or ident_clean == acc_name
                    or ident_clean == acc_display
                ):
                    resolved.append(acc_id)
                    matched = True
                    break
            if not matched:
                resolved.append(ident.strip())
        return resolved

    def create_post(
        self,
        content: str,
        media_ids: Optional[List[str]] = None,
        target_account_ids: Optional[List[str]] = None,
        scheduled_at: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        as_draft: bool = False,
        target_options: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Publishes or schedules a post across connected social media accounts.

        POST /v1/posts

        Args:
            content: Caption text or post description.
            media_ids: List of uploaded media IDs.
            target_account_ids: List of account IDs or usernames. If omitted or empty, all connected
                accounts from list_accounts() will be targeted.
            scheduled_at: Optional ISO 8601 timestamp string (e.g. "2026-11-20T10:00:00Z").
                If omitted, the post is published immediately.
            idempotency_key: Optional unique key to avoid duplicate posts on network retries.
                Generated automatically if not provided.
            as_draft: When True, targets (like TikTok) are configured with post_mode='draft'
                so they are uploaded to the creator's inbox/drafts instead of going live directly.
            target_options: Optional dictionary mapping account_id to platform options.

        Returns:
            Post creation response dictionary.
        """
        if target_account_ids is None or len(target_account_ids) == 0:
            accounts = self.list_accounts()
            target_account_ids = [str(acc.get("id")) for acc in accounts if acc.get("id")]
            if not target_account_ids:
                raise TebarAPIError("No active social accounts found connected in Tebar to publish to.")
        else:
            target_account_ids = self.resolve_account_ids(target_account_ids)

        if not idempotency_key:
            idempotency_key = uuid.uuid4().hex

        targets_payload: List[Dict[str, Any]] = []
        for aid in target_account_ids:
            target_item: Dict[str, Any] = {"account_id": aid}
            if target_options and aid in target_options:
                target_item["options"] = target_options[aid]
            elif as_draft:
                target_item["options"] = {"post_mode": "draft"}
            targets_payload.append(target_item)

        payload: Dict[str, Any] = {
            "content": content,
            "media_ids": media_ids or [],
            "targets": targets_payload,
        }
        if scheduled_at:
            payload["scheduled_at"] = scheduled_at

        return self._request(
            method="POST",
            path="/posts",
            json_data=payload,
            idempotency_key=idempotency_key,
        )

    def publish_clip(
        self,
        file_path: Path | str,
        caption: Optional[str] = None,
        target_account_ids: Optional[List[str]] = None,
        scheduled_at: Optional[str] = None,
        as_draft: bool = False,
        target_options: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """End-to-end helper to upload a clip and create/schedule a post on Tebar.

        Args:
            file_path: Path to rendered MP4 video clip.
            caption: Post caption / text. Defaults to video filename without extension.
            target_account_ids: Optional list of target account IDs.
            scheduled_at: Optional ISO timestamp for future publishing.
            as_draft: If True, post is created in draft mode (e.g. TikTok Creator Inbox).
            target_options: Optional dict mapping account_id to specific platform options.

        Returns:
            Dictionary containing media_id and post response.
        """
        path = Path(file_path)
        if caption is None:
            caption = path.stem.replace("_", " ").title()

        media_id = self.upload_media(path)
        post_res = self.create_post(
            content=caption,
            media_ids=[media_id],
            target_account_ids=target_account_ids,
            scheduled_at=scheduled_at,
            as_draft=as_draft,
            target_options=target_options,
        )
        return {
            "media_id": media_id,
            "post": post_res,
        }
