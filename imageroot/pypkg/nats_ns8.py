#
# Copyright (C) 2026 Genius Dynamics
# SPDX-License-Identifier: GPL-3.0-or-later
#

"""Shared helpers of the ns8-nats actions, events and commands.

Secrets (passwords of the module NATS users, the dashboard cookie secret,
the OIDC client secret) live in the 0600 file state/secrets.env. Client
passwords are never stored: state/clients.json keeps only their bcrypt
hashes. Nothing secret goes to the module environment, the cluster Redis,
argv or logs.

The module talks to NATS with a minimal client of the NATS text protocol
(no extra Python package), as the "ns8admin" user, through the loopback
client port.
"""

import fcntl
import hashlib
import ipaddress
import json
import os
import re
import secrets
import socket
import sys
import time
import urllib.request

SERVICE = "nats"
EVENT_CHANGED = "service-nats-changed"
ADMIN_USER = "ns8admin"
DASHBOARD_USER = "ns8dashboard"
RESERVED_USERS = (ADMIN_USER, DASHBOARD_USER)
CLIENT_ID_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,62}$")
STREAM_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Subjects a client may ask for: the first token is a literal that does not
# start with "$" or "_", so no request can reach the JetStream API ($JS.>),
# the system account ($SYS.>) or the reply inboxes of other clients.
SUBJECT_RE = re.compile(r"^[A-Za-z0-9-][A-Za-z0-9_-]*(\.([A-Za-z0-9_-]+|\*))*(\.>)?$")
SUBJECT_MAX = 255
DEFAULT_MAX_AGE_HOURS = 168
MAX_AGE_HOURS_LIMIT = 87600
CONTAINER = "nats-server"
UNITS = {
    "pod": "nats.service",
    "server": "nats-server.service",
    "nui": "nui.service",
    "oauth2-proxy": "oauth2-proxy.service",
}
NUI_PORT = 31311
OAUTH2_PROXY_PORT = 4180
BCRYPT_ROUNDS = 11

SECRETS_FILE = "secrets.env"
CLIENTS_FILE = "clients.json"
STREAMS_BACKUP_FILE = "jetstream-streams.json"
LOCK_FILE = ".clients.lock"


def log(*args):
    print(*args, file=sys.stderr)


def _agent():
    import agent
    return agent


def warning(msg):
    log(_agent().SD_WARNING + msg)


def env(name, default=""):
    return os.environ.get(name, default)


# ---------------------------------------------------------------------------
# State files and secrets
# ---------------------------------------------------------------------------

def state_dir():
    return env("AGENT_STATE_DIR") or os.getcwd()


def state_path(*parts):
    return os.path.join(state_dir(), *parts)


def write_private(path, text, mode=0o600):
    """Atomic write of a file that is created with the given mode.
    Returns True when the content changed."""
    try:
        with open(path) as fp:
            if fp.read() == text:
                os.chmod(path, mode)
                return False
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w") as fp:
            fp.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return True


def remove_file(path):
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def read_envfile(path):
    values = {}
    try:
        with open(path) as fp:
            for line in fp:
                line = line.rstrip("\n")
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key] = value
    except FileNotFoundError:
        pass
    return values


def read_secrets():
    return read_envfile(state_path(SECRETS_FILE))


def write_secrets(values):
    text = "".join(f"{k}={v}\n" for k, v in sorted(values.items()))
    write_private(state_path(SECRETS_FILE), text)


def new_password():
    # 64 hexadecimal characters: safe in URLs and config files without
    # escaping, and below the 72 bytes bcrypt limit
    return secrets.token_hex(32)


def bcrypt_hash(password):
    import bcrypt
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode()
    # $2a$ and $2b$ are the same algorithm for passwords shorter than 255
    # bytes; $2a$ is the prefix of the NATS documentation
    return "$2a$" + hashed[4:] if hashed.startswith("$2b$") else hashed


def ensure_secrets():
    """Generate the missing module secrets. Returns the secrets map."""
    values = read_secrets()
    changed = False
    for user, key in ((ADMIN_USER, "NATS_ADMIN"), (DASHBOARD_USER, "NATS_DASHBOARD")):
        if not values.get(f"{key}_PASSWORD"):
            values[f"{key}_PASSWORD"] = new_password()
            values.pop(f"{key}_HASH", None)
            changed = True
        if not values.get(f"{key}_HASH"):
            values[f"{key}_HASH"] = bcrypt_hash(values[f"{key}_PASSWORD"])
            changed = True
    if not values.get("OAUTH2_PROXY_COOKIE_SECRET"):
        # 32 characters: oauth2-proxy wants a 16, 24 or 32 bytes secret
        values["OAUTH2_PROXY_COOKIE_SECRET"] = secrets.token_hex(16)
        changed = True
    if changed:
        write_secrets(values)
    return values


