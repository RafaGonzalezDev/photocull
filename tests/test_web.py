"""Exercise the local web UI without a camera card, account or real library."""
import json
import re
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import cull


class WebTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.library = root / "runs"
        card = root / "camera"
        card.mkdir()
        Image.new("RGB", (48, 32), "white").save(card / "sample.jpg")
        for name, color in (("first", "red"), ("second", "blue")):
            work = cull.W(self.library / name)
            for directory in ("previews", "originals"):
                (work / directory).mkdir(parents=True)
                Image.new("RGB", (48, 32), color).save(work / directory / "same.jpg")
            photo = {"file": "same.jpg", "label": "A", "time": "2026-04-05T12:00:00",
                     "preview": "previews/same.jpg", "pass1": "ok", "pass1_reason": "", "final": "keep"}
            group = {"id": "G001", "photos": [photo], "decision": {"keep": ["A"], "note": "In focus."}}
            cull.save_json(work / "state.json", {"run": "Shared title", "groups": [group], "finished": True})
            cull.save_json(work / "best.json", {"picks": {}})
        fake = patch.multiple(cull, LIBRARY=self.library, _CACHE={}, card_folders=lambda: [card],
                              model_choices=list, plan_usage=dict, claude_plan=dict, job_status=dict)
        fake.start()
        self.addCleanup(fake.stop)
        selected = patch.object(cull.HomeHandler, "run", None)
        selected.start()
        self.addCleanup(selected.stop)

    def serve(self, handler=cull.HomeHandler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.http = HTTPConnection(*server.server_address, timeout=5)
        self.addCleanup(self.http.close)

    def request(self, path, payload=None, status=200):
        if payload is None:
            self.http.request("GET", path)
        else:
            self.http.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
        response = self.http.getresponse()
        body = response.read()
        self.assertEqual(response.status, status, path)
        if response.headers.get_content_type() == "application/json":
            return json.loads(body)
        return body

    def test_external_assets_and_local_thumbnails(self):
        self.serve()
        for url, page in (("/", "home"), ("/review?run=first", "review")):
            html = self.request(url).decode()
            self.assertNotRegex(html, r"(?i)<style\b|\s(?:style|on[a-z]+)\s*=|<script\b(?![^>]*\bsrc\s*=)")
            self.assertIn(f"/static/js/{page}/main.js", html)
            self.assertIn(f"/static/css/{page}.css", html)
            for path in re.findall(r'(?:src|href)="(/static/[^"]+)"', html):
                self.assertTrue(self.request(path), path)
        self.assertTrue(self.request("/static/fonts/ibm-plex-sans.woff2").startswith(b"wOF2"))
        self.request("/static/../config.json", status=404)
        home = self.request("/api/home")
        card = home["card"]["previews"][0]
        self.assertIn(card["day"], home["card"]["per_day"])
        run = home["runs"][0]
        for path in (card["url"], run["cover"], run["previews"][0]):
            self.assertTrue(self.request(path).startswith(b"\xff\xd8"), path)

    def test_review_tabs_keep_reads_and_writes_in_the_requested_run(self):
        self.serve()
        self.assertTrue(self.request("/api/select", {"run": "second"})["ok"])
        self.request("/review?run=first")
        self.request("/review?run=second")
        for name in ("first", "second"):
            path = cull.W(self.library / name) / "previews" / "same.jpg"
            self.assertEqual(self.request(f"/previews/same.jpg?run={name}"), path.read_bytes())

        self.request("/api/best?run=first", {"file": "same.jpg", "best": True})
        self.request("/api/save?run=first", {"decisions": {"same.jpg": "maybe"}})
        self.assertTrue((self.library / "first/Not kept/same.jpg").is_file())
        entry = next(r for r in self.request("/api/home")["runs"] if r["name"] == "first")
        self.assertEqual((entry["keepers"], entry["not_kept"], entry["unusable"]), (0, 1, 0))
        dropped = self.request("/api/data?run=first")["groups"][0]["photos"][0]
        self.assertTrue(dropped["best_marked"])
        self.assertFalse(dropped["best"])
        keep = {"decisions": {"same.jpg": "keep"}}
        self.request("/api/finish?run=first", keep)
        self.assertTrue((self.library / "first/Best/same.jpg").is_file())
        self.request("/api/comment?run=first", {"key": "G001", "text": "Good light."})
        with patch.object(cull, "open_folder") as show:
            for endpoint, folder in (("open", "Keepers"), ("open-best", "Best")):
                self.request(f"/api/{endpoint}?run=first", {})
                show.assert_called_with(self.library / "first" / folder)
        self.request("/api/done?run=first", keep)

        first = self.request("/api/data?run=first")
        self.assertEqual(first["folder"], "first")
        self.assertTrue(first["review_done"])
        self.assertEqual(first["comments"], {"G001": "Good light."})
        self.assertEqual(first["groups"][0]["note"], "In focus.")
        self.assertTrue(first["groups"][0]["photos"][0]["best"])
        second = self.request("/api/data?run=second")
        self.assertEqual(second["folder"], "second")
        self.assertFalse(second["review_done"])
        self.assertFalse(second["groups"][0]["photos"][0]["best_marked"])
        self.assertEqual(second["comments"], {})
        self.assertEqual(self.request("/api/data")["folder"], "second")

    def test_invalid_run_never_falls_back_to_the_selected_run(self):
        self.serve()
        self.request("/api/select", {"run": "second"})
        self.request("/review?run=unknown", status=404)
        self.request("/previews/same.jpg?run=unknown", status=404)
        self.request("/api/data?run=first&run=second", status=404)
        self.request("/api/comment?run=unknown", {"key": "G001", "text": "Wrong run"}, status=404)
        self.assertEqual(self.request("/api/data")["comments"], {})

    def test_standalone_review_is_bound_to_its_own_run(self):
        with patch.object(cull.ReviewHandler, "run", self.library / "first"):
            self.serve(cull.ReviewHandler)
            self.assertIn(b"/static/js/review/main.js", self.request("/"))
            self.assertTrue(self.request("/static/css/review.css"))
            self.assertEqual(self.request("/api/data")["folder"], "first")
            self.assertTrue(self.request("/previews/same.jpg?run=first").startswith(b"\xff\xd8"))
            self.request("/api/comment?run=first", {"key": "G001", "text": "Standalone"})
            self.assertEqual(self.request("/api/data?run=first")["comments"], {"G001": "Standalone"})
            self.request("/api/data?run=second", status=404)
