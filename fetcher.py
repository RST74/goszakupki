from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from math import ceil
import re
import ssl
import time

import truststore
from bs4 import BeautifulSoup
from requests import Session
from requests.adapters import HTTPAdapter
from config import REQUEST_TIMEOUT, USER_AGENT

SEARCH_URL = "https://goszakupki.by/tenders/posted"


class SystemTrustAdapter(HTTPAdapter):
    """Keep native TLS verification local to this collector session."""

    def __init__(self):
        self.context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        super().__init__()

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, options = super().build_connection_pool_key_attributes(request, verify, cert)
        # Preserve an explicitly configured CA bundle (including REQUESTS_CA_BUNDLE).
        if verify is True:
            options["ssl_context"] = self.context
        return host, options


def collector_session():
    session = Session()
    session.mount("https://", SystemTrustAdapter())
    return session


class SiteRestriction(Exception):
    def __init__(self, reason, retry_at=None):
        super().__init__(reason)
        self.retry_at = retry_at


def retry_deadline(header, now):
    value = (header or "").strip()
    # SQLite and human-readable timestamps must both represent the deadline.
    latest = 253402300799  # 9999-12-31 23:59:59 UTC
    if re.fullmatch(r"[0-9]+", value):
        digits = value.lstrip("0") or "0"
        return latest if len(digits) > 12 else min(latest, now + int(digits))
    try:
        stamp = parsedate_to_datetime(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return max(now, ceil(stamp.timestamp()))
    except (ValueError, TypeError, OverflowError, OSError):
        return now + 3600


def captcha_page(response):
    soup = BeautifulSoup(response.content, "html.parser")
    if soup.select_one('.g-recaptcha, .h-captcha, .cf-turnstile, input[name*="captcha" i], '
                       'input[id*="captcha" i], iframe[src*="recaptcha" i], img[src*="captcha" i]'):
        return True
    text = " ".join(soup.stripped_strings).casefold()
    return any(s in text for s in ("подтвердите, что вы не робот", "введите код с картинки",
                                    "verify you are human", "please complete the captcha"))


def fetch_results(number, session):
    params = {"TendersSearch[num]": number}
    with session.get(SEARCH_URL, params=params,
                     timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT}) as response:
        if response.status_code == 429:
            deadline = retry_deadline(response.headers.get("Retry-After"), ceil(time.time()))
            when = (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=deadline)).isoformat()
            raise SiteRestriction(f"HTTP 429: следующая проверка разрешена с {when}", deadline)
        if response.status_code == 403:
            raise SiteRestriction("HTTP 403: площадка отказала в доступе")
        if response.headers.get("cf-mitigated") == "challenge" or captcha_page(response):
            raise SiteRestriction("Площадка запросила проверку пользователя (CAPTCHA)")
        response.raise_for_status()
        return response.content
