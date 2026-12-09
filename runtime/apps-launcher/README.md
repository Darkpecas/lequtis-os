# Apps launcher

One private page that lists every app on the server as a button, with a
green/red "running" light. Add it to the iPhone home screen once
(Share → Add to Home Screen).

- Live at `https://srv2121019.tailc6d13b.ts.net:10443` (tailnet only; needs
  Tailscale on the device).
- Served straight from `/var/www/lequtis-apps` by
  `tailscale serve --bg --https=10443 /var/www/lequtis-apps`. No new service.
- The status light is a browser `fetch` in `no-cors` mode: it shows whether
  the address answers, nothing more.
- Port 443 on the server belongs to Caddy (OpenMausBot), so the tailnet
  root address does not reach her app; her app button uses `:14443`.
- The home-screen icon is kept as text (`icon.png.b64`) because the engineering
  gate reads every changed file as UTF-8. Install it with
  `base64 -d icon.png.b64 > /var/www/lequtis-apps/icon.png`.
- When a new app is installed, add one line to `APPS` in `index.html` and
  copy the file to `/var/www/lequtis-apps/`.
