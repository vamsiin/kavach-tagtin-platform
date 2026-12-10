"""The manual checklist must be confirmed before a layout can be checked. Tests about something else get it confirmed
for them, through the API as the person checking, just before each 'check'. test_phase5_checklist tests the gate itself."""
import re

import pytest
from fastapi.testclient import TestClient

_CHECK = re.compile(r"^(/stations/\d+)/check$")


@pytest.fixture(autouse=True)
def _confirm_manual_checklist(request, monkeypatch):
    if request.module.__name__.endswith("test_phase5_checklist"):
        return
    post = TestClient.post

    def post_after_checklist(self, url, *args, **kwargs):
        m = _CHECK.match(str(url))
        if m:
            base, headers = f"{m.group(1)}/checklist", kwargs.get("headers")
            r = self.get(base, headers=headers)
            if r.status_code == 200 and r.json()["can_respond"]:
                for item in r.json()["items"]:
                    if item["status"] is None:
                        self.put(f"{base}/{item['rule_id']}", json={"status": "PASS"}, headers=headers)
        return post(self, url, *args, **kwargs)

    monkeypatch.setattr(TestClient, "post", post_after_checklist)
