"""Narrow, cheap guards for paths this read-only Python site never serves."""

import re
from urllib.parse import unquote

# Named bulk collectors only. Googlebot, Google-InspectionTool, Yeti,
# bingbot and interactive fetchers remain subject to the existing read quotas.
BLOCKED_BULK_CRAWLERS = (
    "ClaudeBot", "Claude-SearchBot", "Claude-Web", "anthropic-ai",
    "Amazonbot", "AhrefsBot", "SerpstatBot", "SemrushBot", "DotBot",
    "MJ12bot", "BLEXBot", "DataForSeoBot", "GPTBot", "CCBot", "Bytespider",
    "PetalBot", "Diffbot", "ImagesiftBot", "meta-externalagent",
)
_BULK_CRAWLER = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(re.escape(name) for name in BLOCKED_BULK_CRAWLERS)
    + r")(?![a-z0-9-])",
    re.I,
)


def is_bulk_crawler(user_agent: str) -> bool:
    return bool(_BULK_CRAWLER.search(user_agent))


def scanner_probe_reason(path: str) -> str | None:
    # ASGI normally decodes once; one additional pass also rejects common
    # double-encoded probes. This is classification, never a filesystem path.
    parts = unquote(path).replace("\\", "/").lower().split("/")
    if any(part == ".env" or part.startswith(".env.") for part in parts):
        return "environment_file"
    if any(part in {".git", ".svn", ".hg"} for part in parts):
        return "source_control_metadata"
    if any(part in {"wp-admin", "wp-content", "wp-includes", "wp-login.php"} for part in parts):
        return "wordpress_path"
    if any(part.endswith((".php", ".php3", ".php4", ".php5", ".phtml", ".phar"))
           for part in parts):
        return "php_endpoint"
    return None
