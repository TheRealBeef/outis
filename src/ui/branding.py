"""server-side display branding and upstream credit. Outis, a fork of Odysseus
(github.com/odysseus-dev/odysseus), AGPL-3.0. Frontend twin: static/js/ui/theme/branding.js.
"""
import os

BRAND_NAME = "Outis"
BRAND_TAGLINE = "Nobody can help you with that"
BRAND_ALIAS = "outis"
BRAND_CHAT_TITLE = f"{BRAND_NAME} Chat"
UPSTREAM_NAME = "Odysseus"
UPSTREAM_URL = "https://github.com/odysseus-dev/odysseus"
FORK_CREDIT = f"{BRAND_NAME}, a fork of {UPSTREAM_NAME} (github.com/odysseus-dev/odysseus), AGPL-3.0"
LICENSE_NAME = "AGPL-3.0"
LICENSE_URL = "https://www.gnu.org/licenses/agpl-3.0.html"
PROJECT_URL = "https://github.com/TheRealBeef/outis"
SOURCE_URL = os.getenv("OUTIS_SOURCE_URL", "").strip() or PROJECT_URL
