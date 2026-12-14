import time
import requests
from requests.exceptions import RequestException, ConnectionError, Timeout, HTTPError
from typing import Optional, Dict

from .parser import parse_page
from .models import ScrapedPage

class SimpleScraperClient:
    """
    A simple client to fetch and parse Telegram channel web preview pages.
    """
    BASE_URL: str = "https://t.me"
    DEFAULT_USER_AGENT: str = (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    )
    REQUEST_TIMEOUT: int = 15 # Slightly longer timeout

    def __init__(self, headers: Optional[Dict[str, str]] = None, max_retries: int = 3, backoff_base: float = 1.0):
        """
        Initializes the requests session with default headers merged with any provided headers.
        Transient network errors, HTTP 429 and 5xx responses are retried with exponential backoff.
        """
        self.session = requests.Session()
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = backoff_base
        default_headers = {
            'User-Agent': self.DEFAULT_USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
        }
        self.session.headers.update(default_headers)
        if headers:
            self.session.headers.update(headers)

    def get_channel_page(self, channel_username: str, before_token: Optional[str] = None) -> Optional[ScrapedPage]:
        """
        Fetches and parses a single page of posts from a channel's web view.

        Args:
            channel_username: The username of the target channel (without '@').
            before_token: The token/ID to fetch posts before this point (for pagination).

        Returns:
            A ScrapedPage object containing posts and next page token, or None on error.
        """
        url = f"{self.BASE_URL}/s/{channel_username}"
        params = {}
        if before_token:
            params['before'] = before_token

        def retry_delay(attempt: int, response=None) -> float:
            if response is not None:
                try:
                    retry_after = float(response.headers.get('Retry-After'))
                    if retry_after >= 0:
                        return retry_after
                except (TypeError, ValueError, AttributeError):
                    pass
            return self.backoff_base * (2 ** attempt)

        for attempt in range(self.max_retries + 1):
            response = None
            try:
                response = self.session.get(url, params=params, timeout=self.REQUEST_TIMEOUT)
                if response.status_code == 429 or 500 <= response.status_code < 600:
                    if attempt < self.max_retries:
                        delay = retry_delay(attempt, response)
                        print(f"Retrying {url} after HTTP {response.status_code} in {delay:.1f}s (attempt {attempt + 1}/{self.max_retries})")
                        time.sleep(delay)
                        continue
                response.raise_for_status()
                if response.status_code == 200:
                    return parse_page(response.text)
                print(f"Error: Received unexpected status code {response.status_code} for {url}")
                return None
            except Timeout:
                if attempt < self.max_retries:
                    delay = retry_delay(attempt)
                    print(f"Request timed out for {url}; retrying in {delay:.1f}s (attempt {attempt + 1}/{self.max_retries})")
                    time.sleep(delay)
                    continue
                print(f"Error: Request timed out for {url}")
                return None
            except ConnectionError:
                if attempt < self.max_retries:
                    delay = retry_delay(attempt)
                    print(f"Could not connect to {url}; retrying in {delay:.1f}s (attempt {attempt + 1}/{self.max_retries})")
                    time.sleep(delay)
                    continue
                print(f"Error: Could not connect to {url}. Check network connection.")
                return None
            except HTTPError as e:
                print(f"Error fetching {url}: {e}")
                return None
            except RequestException as e:
                if attempt < self.max_retries:
                    delay = retry_delay(attempt)
                    print(f"Error fetching {url}: {e}; retrying in {delay:.1f}s (attempt {attempt + 1}/{self.max_retries})")
                    time.sleep(delay)
                    continue
                print(f"Error fetching {url}: {e}")
                return None
            except Exception as e:
                print(f"An unexpected error occurred processing channel '{channel_username}': {e}")
                return None
        return None

    def close(self):
        """Closes the underlying requests session."""
        if self.session:
            self.session.close()
            print("Requests session closed.") # Optional: confirmation

    # Context manager support
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Ensures the session is closed when exiting a 'with' block."""
        self.close()