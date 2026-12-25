"""Loopback readiness with hostname and trust chain verification."""
import http.client
import os
import socket
import ssl


def probe():
    host = os.environ["TG_HOST"]
    ctx = ssl.create_default_context(cafile=os.environ.get("TG_API_CA_FILE"))
    with socket.create_connection(("127.0.0.1", 8443), timeout=7) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            tls.sendall(f"GET /ready HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
            with http.client.HTTPResponse(tls) as response:
                response.begin()
                if response.status != 200:
                    raise SystemExit(1)


if __name__ == "__main__":
    probe()
