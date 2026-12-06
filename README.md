# buildcontrol-watch

A tiny external watchdog for a home NAS running BuildControl.

- The NAS updates the repository variable `HEARTBEAT` every 10 minutes (`{"at": <unix>, "on": true, "quiet": 0}`).
- `.github/workflows/watch.yml` runs every 10 minutes. If the heartbeat is older than 45 minutes it sends **one** Telegram message
  (buttons: remind in 1h / 3h / tomorrow, or quiet until it's back). At most 3 messages a day.
- Secrets: `TELEGRAM_TOKEN`, `TELEGRAM_CHAT`. Nothing else is stored here; logs print only `ok` / `down`.
- To stop it: Actions → watch → **Disable workflow**.
