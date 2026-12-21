# Changelog

## 1.1.0
- Sign-in with the hub's own account (the same user and password as the hub's panel), checked by the hub's backend; when the hub asks for no sign-in, the app does not either and says so on its page.
- Ready for the hub's **Apps > Community** list (smhub-services 2.2.2 or later): packaged with `tools/apps.py` of smhub-community-apps, released by a GitHub workflow, with an icon, a Spanish description and the hubs it is for.
- The service no longer turns "Start with the hub" on by itself at every install; after an update it runs again only if it ran before.
- `build.py`, `install-root.sh` and the local opkg feed are gone: install from the Community list or with `opkg install` of the release file.

## 1.0.5
- Works together with the wifi-ap app: while its exclusive AP is on (the hub Wi-Fi is disconnected by the AP), the Wi-Fi is shown as "disconnected by the access point" and the enable/disable and connect actions are blocked (`err_wifi_ap`). This avoids netconfig and wifi-ap fighting over the radio.

## 1.0.4
- Unmanaged Wi-Fi interfaces (e.g. `ap0` from the wifi-ap app) are ignored, so turning Wi-Fi off only disconnects the client connection and never touches the access point.

## 1.0.3
- After a rollback, a banner links back to the previous IP address.
- Layout: the Wi-Fi connect and `smhub.json` export cards sit in the same grid as the interfaces.
- The Wi-Fi on/off button moved into the Wi-Fi interface card; Wi-Fi profiles are shown even when disconnected.

## 1.0.2
- The pending-change banner with the link to the new address appears immediately, before the connection drops (changes are applied 3 s later).
- Profiles in modes other than DHCP/static (e.g. `usb0` shared) are read-only.

## 1.0.1
- Wi-Fi on/off uses autoconnect + disconnect instead of rfkill (`aic8800` driver issue).

## 1.0.0
- First release: static IP/DHCP per interface with automatic rollback, Wi-Fi scan/connect, `smhub.json` export, ES/EN UI.