def set_secret(key, value):
    values = read_secrets()
    if value:
        values[key] = value
    else:
        values.pop(key, None)
    write_secrets(values)


class Lock:
    """Exclusive lock of the client list, held by grant and revoke"""

    def __enter__(self):
        self.fp = open(state_path(LOCK_FILE), "a")
        fcntl.flock(self.fp, fcntl.LOCK_EX)
        return self

    def __exit__(self, *args):
        fcntl.flock(self.fp, fcntl.LOCK_UN)
        self.fp.close()


def read_clients():
    """{"clients": {client_id: {...}}, "streams": {name: {...}}}"""
    try:
        with open(state_path(CLIENTS_FILE)) as fp:
            data = json.load(fp)
    except FileNotFoundError:
        data = {}
    data.setdefault("clients", {})
    data.setdefault("streams", {})
    return data


def write_clients(data):
    write_private(state_path(CLIENTS_FILE), json.dumps(data, indent=2, sort_keys=True) + "\n")


# ---------------------------------------------------------------------------
# Environment and endpoints
# ---------------------------------------------------------------------------

def is_configured():
    return env("NATS_CONFIGURED") == "1"


def is_dashboard():
    return env("NATS_DASHBOARD") == "1"


def stream_max_age_hours():
    value = env("NATS_STREAM_MAX_AGE_HOURS", str(DEFAULT_MAX_AGE_HOURS))
    return int(value) if value.isdigit() and int(value) > 0 else DEFAULT_MAX_AGE_HOURS


def ports():
    """{"client": port, "monitor": port, "dashboard": port}"""
    values = [int(p) for p in env("TCP_PORTS").split(",") if p.strip().isdigit()]
    if not values and env("TCP_PORT").isdigit():
        values = [int(env("TCP_PORT"))]
    while len(values) < 3:
        values.append(0)
    return {"client": values[0], "monitor": values[1], "dashboard": values[2]}


_vpn_cache = {}


def vpn_ip(node_id=None, rdb=None):
    """VPN address of a node (the local one by default), "" if unknown"""
    node_id = str(node_id or env("NODE_ID"))
    if node_id in _vpn_cache:
        return _vpn_cache[node_id]
    value = ""
    try:
        rdb = rdb or _agent().redis_connect(use_replica=True)
        value = rdb.hget(f"node/{node_id}/vpn", "ip_address") or ""
        ipaddress.ip_address(value)
    except Exception as ex:
        if value:
            warning(f"Invalid VPN address of node {node_id}: {ex}")
        value = ""
    _vpn_cache[node_id] = value
    return value


def local_host():
    return vpn_ip() or "127.0.0.1"


def server_url(host=None):
    return f"nats://{host or local_host()}:{ports()['client']}"


def nats_version():
    image = env("NATS_IMAGE")
    tag = image.rsplit(":", 1)[-1] if ":" in image.rsplit("/", 1)[-1] else ""
    return tag.split("-", 1)[0]


# ---------------------------------------------------------------------------
# Subjects and client permissions
# ---------------------------------------------------------------------------

def valid_subject(subject):
    return isinstance(subject, str) and len(subject) <= SUBJECT_MAX and bool(SUBJECT_RE.match(subject))


def dedupe(items):
    return list(dict.fromkeys(items))


