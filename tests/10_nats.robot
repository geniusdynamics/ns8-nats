*** Settings ***
Documentation    Install, configure, client credentials with a JetStream stream,
...              publish with acks, consumer bridge, revocation, backup dump, removal.
Library    SSHLibrary
Library    String
Resource    nats.resource

*** Variables ***
${module_id}    ${EMPTY}
${PUBLISHER}    /root/nats-grant-robot.json
${BRIDGE}       /root/nats-grant-bridge.json

*** Test Cases ***
Install nats
    ${mid} =    Install NATS
    Set Suite Variable    ${module_id}    ${mid}
    Copy Probe

Grant is refused before configuration
    Action Should Fail    ${module_id}    grant-client    {"client_id": "robot"}

Configure with defaults
    Run Action    ${module_id}    configure-module    {}
    ${config} =    Run Action    ${module_id}    get-configuration
    Should Be True    ${config}[configured]
    Should Be Equal As Integers    ${config}[stream_max_age_hours]    168
    Should Not Be True    ${config}[dashboard]
    Should Not Be True    ${config}[oidc_client_secret_set]
    Should Start With    ${config}[url]    nats://

Dashboard needs a host name and a login provider
    Action Should Fail    ${module_id}    configure-module    {"dashboard": true}
    Action Should Fail    ${module_id}    configure-module    {"dashboard": true, "ui_host": "nats.ns8-ci.test"}
    Action Should Fail    ${module_id}    configure-module    {"dashboard": true, "ui_host": "nats.ns8-ci.test", "oidc_provider": "idp9"}

Service record is published without secrets
    ${output} =    Execute Command    redis-cli hgetall module/${module_id}/srv/tcp/nats
    Should Contain    ${output}    jetstream
    Should Contain    ${output}    nats://
    Should Not Contain    ${output}    password

Status reports a running server with JetStream
    ${status} =    Run Action    ${module_id}    get-server-status
    Should Be True    ${status}[running]
    Should Be True    ${status}[jetstream][enabled]
    Should Be Equal    ${status}[dashboard_url]    ${EMPTY}

Client port listens only on the VPN address and loopback
    ${config} =    Run Action    ${module_id}    get-configuration
    # Local address column only: the peer column is always 0.0.0.0:*
    ${output} =    Execute Command    ss -Htln 'sport = :${config}[port]' | awk '{print $4}' | sort -u
    @{addresses} =    Split To Lines    ${output}
    Should Contain    ${addresses}    127.0.0.1:${config}[port]
    Should Contain    ${addresses}    ${config}[host]:${config}[port]
    Length Should Be    ${addresses}    2

Invalid subjects are refused
    Action Should Fail    ${module_id}    grant-client    {"client_id": "robot", "publish": [">"]}
    Action Should Fail    ${module_id}    grant-client    {"client_id": "robot", "publish": ["$JS.API.>"]}
    Action Should Fail    ${module_id}    grant-client    {"client_id": "robot", "subscribe": ["_INBOX.>"]}
    Action Should Fail    ${module_id}    grant-client    {"client_id": "bridge", "consumer": true}

Grant a publisher with a stream
    ${grant} =    Grant Client    ${module_id}    {"client_id": "robot", "publish": ["robot.events.>"], "stream": {"name": "ROBOT", "subjects": ["robot.events.>"], "max_age_hours": 1, "max_bytes": 0}}    ${PUBLISHER}
    Should Be Equal    ${grant}[username]    robot
    Should Be Equal As Integers    ${grant}[password_length]    64
    Should Be True    ${grant}[jetstream]
    Should Not Be True    ${grant}[tls]
    Should Be Equal    ${grant}[stream][name]    ROBOT
    Should Be Equal As Integers    ${grant}[stream][max_age_hours]    1
    Should Contain    ${grant}[subscribe]    _INBOX.>
    Should Contain    ${grant}[publish]    robot.events.>
    ${clients} =    Run Action    ${module_id}    list-clients
    Should Be Equal    ${clients}[clients][0][client_id]    robot
    Should Be Equal    ${clients}[streams][0][owner]    robot
    Should Not Contain    ${clients}    password

