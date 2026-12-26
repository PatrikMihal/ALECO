"""Checks scripts/fetch_sources.py against a small local server: a broken download continues, a damaged one changes nothing.

Run: python3 -m unittest discover tests
"""
import contextlib
import hashlib
import http.server
import io
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_sources  # noqa: E402

FILE = bytes(range(256)) * 12_000  # 3 MB


class Server(http.server.BaseHTTPRequestHandler):
    """Serves one file and its checksum; can drop the first connection halfway or serve a damaged file."""
    checksum, cut, sent, damaged = hashlib.md5(FILE).hexdigest(), False, 0, False

    def do_GET(self):  # noqa: N802  (the name http.server asks for)
        """Answer like Geofabrik: the checksum, the whole file, or the rest of it."""
        cls = type(self)
        if self.path.endswith(".md5"):
            body = f"{cls.checksum}  slovakia-latest.osm.pbf\n".encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        start = int(self.headers.get("Range", "bytes=0-")[6:-1])
        body = (b"damaged" * 300_000 if cls.damaged else FILE)[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if cls.cut:
            cls.cut, body = False, body[:len(body) // 2]
        cls.sent += len(body)
        self.wfile.write(body)

    def log_message(self, *args):
        """Keep the test output clean."""


class DownloadTest(unittest.TestCase):
    """The extract is large and the connection is sometimes a phone."""

    def setUp(self):
        """Start the server and use a temporary cache folder that holds last month's file."""
        self.handler = type("Handler", (Server,), {})
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "slovakia-latest.osm.pbf"
        self.file.write_bytes(b"last month")

    def extract(self):
        """Run the download."""
        url = f"http://127.0.0.1:{self.server.server_port}/slovakia-latest.osm.pbf"
        with mock.patch.multiple(fetch_sources, PBF=self.file, PBF_URL=url), mock.patch("time.sleep"), \
                contextlib.redirect_stdout(io.StringIO()):
            fetch_sources.extract()

    def test_the_new_file_replaces_the_old(self):
        """And is not fetched again until the server has a newer one."""
        self.extract()
        self.assertEqual(self.file.read_bytes(), FILE)
        self.extract()
        self.assertEqual(self.handler.sent, len(FILE))

    def test_a_dropped_connection_is_continued(self):
        """The second try fetches only the missing half."""
        self.handler.cut = True
        self.extract()
        self.assertEqual(self.file.read_bytes(), FILE)
        self.assertEqual(self.handler.sent, len(FILE))

    def test_a_damaged_file_never_replaces_the_old(self):
        """The checksum does not match."""
        self.handler.damaged = True
        with self.assertRaises(SystemExit):
            self.extract()
        self.assertEqual(self.file.read_bytes(), b"last month")
        self.assertEqual([p.name for p in self.file.parent.iterdir()], [self.file.name])


if __name__ == "__main__":
    unittest.main()
