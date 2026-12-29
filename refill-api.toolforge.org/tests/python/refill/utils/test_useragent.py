import unittest

import pywikibot
import requests
from pywikibot.comms import http
from refill.utils.useragent import (
    PYWIKIBOT_USER_AGENT_FORMAT,
    TOOL_USER_AGENT,
    USER_AGENT,
)


class TestUserAgent(unittest.TestCase):
    def test_user_agent_follows_wikimedia_policy(self):
        # <client name>/<version> (<contact information>) <library>/<version>
        self.assertRegex(USER_AGENT, r"^reFill/\d+ \(.+\) python-requests/[\d.]+$")
        self.assertIn("https://github.com/wikimedia-gadgets/refill", USER_AGENT)
        self.assertRegex(USER_AGENT, r"(?i)\bbot\b")
        self.assertTrue(USER_AGENT.endswith(requests.__version__))

    def test_pywikibot_user_agent_identifies_the_tool(self):
        site = pywikibot.Site("en", "wikipedia")
        agent = http.user_agent(site, PYWIKIBOT_USER_AGENT_FORMAT)

        self.assertTrue(agent.startswith(TOOL_USER_AGENT))
        self.assertRegex(agent, r"Pywikibot/[\d.]+")
        self.assertNotIn("{", agent)