Publisher gets JetStream acks
    ${result} =    Probe    ${module_id}    ${PUBLISHER}    publish    robot.events.test    20
    Should Be True    ${result}[ok]    ${result}
    Should Be Equal    ${result}[stream]    ROBOT
    ${stream} =    Stream Status    ${module_id}    ROBOT
    Should Be Equal As Integers    ${stream}[messages]    20

Publisher cannot leave its subjects
    ${result} =    Probe    ${module_id}    ${PUBLISHER}    denied    other.subject
    Should Be True    ${result}[ok]    ${result}
    ${result} =    Probe    ${module_id}    ${PUBLISHER}    denied    $JS.API.STREAM.DELETE.ROBOT
    Should Be True    ${result}[ok]    ${result}

A consumer bridge reads the stream of the publisher
    ${grant} =    Grant Client    ${module_id}    {"client_id": "bridge", "stream": {"name": "ROBOT"}, "consumer": true}    ${BRIDGE}
    Should Be Equal    ${grant}[stream][name]    ROBOT
    Should Be Equal    ${grant}[publish][0]    $JS.API.INFO
    ${result} =    Probe    ${module_id}    ${BRIDGE}    consume    robot.events.>    20
    Should Be True    ${result}[ok]    ${result}
    ${result} =    Probe    ${module_id}    ${BRIDGE}    denied    robot.events.test
    Should Be True    ${result}[ok]    ${result}
    # The stream of the publisher is not changed by the bridge grant
    ${stream} =    Stream Status    ${module_id}    ROBOT
    Should Be Equal    ${stream}[owner]    robot
    Should Be Equal As Integers    ${stream}[max_age_hours]    1

Passwords are not stored in clear
    FOR    ${file}    IN    ${PUBLISHER}    ${BRIDGE}
        ${rc} =    Execute Command    python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["password"])' ${file} > /root/nats-pw && grep -rqsF -f /root/nats-pw /home/${module_id}/.config/state /home/${module_id}/.local/share/containers/storage/volumes
        ...    return_rc=True  return_stdout=False
        Should Not Be Equal As Integers    ${rc}  0
    END
    Execute Command    rm -f /root/nats-pw

Secret files are private
    ${output} =    Execute Command    stat -c '%a %n' /home/${module_id}/.config/state/secrets.env /home/${module_id}/.config/state/clients.json /home/${module_id}/.config/state/nats/nats.json
    # The pattern must match the whole line
    ${modes} =    Get Lines Matching Regexp    ${output}    600 .*
    ${count} =    Get Line Count    ${modes}
    Should Be Equal As Integers    ${count}    3

Backup dump saves the stream definitions
    ${rc} =    Execute Command    runagent -m ${module_id} module-dump-state
    ...    return_rc=True  return_stdout=False
    Should Be Equal As Integers    ${rc}  0
    ${output} =    Execute Command    cat /home/${module_id}/.config/state/jetstream-streams.json
    Should Contain    ${output}    "ROBOT"

Messages survive a restart
    Execute Command    runagent -m ${module_id} systemctl --user restart nats.service nats-server.service
    ${result} =    Probe    ${module_id}    ${PUBLISHER}    publish    robot.events.test    1
    Should Be True    ${result}[ok]    ${result}
    Should Be Equal As Integers    ${result}[first_seq]    21

Revoke client credentials
    ${result} =    Run Action    ${module_id}    revoke-client    {"client_id": "robot"}
    Should Be True    ${result}[revoked]
    ${result} =    Probe    ${module_id}    ${PUBLISHER}    ping
    Should Not Be True    ${result}[ok]
    Should Contain    ${result}[error]    Authorization Violation
    ${result} =    Probe    ${module_id}    ${BRIDGE}    ping
    Should Be True    ${result}[ok]    ${result}
    ${result} =    Run Action    ${module_id}    revoke-client    {"client_id": "robot"}
    Should Not Be True    ${result}[revoked]

Remove nats
    ${rc} =    Execute Command    remove-module --no-preserve ${module_id}
    ...    return_rc=True  return_stdout=False
    Should Be Equal As Integers    ${rc}  0
    ${output} =    Execute Command    redis-cli exists module/${module_id}/srv/tcp/nats
    Should Be Equal As Strings    ${output}    0
    Execute Command    rm -f ${PUBLISHER} ${BRIDGE}
