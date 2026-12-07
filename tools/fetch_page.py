"""Shared by the update scripts: download a page safely.

Only https is used, redirects may only go to https, and a page larger than the limit is refused,
so a changed or hijacked source cannot make the script read a local file or fill the disk.
"""
import urllib.request

MAX_BYTES = 20 * 1024 * 1024


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        if not new_url.lower().startswith("https://"):
            return None
        return super().redirect_request(request, fp, code, message, headers, new_url)


def fetch_page(url: str, timeout: int) -> str:
    if not url.lower().startswith("https://"):
        raise ValueError(f"refusing to fetch a URL that is not https: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "aimanifest-updater"})
    with urllib.request.build_opener(_HttpsOnly).open(request, timeout=timeout) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f"{url} is larger than {MAX_BYTES // (1024 * 1024)} MB")
    return body.decode("utf-8")
