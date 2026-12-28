# The config file of the gate

The {term}`gate` reads one TOML file at start: `python -m reststroke.gate gate.toml`. This page gives each key of the file, whether it is required, its default and its rule.

A missing key, a bad value or an unknown name stops the gate at start, with `gate not started: <error>`. So does a file that cannot be read or is not valid TOML. The error names the key or the file, and never shows a key or a secret.

## An example

A gate behind a reverse proxy at `gate.example`, with one {term}`tool server` and the {term}`sign-in mode`:

```toml
reststroke_url = "https://app.example/reststroke/"
reststroke_key_file = "/run/secrets/gate_key"
handle_secret_file = "/run/secrets/handle_secret"
time_limit = 5.0
host = "127.0.0.1"
port = 8100
allowed_hosts = ["gate.example"]

[servers.docs]
url = "http://127.0.0.1:9001/mcp"
key_file = "/run/secrets/docs_key"
mcp_revision = "2025-11-25"
tool_time_limit = 60

[sign_in]
issuer = "https://idp.example/realms/a"
jwks_url = "https://idp.example/realms/a/protocol/openid-connect/certs"
audience = "reststroke-gate"
resource_url = "https://gate.example/mcp"
requester_claim = "email"
client_ids = ["agent-program"]
scopes = ["openid"]

[logging]
version = 1

[logging.handlers.file]
class = "logging.FileHandler"
filename = "/var/log/reststroke-gate.log"

[logging.root]
handlers = ["file"]
level = "INFO"
```

Without the table `[sign_in]`, the gate runs in {term}`key mode`.

## The top level

These keys are at the top of the file. Here and in each table, a key that holds a text needs a non-empty text.

