# Ubuntu systemd user service

[English](ubuntu-service.md) | [Bahasa Indonesia](ubuntu-service.id.md)

This optional unit keeps the bridge running after an SSH session closes. It is a template for an existing installation. It does not run `setup.sh` or install, start, stop, or restart 9Router.

## Requirements

- Place the reviewed project source at `~/.local/share/mlai2api`, or update both `WorkingDirectory` and `ExecStart` in a systemd drop-in.
- Install Python 3.8 or later and Node.js 18 or later. The unit calls `connect.py` directly, so Node.js must be available in the systemd user service `PATH`; an interactive shell's `PATH` is not inherited automatically.
- Complete the first-run login in a terminal with `python3 scripts/connect.py` and approve it in your browser. Press `Ctrl+C` after the bridge reports ready, then enable the service. The unit uses `--reuse-auth` and cannot open a login flow.
- The supplied unit explicitly uses router mode. Your own 9Router dashboard must already be running. For Direct mode, apply the drop-in below.

## Install the unit

From the project root:

```sh
install -d -m 700 "$HOME/.config/systemd/user" "$HOME/.config/mlai2api"
install -m 644 systemd/mlai-gateway-bridge.service "$HOME/.config/systemd/user/"
```

If your 9Router dashboard requires a password and the environment file does not exist, create it with private permissions:

```sh
test -e "$HOME/.config/mlai2api/router.env" || install -m 600 systemd/env.example "$HOME/.config/mlai2api/router.env"
```

Set `NINEROUTER_PASSWORD` locally. Do not send it through chat or commit the file. Then enable the user service:

```sh
systemctl --user daemon-reload
systemctl --user enable --now mlai-gateway-bridge.service
systemctl --user status mlai-gateway-bridge.service
```

## Use Direct mode

Create a drop-in with `systemctl --user edit mlai-gateway-bridge.service`:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/mlai2api/scripts/connect.py --mode direct --reuse-auth
```

This mode does not contact 9Router. Remove any router-specific environment settings from the service if they are no longer needed.

## Container access in router mode

Use this only when the listed address belongs to the host and is reachable from the 9Router container. The bridge must still be limited to a private interface you control.

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/mlai2api/scripts/connect.py --mode router --reuse-auth --bind-host 172.17.0.1 --bridge-url http://172.17.0.1:18021/v1
```

Do not bind to `0.0.0.0` or expose the bridge to the public internet.

## Operations

- The systemd user manager must remain active after SSH logout. An authorized administrator may enable lingering according to local policy; this project does not use `sudo` to change it.
- If the saved session expires or is revoked, the unit exits with an error. Stop the service, complete a new login in a terminal, then start it again.
- To change accounts, stop the service, authorize the intended account with `--login` using the same state directory, stop the foreground bridge after it is ready, and restart the service.
