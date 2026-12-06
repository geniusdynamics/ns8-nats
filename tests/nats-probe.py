#
# Copyright (C) 2026 Genius Dynamics
# SPDX-License-Identifier: GPL-3.0-or-later
#

"""Test client: connect with the output of grant-client and use JetStream
through the NATS text protocol (no extra package). The grant (password
included) comes from stdin, never from argv:

    runagent -m nats1 python3 /tmp/nats-probe.py OP SUBJECT COUNT < grant.json

OP:
  publish  publish COUNT messages to SUBJECT, each with a JetStream ack
  denied   publish to SUBJECT and expect a permissions violation
  consume  create the durable consumer "probe" on the granted stream and
           fetch and ack up to COUNT messages
  ping     connect only

Prints a JSON object without secrets.
"""

import json
import secrets
import socket
import sys
import time
from urllib.parse import urlparse


class Client:
    def __init__(self, url, user, password, timeout=5):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port or 4222), timeout=timeout)
        self.fp = self.sock.makefile("rb")
        line = self.readline()
        assert line.startswith(b"INFO ")
        connect = {"verbose": False, "pedantic": False, "user": user, "pass": password,
                   "name": "nats-probe", "lang": "python", "version": "1.0", "protocol": 1,
                   "headers": True, "no_responders": True}
        self.sock.sendall(b"CONNECT " + json.dumps(connect).encode() + b"\r\nPING\r\n")
        self.wait_pong()
        self.sid = 0

    def readline(self):
        line = self.fp.readline()
        if not line:
            raise RuntimeError("connection closed")
        return line.rstrip(b"\r\n")

    def wait_pong(self):
        while True:
            line = self.readline()
            if line == b"PONG":
                return
            if line == b"PING":
                self.sock.sendall(b"PONG\r\n")
            elif line.startswith(b"-ERR"):
                raise RuntimeError(line[5:].decode().strip(" '"))

    def read_msg(self, line):
        parts = line.decode().split()
        hsize = int(parts[-2]) if parts[0] == "HMSG" else 0
        size = int(parts[-1])
        nfields = 6 if parts[0] == "HMSG" else 5
        reply = parts[3] if len(parts) == nfields else ""
        data = self.fp.read(size + 2)[:size]
        status = ""
        if hsize:
            first = data[:hsize].decode().split("\r\n", 1)[0].split()
            status = first[1] if len(first) > 1 else ""
            data = data[hsize:]
        return parts[2], reply, data, status

    def request(self, subject, data=b"", timeout=5):
        self.sid += 1
        sid = str(self.sid)
        inbox = "_INBOX." + secrets.token_hex(11)
        self.sock.sendall(f"SUB {inbox} {sid}\r\nUNSUB {sid} 1\r\nPUB {subject} {inbox} {len(data)}\r\n".encode()
                          + data + b"\r\n")
        deadline = time.time() + timeout
        while True:
            self.sock.settimeout(max(0.1, deadline - time.time()))
            line = self.readline()
            if line == b"PING":
                self.sock.sendall(b"PONG\r\n")
            elif line.startswith(b"-ERR"):
                raise RuntimeError(line[5:].decode().strip(" '"))
            elif line.startswith((b"MSG ", b"HMSG ")):
                msid, reply, payload, status = self.read_msg(line)
                if msid == sid:
                    if status == "503":
                        raise RuntimeError("no responders")
                    return reply, payload

    def publish(self, subject, data=b""):
        self.sock.sendall(f"PUB {subject} {len(data)}\r\n".encode() + data + b"\r\n")
        self.sock.sendall(b"PING\r\n")
        self.wait_pong()


def main():
    op, subject, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    grant = json.load(sys.stdin)
    result = {"ok": False}
    try:
        client = Client(grant["servers"][0], grant["username"], grant["password"])
        if op == "ping":
            result["ok"] = True
        elif op == "publish":
            seqs = []
            for i in range(count):
                _, payload = client.request(subject, json.dumps({"probe": i}).encode())
                ack = json.loads(payload)
                if "error" in ack:
                    raise RuntimeError(ack["error"].get("description"))
                seqs.append(ack["seq"])
                result["stream"] = ack["stream"]
            result.update({"ok": len(seqs) == count, "first_seq": seqs[0], "last_seq": seqs[-1]})
        elif op == "denied":
            try:
                client.publish(subject, b"x")
                result["error"] = "published"
            except RuntimeError as ex:
                result["ok"] = "Permissions Violation" in str(ex)
                result["error"] = str(ex)[:120]
        elif op == "consume":
            stream = grant["stream"]["name"]
            config = {"stream_name": stream, "config": {"durable_name": "probe", "ack_policy": "explicit",
                                                        "deliver_policy": "all", "filter_subject": subject}}
            _, payload = client.request(f"$JS.API.CONSUMER.CREATE.{stream}.probe",
                                        json.dumps(config).encode())
            created = json.loads(payload)
            if "error" in created:
                raise RuntimeError(created["error"].get("description"))
            got = 0
            for _ in range(count):
                reply, payload = client.request(f"$JS.API.CONSUMER.MSG.NEXT.{stream}.probe",
                                                json.dumps({"batch": 1, "no_wait": True}).encode())
                if not reply.startswith("$JS.ACK."):
                    break
                client.publish(reply, b"+ACK")
                got += 1
            result.update({"ok": got == count, "received": got})
    except Exception as ex:
        result["error"] = f"{type(ex).__name__}: {str(ex)[:160]}"
    print(json.dumps(result))


main()