def client_permissions(client):
    """Effective (publish, subscribe) allow lists of a client record"""
    publish = list(client.get("publish") or [])
    subscribe = list(client.get("subscribe") or [])
    # Replies of JetStream publish acks and of every request
    subscribe.append("_INBOX.>")
    stream = client.get("stream") or ""
    if stream:
        publish += ["$JS.API.INFO", f"$JS.API.STREAM.INFO.{stream}"]
        if client.get("consumer"):
            publish += [
                "$JS.API.STREAM.NAMES",
                f"$JS.API.CONSUMER.CREATE.{stream}",
                f"$JS.API.CONSUMER.CREATE.{stream}.>",
                f"$JS.API.CONSUMER.DURABLE.CREATE.{stream}.*",
                f"$JS.API.CONSUMER.INFO.{stream}.*",
                f"$JS.API.CONSUMER.DELETE.{stream}.*",
                f"$JS.API.CONSUMER.MSG.NEXT.{stream}.*",
                f"$JS.API.CONSUMER.LIST.{stream}",
                f"$JS.API.CONSUMER.NAMES.{stream}",
                f"$JS.ACK.{stream}.>",
                f"$JS.FC.{stream}.>",
            ]
    return dedupe(publish), dedupe(subscribe)


# ---------------------------------------------------------------------------
# Rendered files
# ---------------------------------------------------------------------------

def render_server_config(values=None, clients=None):
    """Write state/nats/nats.json. Returns True when it changed."""
    values = values or ensure_secrets()
    clients = clients if clients is not None else read_clients()
    full = {"publish": {"allow": [">"]}, "subscribe": {"allow": [">"]}}
    users = [{"user": ADMIN_USER, "password": values["NATS_ADMIN_HASH"], "permissions": full}]
    if is_dashboard():
        users.append({"user": DASHBOARD_USER, "password": values["NATS_DASHBOARD_HASH"], "permissions": full})
    for client_id in sorted(clients["clients"]):
        client = clients["clients"][client_id]
        publish, subscribe = client_permissions(client)
        perms = {"subscribe": {"allow": subscribe}}
        # An empty allow list would allow everything: deny all instead
        perms["publish"] = {"allow": publish} if publish else {"deny": [">"]}
        users.append({"user": client["username"], "password": client["password_hash"], "permissions": perms})
    config = {
        "server_name": env("MODULE_ID") or "nats",
        "listen": "0.0.0.0:4222",
        "http": "0.0.0.0:8222",
        "max_payload": 1048576,
        "jetstream": {"store_dir": "/data"},
        "authorization": {"users": users},
    }
    cfgdir = state_path("nats")
    os.makedirs(cfgdir, mode=0o700, exist_ok=True)
    os.chmod(cfgdir, 0o700)
    return write_private(os.path.join(cfgdir, "nats.json"), json.dumps(config, indent=2) + "\n")


def pod_publish_args():
    """--publish options of the pod"""
    p = ports()
    host = vpn_ip()
    publish = []
    if host and host != "127.0.0.1":
        publish.append(f"--publish={host}:{p['client']}:4222")
    publish += [
        f"--publish=127.0.0.1:{p['client']}:4222",
        f"--publish=127.0.0.1:{p['monitor']}:8222",
        f"--publish=127.0.0.1:{p['dashboard']}:{OAUTH2_PROXY_PORT}",
    ]
    return publish


def render_pod_env():
    """Write state/pod.args with the published ports of the pod (read by
    nats-pod-create). Returns True when it changed: the pod must be
    created again."""
    return write_private(state_path("pod.args"), "\n".join(pod_publish_args()) + "\n", 0o644)


