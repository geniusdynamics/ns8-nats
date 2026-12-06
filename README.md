# ns8-nats

[NATS](https://nats.io/) messaging server with
[JetStream](https://docs.nats.io/nats-concepts/jetstream) persistence for
other NethServer 8 modules. The first consumer is
[ns8-kumomta](https://github.com/geniusdynamics/ns8-kumomta), which
publishes its delivery events in real time ("nimble" event mode); an
ns8-kafka bridge can forward them to Kafka.

- One NATS server per instance (no NATS clustering in this release), with
  JetStream on a named volume.
- Consumer modules get their own NATS user from a guarded action
  (`grant-client`): bcrypt password, subject permissions, and a JetStream
  stream created for them. Passwords never go through the cluster Redis.
- Optional [NUI](https://natsnui.app/) web dashboard behind an OpenID
  Connect login (oauth2-proxy), with an
  [ns8-idp](https://github.com/NethServer/ns8-idp) instance or any OIDC
  provider. Off by default.

## Install

    add-module ghcr.io/geniusdynamics/nats:latest 1

Output example:

    {"module_id": "nats1", "image_name": "nats", "image_url": "ghcr.io/geniusdynamics/nats:latest"}

## Configure

The server starts at the first `configure-module`. Every field is
optional, so an empty object is enough:

```bash
api-cli run configure-module --agent module/nats1 --data '{}'
```

| Field | Description |
|---|---|
| `stream_max_age_hours` | default retention of the streams created for clients that do not choose one; default 168 (7 days) |
| `dashboard` | `true` runs the NUI dashboard behind oauth2-proxy; default `false` |
| `ui_host` | with the dashboard: its host name (Traefik route) |
| `lets_encrypt`, `http2https` | with the dashboard: Let's Encrypt certificate, HTTP to HTTPS redirection (default `true`) |
| `oidc_provider` | with the dashboard: module ID of an ns8-idp instance, or `manual` |
| `oidc_domain` | with an ns8-idp provider: the user domain whose realm holds the dashboard client |
| `oidc_issuer`, `oidc_client_id`, `oidc_client_secret` | with `manual`: the OIDC client. The secret is write-only: empty keeps the stored one |
| `oidc_allowed_groups` | optional list: only members of these groups (`groups` claim) can log in |

Dashboard with ns8-idp (the module binds the user domain and registers
its client with `register-client`; nothing to do on the provider):

```bash
api-cli run configure-module --agent module/nats1 --data '{
  "dashboard": true, "ui_host": "nats.example.org", "lets_encrypt": true,
  "oidc_provider": "idp1", "oidc_domain": "dp.example.org"}'
```

Dashboard with another provider (ns8-keycloak, goauthentik, zitadel, ...):
create a confidential client with the redirect URI
`https://<ui_host>/oauth2/callback`, then:

```bash
api-cli run configure-module --agent module/nats1 --data '{
  "dashboard": true, "ui_host": "nats.example.org",
  "oidc_provider": "manual", "oidc_issuer": "https://sso.example.org/realms/main",
  "oidc_client_id": "nats1", "oidc_client_secret": "...",
  "oidc_allowed_groups": ["nats-admins"]}'
```

The dashboard has full access to NATS (it connects as the module user
`ns8dashboard`): restrict it with `oidc_allowed_groups` when the provider
serves other users. It is never exposed without the login.

## Actions

| Action | Who | Description |
|---|---|---|
| `configure-module` | admin | settings above |
| `get-configuration` | reader | settings (no secrets), client endpoint, ns8-idp instances, user domains |
| `get-server-status` | reader | running state, version, connections, JetStream figures, streams |
| `list-clients` | reader | client IDs, permissions, streams and their owner (no secrets) |
| `grant-client` | `natsclient` role, admin | create or update a client user, rotate its password |
| `revoke-client` | `natsclient` role, admin | delete a client user |

## Architecture

```
            cluster VPN (trusted zone)                 node loopback
                     |                                      |
  kumomta1 --------> | :TCP_PORTS[0] -----+       Traefik --+--> :TCP_PORTS[2]
  kafka1 (bridge) -> |                    |                 |        |
                     |              +-----v------- pod "nats" -------v--------+
                     |              | nats-server :4222   oauth2-proxy :4180  |
                     |              |  JetStream          |                   |
                     |              |  (nats-data)        v                   |
  module actions ------------------> :8222 monitor    NUI :31311 (nui-db)     |
  (loopback :TCP_PORTS[1])          +----------------------------------------+
```

- **Pod**: `nats.service` creates the pod and publishes its ports;
  `nats-server.service`, `nui.service` and `oauth2-proxy.service` run in
  it. The client port is published on the node cluster VPN address and on
  loopback only; the cluster VPN is in the trusted firewall zone, so no
  port is opened on the public interface. The monitoring port (8222) and
  the dashboard port are published on loopback only.
- **Users**: `state/nats/nats.json` (0600) is rendered at every start and
  after every grant or revocation, then loaded with SIGHUP, so clients
  stay connected. It holds the bcrypt hashes of the module users
  (`ns8admin`, `ns8dashboard`) and of the clients, with their subject
  permissions. All users are in the default account, where JetStream is
  on.
- **Streams**: the module creates and updates streams through the
  JetStream API as `ns8admin`, with a minimal client of the NATS text
  protocol (`imageroot/pypkg/nats_ns8.py`), so no extra package is
  needed on the node.
- **Service record**: `module/<id>/srv/tcp/nats` (no secrets):

  | Field | Example |
  |---|---|
  | `host` | `10.5.4.1` (cluster VPN address of the node) |
  | `port` | `20004` |
  | `url` | `nats://10.5.4.1:20004` |
  | `jetstream` | `1` |
  | `tls` | `0` |
  | `module_id`, `node_id`, `version` | `nats1`, `1`, `2.15.3` |

  When the record changes (first configuration, new VPN address) or is
  removed (module removal), the module fires `service-nats-changed` with
  `{key, module_id, module_uuid, node_id, host, port, url}` (or
  `"removed": true`).

## Client contract

A consumer module declares the role in its image:

    org.nethserver.authorizations=nats@any:natsclient

### Discovery

```python
import agent
rdb = agent.redis_connect(use_replica=True)
providers = agent.list_service_providers(rdb, "nats", "tcp")
# [{"host": "10.5.4.1", "port": "20004", "url": "nats://10.5.4.1:20004",
#   "jetstream": "1", "tls": "0", "module_id": "nats1", ...}]
```

Handle `service-nats-changed` (the event payload has `module_id`) to
reconnect, and grant again if needed, when the record moves.

### grant-client

The client ID is the calling module ID (`AGENT_TASK_USER`); an explicit
`client_id` is accepted only from administrators. Every call rotates the
password: the old one stops working at once. The password exists only in
the action output.

```python
import agent, agent.tasks
ret = agent.tasks.run(agent_id="module/nats1", action="grant-client", data={
    "publish": ["kumomta.kumomta1.>"],
    "stream": {"name": "KUMOMTA_KUMOMTA1", "subjects": ["kumomta.kumomta1.>"],
               "max_age_hours": 168, "max_bytes": 0},
}, extra={"isNotificationHidden": True})
agent.assert_exp(ret["exit_code"] == 0)
grant = ret["output"]
```

Input (every field optional):

| Field | Description |
|---|---|
| `publish` | subjects the client may publish to. Default: the stream subjects when a stream is given (and `consumer` is false), else none |
| `subscribe` | subjects the client may subscribe to |
| `stream` | `{name, subjects, max_age_hours, max_bytes}`: the stream is created, or its subjects and limits updated. `max_age_hours` defaults to the module setting, `max_bytes` 0 means no limit. Without `subjects` the stream must exist and is used as it is |
| `consumer` | `true`: also allow creating, reading and acking durable consumers of the stream (bridges) |

Subjects are dot-separated tokens of letters, digits, `-` and `_`; `*`
and a final `>` are wildcards. The first token must be a literal that
does not start with `$` or `_`: a client can never ask for the JetStream
API, the system subjects or other clients' inboxes.

The module adds:

- subscribe `_INBOX.>`: replies to requests and JetStream publish acks;
- with a stream: publish `$JS.API.INFO` and `$JS.API.STREAM.INFO.<stream>`;
- with `consumer: true`: publish `$JS.API.STREAM.NAMES`,
  `$JS.API.CONSUMER.{CREATE,DURABLE.CREATE,INFO,DELETE,MSG.NEXT,LIST,NAMES}`
  on that stream, `$JS.ACK.<stream>.>` and `$JS.FC.<stream>.>`.

A stream belongs to the first client that created it. Another client
naming it (a consumer bridge) cannot change its subjects or limits: it
only gets the permissions on it. Example of the ns8-kafka bridge:

```json
{"stream": {"name": "KUMOMTA_KUMOMTA1"}, "consumer": true}
```

Output:

```json
{
  "client_id": "kumomta1",
  "username": "kumomta1",
  "password": "64 hexadecimal characters",
  "servers": ["nats://10.5.4.1:20004"],
  "jetstream": true,
  "tls": false,
  "publish": ["kumomta.kumomta1.>", "$JS.API.INFO", "$JS.API.STREAM.INFO.KUMOMTA_KUMOMTA1"],
  "subscribe": ["_INBOX.>"],
  "stream": {"name": "KUMOMTA_KUMOMTA1", "subjects": ["kumomta.kumomta1.>"],
             "max_age_hours": 168, "max_bytes": 0},
  "consumer": false
}
```

`publish` and `subscribe` are the effective allow lists; `stream` is
`null` without a stream. Store the password in a 0600 file of the client
module, never in its environment.

### revoke-client and module removal

`revoke-client` (same input rules) deletes the user and closes its
connections. The provider also revokes the client when its module is
removed (`module-removed` event). Streams and their messages are kept
until they expire, because another client may still read them.

### KumoMTA example

KumoMTA authenticates with user and password and publishes with
`await_ack` (`kumo.nats`), so its stream must capture its subjects: it
calls `grant-client` with the `publish` and `stream` input shown above,
connects to `servers` with `username` and the password (kept in a 0600
file) and waits for the JetStream ack of every record.

Subjects are `kumomta.<module_id>.<record type lowercase>` and the stream
`KUMOMTA_<MODULE_ID uppercase>` (see the ns8-kumomta documentation).

### Inbox caveat

All clients share the `_INBOX.>` subscribe permission, as KumoMTA cannot
set a custom inbox prefix. A client could therefore read replies meant for
another client. Grant `natsclient` only to trusted modules of the cluster.

## Backup and restore

Backed up (`imageroot/etc/state-include.conf`):

- `state/secrets.env` (0600): passwords of the module users, dashboard
  cookie secret, OIDC client secret;
- `state/clients.json` (0600): client users (bcrypt hashes only), their
  permissions, the streams created for them;
- `state/jetstream-streams.json`: configuration of every stream, written
  before each backup by `module-dump-state`.

**JetStream messages are not backed up.** The streams are short-lived
delivery buffers (7 days by default); their consumers, like the Kafka
bridge, keep the durable copy. A file copy of a live JetStream store is
not consistent, and restoring old messages would deliver them a second
time. The NUI database holds only dashboard preferences.

A restored instance starts with the same client users and passwords (the
clients keep working without a new grant) and recreates its streams,
empty, at the first start. A cloned instance gets everything, messages
included, because the core copies the volumes with the source stopped.
After a restore or a clone the dashboard is off, because its host name
may still be served by the original instance and Let's Encrypt must not
be requested before the DNS moves: turn it on again from Settings, the
other dashboard settings are kept.

## Uninstall

    remove-module --no-preserve nats1

## Security

- Secrets are only in 0600 files under `state/`; NATS gets bcrypt hashes.
  No secret goes to the module environment, the cluster Redis, argv or
  logs. Reader actions return no secret (only `oidc_client_secret_set`).
- `grant-client` is the only place where a client password appears. As
  for every NS8 action, the core keeps the task output for a while.
- No TLS on the client port: traffic stays on the cluster VPN (WireGuard)
  or on loopback.

## Debug

```bash
runagent -m nats1 systemctl --user status nats.service nats-server.service
runagent -m nats1 journalctl --user -u nats-server.service
# Monitoring endpoint (loopback): /varz /connz /jsz /healthz
runagent -m nats1 sh -c 'curl -s http://127.0.0.1:$(echo $TCP_PORTS | cut -d, -f2)/varz'
api-cli run module/nats1/get-server-status
```

## Testing

Robot Framework tests in `tests/`, run by the "Test module on QEMU"
workflow after each image build, or by hand:

    ./test-module.sh <NODE_ADDR> ghcr.io/geniusdynamics/nats:latest

## UI translation

Only `ui/public/i18n/en/translation.json` is edited here; other languages
come from Weblate.
