from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import os
import json


class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"healthy")
            return

        if self.path == "/":
            response = {
                "application": "arrise-cicd",
                "hostname": socket.gethostname(),
                "version": os.getenv("APP_VERSION", "unknown")
            }

            body = json.dumps(response).encode()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()


HTTPServer(
    ("0.0.0.0", 8080),
    Handler
).serve_forever()