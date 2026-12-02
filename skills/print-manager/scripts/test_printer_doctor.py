import shutil
import struct
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from printer_doctor import probe_uri


def ipp_attribute(tag, name, value):
    name = name.encode()
    return bytes([tag]) + struct.pack(">H", len(name)) + name + struct.pack(">H", len(value)) + value


class PrinterFixture(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            request = bytearray()
            while size := int(self.rfile.readline().strip(), 16):
                request.extend(self.rfile.read(size))
                self.rfile.read(2)
            self.rfile.readline()
        else:
            request = self.rfile.read(int(self.headers["Content-Length"]))
        if request[2:4] != b"\x00\x0b" or ipp_attribute(0x44, "", b"printer-state") not in request:
            self.send_error(400)
            return

        status = {
            "/ignored": 0x0001,
            "/conflicting": 0x0002,
            "/unavailable": 0x0502,
        }.get(self.path, 0x0000)
        response = bytes(request[:2]) + struct.pack(">H", status) + bytes(request[4:8])
        response += b"\x01" + ipp_attribute(0x47, "attributes-charset", b"utf-8")
        response += ipp_attribute(0x48, "attributes-natural-language", b"en")
        response += b"\x04" + ipp_attribute(0x22, "color-supported", b"\x01")
        if self.path != "/no-state":
            response += ipp_attribute(0x23, "printer-state", struct.pack(">I", 3))
        response += b"\x03"
        self.send_response(200)
        self.send_header("Content-Type", "application/ipp")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def log_message(self, *args):
        pass


@unittest.skipUnless(shutil.which("ipptool"), "requires ipptool")
class ProbeTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), PrinterFixture)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        self.endpoint = f"ipp://127.0.0.1:{server.server_port}"

    def test_optional_attributes_are_not_required(self):
        for path in ("/print", "/ignored", "/conflicting"):
            with self.subTest(path=path):
                result = probe_uri(self.endpoint + path)
                self.assertTrue(result["ipp_ok"], result)
                self.assertEqual(result["attributes"]["printer-state"], "idle")
                self.assertEqual(result["color"]["supported"], "true")
                self.assertNotIn("printer-more-info", result["attributes"])

    def test_response_errors_and_missing_state_are_rejected(self):
        for path in ("/unavailable", "/no-state"):
            with self.subTest(path=path):
                result = probe_uri(self.endpoint + path)
                self.assertFalse(result["ipp_ok"], result)


if __name__ == "__main__":
    unittest.main()
