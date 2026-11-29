from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import os
import json


def build_response(path, hostname=None, version=None):

    hostname = hostname or socket.gethostname()

    version = version or os.getenv(
        "APP_VERSION",
        "unknown"
    )

    if path == "/health":

        return (
            200,
            "text/plain",
            b"healthy"
        )

    if path == "/":

        response = {
            "application": "arrise-cicd",
            "hostname": hostname,
            "version": version
        }

        return (
            200,
            "application/json",
            json.dumps(response).encode()
        )

    return (
        404,
        "text/plain",
        b"not found"
    )


class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        status_code, content_type, body = build_response(
            self.path
        )

        self.send_response(status_code)

        self.send_header(
            "Content-Type",
            content_type
        )

        self.end_headers()

        self.wfile.write(body)


def run_server():

    server = HTTPServer(
        ("0.0.0.0", 8080),
        Handler
    )

    print(
        "arrise-cicd listening on port 8080"
    )

    server.serve_forever()


if __name__ == "__main__":
    run_server()