def render_dashboard(values=None):
    """Write the NUI connection (state/nui/) and the oauth2-proxy
    environment (state/oauth2-proxy.env), or remove them when the
    dashboard is off. Returns True when they changed."""
    values = values or ensure_secrets()
    nui_dir = state_path("nui")
    nui_file = os.path.join(nui_dir, f"{env('MODULE_ID') or 'nats'}.json")
    proxy_file = state_path("oauth2-proxy.env")
    if not is_dashboard():
        changed = remove_file(proxy_file)
        if os.path.isdir(nui_dir):
            for name in os.listdir(nui_dir):
                changed = remove_file(os.path.join(nui_dir, name)) or changed
        return changed
    os.makedirs(nui_dir, mode=0o700, exist_ok=True)
    os.chmod(nui_dir, 0o700)
    context = {
        "description": "ns8-nats " + (env("MODULE_ID") or ""),
        "url": "nats://127.0.0.1:4222",
        "user": DASHBOARD_USER,
        "password": values["NATS_DASHBOARD_PASSWORD"],
    }
    changed = write_private(nui_file, json.dumps(context, indent=2) + "\n")
    host = env("TRAEFIK_HOST")
    proxy = {
        "OAUTH2_PROXY_PROVIDER": "oidc",
        "OAUTH2_PROXY_PROVIDER_DISPLAY_NAME": "NethServer",
        "OAUTH2_PROXY_OIDC_ISSUER_URL": env("OIDC_ISSUER"),
        "OAUTH2_PROXY_CLIENT_ID": env("OIDC_CLIENT_ID"),
        "OAUTH2_PROXY_CLIENT_SECRET": values.get("OIDC_CLIENT_SECRET", ""),
        "OAUTH2_PROXY_COOKIE_SECRET": values["OAUTH2_PROXY_COOKIE_SECRET"],
        "OAUTH2_PROXY_COOKIE_NAME": "_ns8_nats_" + re.sub(r"[^a-z0-9]", "", env("MODULE_ID")),
        "OAUTH2_PROXY_COOKIE_SECURE": "true",
        "OAUTH2_PROXY_REDIRECT_URL": f"https://{host}/oauth2/callback",
        "OAUTH2_PROXY_HTTP_ADDRESS": f"0.0.0.0:{OAUTH2_PROXY_PORT}",
        "OAUTH2_PROXY_UPSTREAMS": f"http://127.0.0.1:{NUI_PORT}/",
        "OAUTH2_PROXY_REVERSE_PROXY": "true",
        "OAUTH2_PROXY_EMAIL_DOMAINS": "*",
        "OAUTH2_PROXY_SCOPE": "openid email profile",
        "OAUTH2_PROXY_CODE_CHALLENGE_METHOD": "S256",
        "OAUTH2_PROXY_SKIP_PROVIDER_BUTTON": "true",
        # LDAP accounts of a user domain often have no verified e-mail
        "OAUTH2_PROXY_INSECURE_OIDC_ALLOW_UNVERIFIED_EMAIL": "true",
        "OAUTH2_PROXY_SHOW_DEBUG_ON_ERROR": "false",
    }
    groups = [g for g in env("OIDC_ALLOWED_GROUPS").split(",") if g]
    if groups:
        proxy["OAUTH2_PROXY_OIDC_GROUPS_CLAIM"] = "groups"
        proxy["OAUTH2_PROXY_ALLOWED_GROUPS"] = ",".join(groups)
    text = "".join(f"{k}={v}\n" for k, v in proxy.items())
    return write_private(proxy_file, text) or changed


def render_all():
    """Render every file. Returns {"server": bool, "pod": bool,
    "dashboard": bool} with the parts that changed."""
    values = ensure_secrets()
    return {
        "server": render_server_config(values),
        "pod": render_pod_env(),
        "dashboard": render_dashboard(values),
    }


# ---------------------------------------------------------------------------
# Service management
# ---------------------------------------------------------------------------

def systemctl(*args, check=False):
    proc = _agent().run_helper("systemctl", "--user", *args)
    if check:
        proc.check_returncode()
    return proc.returncode == 0


def unit_active(unit):
    return systemctl("-q", "is-active", unit)


def monitor_get(path, timeout=3.0):
    url = f"http://127.0.0.1:{ports()['monitor']}{path}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.load(resp)