| Key | Required | Default | Rule |
| --- | --- | --- | --- |
| `reststroke_url` | Yes | | The address of the prefix where the host includes `reststroke.urls`, for example `http://127.0.0.1:8000/reststroke/` |
| `reststroke_key_file` | Yes | | The file of the {term}`gate key`, which the gate sends to reststroke in each request ([The key files](#the-key-files)) |
| `handle_secret_file` | Yes | | The file of the {term}`handle secret` ([The handle secret file](#the-handle-secret-file)) |
| `time_limit` | No | `5.0` | The limit in seconds of each request of the gate to reststroke, not to a tool server ([The time limits](#the-time-limits)) |
| `host` | No | `"127.0.0.1"` | The address that the gate listens on |
| `port` | No | `8100` | The port that the gate listens on: an integer from 0 to 65535 |
| `allowed_hosts` | No | `[]` | A list of the host names that an {term}`agent` or a proxy may put in the Host header ([`allowed_hosts`](#allowed_hosts)) |
| `servers` | Yes | | One table `[servers.<name>]` for each {term}`tool server`, at least one ([The tool servers](#the-tool-servers)) |
| `sign_in` | No | none: key mode | The table of the sign-in mode ([The sign-in mode](#the-sign-in-mode)) |
| `logging` | No | none: the start setup ([The logging setup](#the-logging-setup)) | The logging setup of the host ([The logging setup](#the-logging-setup)) |

The start line names the address and the mode, for example `gate starting on http://127.0.0.1:8100/mcp in key mode`. With a table `[sign_in]`, it ends with `in sign-in mode`.

### The key files

`reststroke_key_file` and the `key_file` of each tool server follow one rule. A relative path in these keys and in `handle_secret_file` is relative to the folder of the config file. The key is the content of the file without its final newline (LF or CRLF).

The gate stops at start when a key file:

- cannot be read, is empty or is not valid UTF-8;
- holds a character outside visible ASCII (`!` to `~`).

The error names the file and never shows the key. So no call goes to a tool without its key, and no request goes to reststroke without the key of the gate.

The gate reads the key files at start only, so a new key needs a restart of the gate.

### The handle secret file

The file holds `rsg1:` and 43 characters of base64url with no padding (32 bytes), with an optional final newline. `python -m reststroke.gate.new_handle_secret <file>` writes it. A gate key is also 43 characters of base64url, and reststroke keeps its hash, so it must not seal {term}`handles <handle>`.

The prefix makes a gate key copied into the file fail.

The gate stops at start when the file:

- cannot be read, is empty or is not UTF-8;
- has no prefix, or not 43 characters of the base64url alphabet after it;
- has a last character that sets the unused bits.

The error names the file and never shows the secret. The gate has one secret: when it changes, each handle that the old secret sealed stops working.

### The time limits

`time_limit` and `tool_time_limit` are numbers of seconds: a finite number above 0, with no ceiling. `nan`, `inf`, 0, a negative number, a boolean, a text and an integer too large for a float stop the gate at start.

`time_limit` is the only limit of a request of the gate to reststroke. At its end, what the agent gets depends on the request:

- The {term}`arrival`, or the {term}`forward` that follows it at once: a refusal with `no_answer`.
- The later answer or the forward at the {term}`come back`: `pending` again with the same handle, or `call_expired` once the deadline has passed ([The come back](gate-behaviour.md#the-come-back)).
- The check of the key, in key mode: HTTP 503 with `no_answer`, as for any other failure of that check.

A report of the tools that runs out leaves the tools of that server out of the list. A report of an {term}`outcome` that runs out is only logged.

### `allowed_hosts`

The gate checks the Host header of each request, and answers HTTP 421 to a host that is not allowed. So a web page in a browser cannot reach it by DNS rebinding.

The gate always allows 127.0.0.1, `localhost`, `::1` and the local address of the connection. Set `allowed_hosts` when the gate listens on another address than 127.0.0.1, or runs behind a proxy.

Each entry is a host name without the port, for example `"gate"` for agents that call `http://gate:8100/mcp`. An IPv6 address goes without brackets (`fd00::1`).

The check reads each entry as a pattern. So an entry has no `*`, `?`, `[` or space, and it is not empty and does not start with `:`.

An agent sends no Origin header. The gate answers HTTP 403 to a request whose Origin header is not allowed.

## The tool servers

Each table `[servers.<name>]` is one tool server, with these keys.

| Key | Required | Default | Rule |
| --- | --- | --- | --- |
| `url` | Yes | | The URL of the MCP endpoint of the server ([The `url` of a tool server](#the-url-of-a-tool-server)) |
| `key_file` | Yes | | The file of the {term}`tool key`, which the gate sends as `Authorization: Bearer <key>` in each request to that server ([The key files](#the-key-files)) |
| `mcp_revision` | No | `"2025-11-25"` | The one MCP revision that the gate speaks to that server: `"2025-11-25"` or `"2026-07-28"` ([`mcp_revision`](#mcp_revision)) |
| `tool_time_limit` | No | none: nothing bounds a call | The limit of each operation toward that server ([`tool_time_limit`](#tool_time_limit)) |

The name of the server starts each tool name that the agent sees (`<server>_<tool>`). MCP allows in a tool name only ASCII letters, digits, `_`, `-` and `.`, from 1 to 128 characters. So the name of a server has 1 to 126 characters of these kinds, because the `_` and one character of the tool follow.

Another name stops the gate at start, with a message that names the server and the allowed characters. A full tool name over 128 characters can still reach the agent, because the gate learns the tool names only at the list.

Another key in the table stops the gate too: `config: server 'docs': unknown table or key 'time_limit'`. A `time_limit` typed there would otherwise pass unseen, and it is the limit toward reststroke.

### The `url` of a tool server

The `url` is an absolute `http` or `https` URL with a host, and a valid port if it has one. Else the gate stops at start, with a message that names the server and the key.

It holds no user and no password (`user:password@host`). The HTTP client would send them as `Authorization: Basic` in place of the tool key.

A tool server that checks its key would then refuse each request, and the log would show the password. That error names the server and the key, never the value.

Give the final address, with or without the last `/` as the server serves it. The gate follows no redirect, so that a call cannot go out twice. Put no secret in a URL.

### `mcp_revision`

The one MCP revision that the gate speaks to that tool server, whatever the revision of the agent. It holds for the list and for both paths of a call.

With no key it is `"2025-11-25"`, also for a server that speaks both. Write `"2026-07-28"` for a server that speaks only that revision.

On a 2026-07-28 link, the gate puts the value of each argument that a tool marks with `x-mcp-header` in its HTTP header. It reads the value from the stored call, on both paths. At the {term}`come back` it lists the tools first; a list that fails gives the agent `forward_failed`, and the tool server gets no call.

The gate never changes the revision by itself, and does not try the other one after an error. A server can describe a tool differently in each revision, and the tool then becomes a {term}`tool to review`, so a person decides when. Another value stops the gate at start, with `server 'docs': 'mcp_revision' must be one of "2025-11-25" or "2026-07-28"`.

A tool server that agrees on another revision, an older one such as 2025-06-18 included, is refused: the gate closes the connection. Its tool list is then empty, with one log line for each list.

A call gives the agent `Unknown tool` when the gate does not have the tool in its cache of 300 seconds. When it has it, the call gets `no_answer` if the last list failed, or `forward_failed`, once the gate forwards it, if the last list passed before the server changed its revision. The come back for an accepted call gets `forward_failed` too. The tool server gets no call.

### `tool_time_limit`

The limit in seconds of each operation toward that tool server. An operation is the connect and then a list of its tools, or the connect and then the call.

With no key, nothing bounds the time of a call toward that server. The defaults of FastMCP stay (30 s to connect, 300 s to read), so that a long tool call is not cut.

These 300 s bound each wait for data, not the call. A tool server that sends an event at least once every 300 s keeps the call and its agent waiting with no end. So does one that ends its stream after an event, because the MCP library opens the stream again each time.

Set a `tool_time_limit` for a server that must not hold a call.

At the end of the limit during a forward, the list before the call included, the agent gets `forward_failed`. The gate reports no outcome and does not send the call again, because the call may have run.

:::{dropdown} The operations that the limit bounds, and the edge cases
- A list includes the one that the gate runs to find a called tool.
- At the come back on a 2026-07-28 link, one operation is the connect, the list of all the tool pages, then the call. The call needs that list for an argument marked with `x-mcp-header`.
- At the end of the limit during the list before the call, the call has not run. The gate does not send it either, and the tool server stays closed, as for any failed list.
- When the tool server does not answer the close of the session either, FastMCP waits up to 5 s more (`client_disconnect_timeout`).
- One call of an agent can make several operations, each with its own limit and its own close. FastMCP lists the tools again before it answers `Unknown tool`, and the call follows a list.
- At the end of the limit during a list, the agent gets the FastMCP error `Unknown tool`. It gets `no_answer` when FastMCP still finds the tool in its cache of 300 seconds.
:::

## The sign-in mode

The table `[sign_in]` is optional: without it, the gate works with the {term}`agent key` only. With it, each key is required except `scopes` and `allow_plain_http`, because no safe default exists for an issuer or an audience.

| Key | Required | Default | Rule |
| --- | --- | --- | --- |
| `issuer` | Yes | | The `iss` of the {term}`tokens <token>`, compared as an exact string, so a final `/` counts ([The sign-in URLs](#the-sign-in-urls)) |
| `jwks_url` | Yes | | The URL of the signing keys of the {term}`authorization server`. Its host can differ from that of `issuer`, for a gate in a container |
| `audience` | Yes | | The `aud` that the authorization server gives this gate. Not empty: the token library skips an empty audience, and MCP requires the check |
| `resource_url` | Yes | | The URL of the gate as the {term}`agent programs <agent program>` use it, path included ([`resource_url`](#resource_url)) |
| `requester_claim` | Yes | | The claim whose value is the user name of the {term}`requester` in reststroke, because reststroke finds a person by user name |
| `client_ids` | Yes | | The client IDs of the agent programs that may send tokens: a non-empty list of non-empty texts |
| `scopes` | No | `["openid"]` | The scopes that the gate publishes as `scopes_supported` in its metadata ([`scopes`](#scopes)) |
| `allow_plain_http` | No | `false` | A TOML boolean: `true` lets the sign-in URLs use `http`, on one machine only ([The sign-in URLs](#the-sign-in-urls)) |

A token passes only when its signature, issuer, audience, expiry, `sub`, claim `requester_claim` and client ID all hold. Each other token gets HTTP 401.

The gate reads the client ID from the claim `client_id`, else `azp`. So a token that another app got for the same user does not open the gate.

Choose a `requester_claim` that the user cannot change: see [One person for each value of `requester_claim`](../how-to/sign-in-production.md#one-person-for-each-value-of-requester_claim).

### The sign-in URLs

`issuer`, `jwks_url` and `resource_url` are absolute `http` or `https` URLs with a host and no fragment. RFC 8707 asks this of a resource URI. A port, if any, must be valid.

MCP requires HTTPS for the authorization server, and whoever changes the answer of `jwks_url` on the link can sign a token that the gate accepts. So an `http` URL stops the gate at start, with a message that names the key and `allow_plain_http`.

`allow_plain_http = true` is for a setup on one machine. With it, each `http` URL writes one WARNING at start, so that the setup stays visible in the logs. For `issuer`, the line is `[sign_in] issuer uses plain http: MCP requires HTTPS for the authorization server; use http on one machine only`.

A value other than `true` or `false` stops the gate.

### `resource_url`

The URL ends with `/mcp`, so it has no final slash. The gate gives it as `resource` in its protected resource metadata. A client refuses metadata whose `resource` differs from the URL that it used (RFC 9728).

The gate does not change the value. So a gate that a proxy serves at another path cannot use the sign-in mode.

### `scopes`

The default `["openid"]` is a scope that OpenID Connect servers such as Keycloak accept; another authorization server can need its own scope. A scope token is not empty, and holds only printable ASCII other than space, the double quote and the backslash (RFC 6749, section 3.3).

The list is never empty. RFC 9728 (section 3.2) omits a parameter that has no value. An empty list makes the MCP client SDK ask for the scope `" offline_access"`, with a blank, which the server refuses.

## The logging setup

The table `[logging]` is optional. It is a dictionary of `logging.config.dictConfig`, the form of the `LOGGING` setting of Django: the level, the format and the handlers of each logger.

Without it, the lines of the gate go to standard error at the level INFO, in the default format of `logging.basicConfig`. uvicorn and FastMCP keep their own setup: FastMCP its own handler and format, uvicorn its own format, with its access lines on standard output.

- The setup replaces the start setup, so a line is not written twice. It holds for the loggers of the gate (`reststroke.gate.*`), of FastMCP (`fastmcp`) and of uvicorn (`uvicorn`, `uvicorn.access`).
- `disable_existing_loggers` is false unless the setup sets it. The default of `dictConfig`, true, would turn off the loggers of the gate, which exist before the setup.
- The gate starts the listener of each `QueueHandler` that has a `handlers` list, and stops it at exit and at SIGTERM.
- The setup may name any Python class, as `LOGGING` may: whoever writes the config file already controls the gate.

A `logging` that is not a table stops the gate with `config: 'logging' must be a table`. A setup that the gate cannot apply stops it with `gate not started: logging: <error>`, so that its lines never go elsewhere.

Such a setup names a class that does not exist, is not a `dictConfig` dictionary, or names a file that cannot be opened. The message holds no key of the gate. To send the logs to a tool of the host, see [Send the logs](../how-to/send-the-logs.md).

## The names that the gate knows

An unknown name stops the gate at start: at the top of the file, in `[sign_in]` and in each `[servers.<name>]`. A misspelt `[signin]` gives `gate not started: config: unknown table or key 'signin'`.

The table `[sign_in]` is optional, so without this check a misspelt table would start the gate in key mode. The gate would then refuse each agent program only at its first request. The message holds the name, never a value, because a value typed under a wrong name can be a secret.
