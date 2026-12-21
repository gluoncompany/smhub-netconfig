# netconfig – Network configuration for SMHUB

A small app for **SMLIGHT SMHUB OS** to manage the hub network from the panel, without SSH or an SD card:

- **Static IP or DHCP per interface** (Ethernet, Wi-Fi): address/prefix, gateway and DNS, with validation.
- **Automatic rollback**: every change must be confirmed within 90 s, otherwise the previous configuration is restored. Before the connection drops, the app shows a link to the new address; after a rollback, a link back to the previous one. Pending changes are also rolled back if the service restarts or the hub reboots.
- **Wi-Fi**: enable/disable, scan and connect to a network (WPA2-PSK, open or hidden).
- **Export `smhub.json`** in the SD-card configuration format supported by SMHUB OS (hostname, eth0, Wi-Fi; the Wi-Fi password is only included on request).
- Profiles managed by the system in other modes (e.g. `usb0` in `shared` mode for USB gadget networking) are shown read-only.
- Shows up in the hub panel like any other app (sidebar + iframe), with a **Spanish / English** UI and light/dark theme.

## Requirements

- SMHUB with **SMHUB OS 1.0.x** (tested on a **SMHUB Nano MG24**, SMHUB OS 1.0.2, smhub-services 1.x and 2.x).
- No extra dependencies: NetworkManager (`nmcli`, included in SMHUB OS) and the Python 3 standard library.

## How it works

| File | Purpose |
|---|---|
| `app/server.py` | HTTP server and API on port 8097. Reads and changes the configuration with `nmcli`, runs the confirm/rollback timer and keeps pending changes in `/opt/netconfig/data/pending.json` so they are rolled back after a restart |
| `app/index.html` | Web UI (ES/EN) |
| `app/hubauth.py` | Sign-in with the hub's account (see below) |
| `app/icon.svg` | The app's icon |
| `control/` | Package metadata: `control`, `schema.json` (`iframe_port: 8097`, data folder, icon, which hubs it is for), `openrc`, `postinst`, `prerm`, `postrm` |
| `translations/` | The package description in other languages |

API:

| Method | Path | Description |
|---|---|---|
| GET | `/api/state` | Interfaces, profiles, Wi-Fi state and pending change |
| POST | `/api/ipv4` | Set DHCP or static IPv4 on a profile |
| POST | `/api/wifi/radio` | Enable/disable Wi-Fi |
| GET | `/api/wifi/scan` | Nearby Wi-Fi networks |
| POST | `/api/wifi/connect` | Connect to a Wi-Fi network |
| POST | `/api/confirm`, `/api/revert` | Confirm or roll back the pending change |
| GET | `/api/smhub.json[?password=1]` | Current configuration in `smhub.json` format |

Wi-Fi is disabled by turning off autoconnect and disconnecting the device, not with `nmcli radio wifi off`: on the SMHUB Nano, blocking the radio via rfkill leaves the `aic8800` Wi-Fi driver unable to scan until a cold power cycle.

**With the wifi-ap app:** while its exclusive access point is on, wifi-ap disconnects the hub Wi-Fi (it writes `/opt/wifi-ap/data/client_wifi.json`). netconfig detects that file, shows the Wi-Fi as disconnected by the access point and refuses to enable it or connect to a network until the AP is turned off. Turning Wi-Fi on or off in netconfig never touches the access point.

## Sign-in

The app uses the **hub's own account**: the same user (e-mail) and password as the hub's panel. The app does not store passwords; it asks the hub's backend on `127.0.0.1:8000` to check them (`POST /api/v2/session` on smhub-services 2.x, `POST /api/v1/login/access-token` on 1.x) and then keeps its own session cookie for 7 days (`app/hubauth.py`). After 5 wrong passwords from one address it waits 5 minutes.

When the hub does not ask for a sign-in (no account set in the hub's security settings), anyone on the network can open the hub's panel, so the app does not ask either, and its page shows a warning. Set an account in the hub to protect both.

## Why it runs as root

The hub shows **Runs as root** on the app's card. The app needs it because it changes the hub's network with NetworkManager (`nmcli`) and writes `/etc/hostname`. It touches nothing else and does not download or run code from elsewhere.

## Install

**From the hub** (smhub-services 2.2.2 or later): **Apps > Community**, then **netconfig** and **Install**. Hubs offer updates by themselves.

**By hand** (also on smhub-services 1.x): download `netconfig_<version>_all.ipk` from the [latest release](https://github.com/gluoncompany/smhub-netconfig/releases/latest), copy it to the hub and, in the hub's terminal or over SSH:

```bash
sudo opkg install ./netconfig_<version>_all.ipk
sudo rc-service smhub-services restart   # 1.x only: shows the app in the panel
```

The app is under **Apps** and in the menu, and also at `http://<hub-ip>:8097`.

## Uninstall

**Remove** on the app's page in the hub, or `sudo opkg remove netconfig`.

## Build

The packaging tool of [smhub-community-apps](https://github.com/smlight-smhub/smhub-community-apps) makes the `.ipk`:

```bash
git clone https://github.com/smlight-smhub/smhub-community-apps
python3 smhub-community-apps/tools/apps.py package . --out out
```

A push to `main` with a new `Version` in `control/control` makes the release by itself (`.github/workflows/release.yml`).

## Notes

- This is not an official SMLIGHT app. It is listed in the hub's **Community** apps, which SMLIGHT does not check or support. Issues: [here](https://github.com/gluoncompany/smhub-netconfig/issues).
- Changing the network from a remote session can lock you out: keep the confirmation window in mind and, if in doubt, test from a device on the same LAN.

## License

MIT, see [LICENSE](LICENSE).