def wait_ready(timeout=120):
    """Wait until the server answers /healthz with JetStream ready"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if monitor_get("/healthz", timeout=2).get("status") == "ok":
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def reload_server(timeout=15):
    """Send SIGHUP to nats-server and wait until the configuration is
    loaded again. Returns False when the server is not running."""
    if not unit_active(UNITS["server"]):
        return False
    try:
        before = monitor_get("/varz").get("config_load_time")
    except Exception:
        before = None
    proc = _agent().run_helper("podman", "kill", "--signal=HUP", CONTAINER)
    if proc.returncode != 0:
        warning("Cannot signal the NATS server to reload")
        return False
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            varz = monitor_get("/varz")
        except Exception:
            continue
        if before is None or varz.get("config_load_time") != before:
            return True
    warning("The NATS server did not confirm the configuration reload")
    return True


# ---------------------------------------------------------------------------
# Service record
# ---------------------------------------------------------------------------

def service_key(module_id=None):
    return f"module/{module_id or env('MODULE_ID')}/srv/tcp/{SERVICE}"


def publish_event(rdb, name, payload):
    rdb.publish(f"{env('AGENT_ID')}/event/{name}", json.dumps(payload))


def publish_record(rdb=None, fire_events=True):
    """Publish the service record (no secrets) and fire
    service-nats-changed when it changed. Returns True on change."""
    rdb = rdb or _agent().redis_connect(privileged=True)
    key = service_key()
    current = rdb.hgetall(key)
    host = local_host()
    port = str(ports()["client"])
    record = {
        "host": host,
        "port": port,
        "url": f"nats://{host}:{port}",
        "jetstream": "1",
        "tls": "0",
        "module_id": env("MODULE_ID"),
        "node_id": env("NODE_ID"),
        "version": nats_version(),
    }
    if current == record:
        return False
    trx = rdb.pipeline()
    trx.delete(key)
    trx.hset(key, mapping=record)
    trx.execute()
    if fire_events:
        publish_event(rdb, EVENT_CHANGED, {
            "key": key,
            "module_id": env("MODULE_ID"),
            "module_uuid": env("MODULE_UUID"),
            "node_id": env("NODE_ID"),
            "host": host,
            "port": port,
            "url": record["url"],
        })
    return True


def unpublish_record(rdb=None, fire_events=True):
    rdb = rdb or _agent().redis_connect(privileged=True)
    key = service_key()
    if rdb.delete(key) and fire_events:
        publish_event(rdb, EVENT_CHANGED, {
            "key": key,
            "module_id": env("MODULE_ID"),
            "module_uuid": env("MODULE_UUID"),
            "node_id": env("NODE_ID"),
            "removed": True,
        })


# ---------------------------------------------------------------------------
# Minimal NATS client (text protocol)
# ---------------------------------------------------------------------------

class NatsError(Exception):
    pass


class NoResponders(NatsError):
    pass


class JetStreamError(NatsError):
    def __init__(self, code, err_code, description):
        super().__init__(f"{description} (code {code}, err_code {err_code})")
        self.code = code
        self.err_code = err_code
        self.description = description


class Msg:
    def __init__(self, subject, reply, data, status=""):
        self.subject = subject
        self.reply = reply
        self.data = data
        self.status = status

    def json(self):
        return json.loads(self.data or b"{}")


class NatsClient:
    """Just enough of the NATS protocol for request/reply and publish"""

    def __init__(self, host, port, user, password, timeout=5.0, name="ns8-nats-agent"):
        self.timeout = timeout
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        self.fp = self.sock.makefile("rb")
        line = self._readline()
        if not line.startswith(b"INFO "):
            raise NatsError("unexpected server greeting")
        self.info = json.loads(line[5:])
        connect = {"verbose": False, "pedantic": False, "user": user, "pass": password,
                   "name": name, "lang": "python", "version": "1.0", "protocol": 1,
                   "headers": True, "no_responders": True}
        self._send(b"CONNECT " + json.dumps(connect).encode() + b"\r\nPING\r\n")
        self._wait_pong()
        self.sid = 0

    def close(self):
        try:
            self.fp.close()
            self.sock.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _send(self, data):
        self.sock.sendall(data)

    def _readline(self):
        line = self.fp.readline()
        if not line:
            raise NatsError("connection closed by the server")
        return line.rstrip(b"\r\n")

    def _error(self, line):
        return NatsError(line[4:].decode(errors="replace").strip(" '"))

    def _wait_pong(self):
        while True:
            line = self._readline()
            if line == b"PONG":
                return
            if line == b"PING":
                self._send(b"PONG\r\n")
            elif line.startswith(b"-ERR"):
                raise self._error(line)
            elif line.startswith((b"MSG ", b"HMSG ")):
                self._read_msg(line)

    def _read_msg(self, line):
        parts = line.decode().split()
        if parts[0] == "MSG":
            subject, sid = parts[1], parts[2]
            reply = parts[3] if len(parts) == 5 else ""
            size = int(parts[-1])
            hsize = 0
        else:
            subject, sid = parts[1], parts[2]
            reply = parts[3] if len(parts) == 6 else ""
            hsize, size = int(parts[-2]), int(parts[-1])
        payload = self.fp.read(size + 2)[:size]
        status = ""
        if hsize:
            header = payload[:hsize].decode(errors="replace")
            first = header.split("\r\n", 1)[0].split()
            status = first[1] if len(first) > 1 else ""
            payload = payload[hsize:]
        return sid, Msg(subject, reply, payload, status)

    def publish(self, subject, data=b"", reply=""):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        head = f"PUB {subject} {reply} {len(data)}" if reply else f"PUB {subject} {len(data)}"
        self._send(head.encode() + b"\r\n" + data + b"\r\n")

    def flush(self):
        """Round trip: raises the errors of the previous commands"""
        self._send(b"PING\r\n")
        self._wait_pong()

    def request(self, subject, data=b"", timeout=None):
        self.sid += 1
        sid = str(self.sid)
        inbox = "_INBOX." + secrets.token_hex(11)
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self._send(f"SUB {inbox} {sid}\r\nUNSUB {sid} 1\r\n".encode())
        self.publish(subject, data, inbox)
        deadline = time.time() + (timeout or self.timeout)
        try:
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise NatsError(f"request to {subject} timed out")
                self.sock.settimeout(remaining)
                try:
                    line = self._readline()
                except socket.timeout:
                    raise NatsError(f"request to {subject} timed out")
                if line == b"PING":
                    self._send(b"PONG\r\n")
                elif line.startswith(b"-ERR"):
                    raise self._error(line)
                elif line.startswith((b"MSG ", b"HMSG ")):
                    msid, msg = self._read_msg(line)
                    if msid != sid:
                        continue
                    if msg.status == "503":
                        raise NoResponders(f"no responders on {subject}")
                    return msg
        finally:
            self.sock.settimeout(self.timeout)


def admin_client(timeout=5.0):
    return NatsClient("127.0.0.1", ports()["client"], ADMIN_USER,
                      read_secrets().get("NATS_ADMIN_PASSWORD", ""), timeout=timeout)


def js_api(client, subject, payload=None):
    resp = client.request(subject, payload if payload is not None else b"").json()
    if resp.get("error"):
        err = resp["error"]
        raise JetStreamError(err.get("code"), err.get("err_code"), err.get("description", ""))
    return resp


JS_ERR_STREAM_NOT_FOUND = 10059
JS_ERR_SUBJECTS_OVERLAP = 10065


def stream_info(client, name):
    try:
        return js_api(client, f"$JS.API.STREAM.INFO.{name}")
    except JetStreamError as ex:
        if ex.err_code == JS_ERR_STREAM_NOT_FOUND:
            return None
        raise


def hours_to_ns(hours):
    return int(hours) * 3600 * 10**9


def stream_summary(config):
    """Contract view of a stream configuration"""
    max_bytes = int(config.get("max_bytes", -1))
    return {
        "name": config["name"],
        "subjects": list(config.get("subjects") or []),
        "max_age_hours": int(config.get("max_age", 0)) // (3600 * 10**9),
        "max_bytes": max_bytes if max_bytes > 0 else 0,
    }


def ensure_stream(client, name, subjects=None, max_age_hours=None, max_bytes=None, update=True):
    """Create the stream or, with update, align its subjects and limits.
    Returns the stream configuration of the server."""
    info = stream_info(client, name)
    if info is None:
        if not subjects:
            raise JetStreamError(404, JS_ERR_STREAM_NOT_FOUND, "stream not found")
        config = {
            "name": name,
            "subjects": list(subjects),
            "retention": "limits",
            "storage": "file",
            "discard": "old",
            "num_replicas": 1,
            "max_consumers": -1,
            "max_msgs": -1,
            "max_msgs_per_subject": -1,
            "max_msg_size": -1,
            "max_bytes": int(max_bytes) if max_bytes else -1,
            "max_age": hours_to_ns(max_age_hours or stream_max_age_hours()),
            "duplicate_window": 120 * 10**9,
        }
        return js_api(client, f"$JS.API.STREAM.CREATE.{name}", config)["config"]
    config = dict(info["config"])
    if not update:
        return config
    wanted = dict(config)
    if subjects:
        wanted["subjects"] = list(subjects)
    if max_age_hours:
        wanted["max_age"] = hours_to_ns(max_age_hours)
        # The duplicate window cannot exceed the maximum age
        if int(wanted.get("duplicate_window", 0)) > wanted["max_age"]:
            wanted["duplicate_window"] = wanted["max_age"]
    if max_bytes is not None:
        wanted["max_bytes"] = int(max_bytes) if max_bytes else -1
    if wanted == config:
        return config
    return js_api(client, f"$JS.API.STREAM.UPDATE.{name}", wanted)["config"]


def list_streams(client):
    """Configurations of every stream of the server"""
    result = []
    offset = 0
    while True:
        resp = js_api(client, "$JS.API.STREAM.LIST", {"offset": offset})
        streams = resp.get("streams") or []
        result += [s["config"] for s in streams]
        offset += len(streams)
        if not streams or offset >= int(resp.get("total", 0)):
            return result


def clean_stream_config(config):
    """Drop the fields the server sets itself from a saved configuration"""
    config = {k: v for k, v in config.items() if k not in ("sealed",)}
    meta = {k: v for k, v in (config.get("metadata") or {}).items() if not k.startswith("_nats.")}
    if meta:
        config["metadata"] = meta
    else:
        config.pop("metadata", None)
    return config


RESTORE_MARKER = ".restore-streams"


def ensure_known_streams(include_backup=False, logger=log):
    """Create the missing streams recorded for clients (state/clients.json)
    and, with include_backup (first start after a restore), the ones saved
    by the backup. Existing streams are not changed."""
    data = read_clients()
    wanted = {}
    if include_backup:
        try:
            with open(state_path(STREAMS_BACKUP_FILE)) as fp:
                for config in json.load(fp).get("streams", []):
                    wanted[config["name"]] = config
        except FileNotFoundError:
            pass
        except Exception as ex:
            warning(f"Cannot read {STREAMS_BACKUP_FILE}: {ex}")
    for name, rec in data["streams"].items():
        wanted.setdefault(name, {"name": name, "subjects": rec.get("subjects", []),
                                 "max_age": hours_to_ns(rec.get("max_age_hours") or stream_max_age_hours()),
                                 "max_bytes": int(rec.get("max_bytes") or 0) or -1})
    if not wanted:
        return 0
    created = 0
    with admin_client() as client:
        for name, config in wanted.items():
            try:
                if stream_info(client, name) is not None:
                    continue
                config = clean_stream_config(config)
                js_api(client, f"$JS.API.STREAM.CREATE.{name}", config)
                created += 1
                logger(f"Stream {name} created")
            except Exception as ex:
                warning(f"Cannot create the stream {name}: {ex}")
    return created


# ---------------------------------------------------------------------------
# Actions helpers
# ---------------------------------------------------------------------------

def validation_error(field, value, error, exit_code=3):
    agent = _agent()
    agent.set_status("validation-failed")
    json.dump([{"field": field, "parameter": field, "value": value, "error": error}], fp=sys.stdout)
    sys.exit(exit_code)


def caller_module():
    """Module ID of the caller, "" for administrators"""
    user = env("AGENT_TASK_USER")
    return user.removeprefix("module/") if user.startswith("module/") else ""


def resolve_client_id(data):
    caller = caller_module()
    requested = (data.get("client_id") or "").strip()
    if caller:
        if requested and requested != caller:
            validation_error("client_id", requested, "client_id_mismatch")
        return caller
    if not requested:
        validation_error("client_id", "", "required")
    if not CLIENT_ID_RE.match(requested) or requested in RESERVED_USERS:
        validation_error("client_id", requested, "invalid")
    return requested


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def oidc_providers(rdb=None):
    """ns8-idp instances: [{module_id, ui_name, host, issuer_url_prefix}]"""
    rdb = rdb or _agent().redis_connect(use_replica=True)
    result = []
    for rec in _agent().list_service_providers(rdb, "oidc", "http"):
        if not rec.get("module_id"):
            continue
        result.append({
            "module_id": rec["module_id"],
            "ui_name": rec.get("ui_name") or "",
            "host": rec.get("host", ""),
            "issuer_url_prefix": rec.get("issuer_url_prefix", ""),
        })
    return sorted(result, key=lambda r: r["module_id"])


def user_domains(rdb=None):
    rdb = rdb or _agent().redis_connect(use_replica=True)
    names = set()
    for key in rdb.scan_iter("cluster/user_domain/ldap/*/conf"):
        parts = key.split("/")
        if len(parts) == 5:
            names.add(parts[3])
    return sorted(names)


def register_idp_client(provider, domain, host):
    """Register the dashboard OIDC client on an ns8-idp instance.
    Returns the register-client output (client secret included)."""
    import agent.tasks
    ret = agent.tasks.run(agent_id=f"module/{provider}", action="register-client", data={
        "domain": domain,
        "redirect_uris": [f"https://{host}/oauth2/callback"],
        "post_logout_redirect_uris": [f"https://{host}/"],
    }, extra={"isNotificationHidden": True})
    if ret["exit_code"] != 0:
        return None
    return ret["output"]
