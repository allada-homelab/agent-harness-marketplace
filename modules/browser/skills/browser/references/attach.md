# Drive a browser the user opened

The browser must offer its debug port, which Chrome does only with
`--remote-debugging-port` **and** a data directory other than the default one.

1. Give the user the command for their system; they run it, not you. It opens a
   second Chrome beside the one they have open, in a new empty folder, so without
   their logins: what the task needs, they sign in to there.

   ```bash
   # macOS
   open -na "Google Chrome" --args --remote-debugging-port=9222 --user-data-dir="$(mktemp -d)"
   # Linux
   google-chrome --remote-debugging-port=9222 --user-data-dir="$(mktemp -d)"
   ```

   An Electron app takes the same `--remote-debugging-port`; quit it first.
   `browserctl guide electron` has the details.
2. Check that it answers; JSON with `webSocketDebuggerUrl` means yes:

   ```bash
   curl -s http://localhost:9222/json/version
   ```

3. Drive it. `attach` and the port go on every call:

   ```bash
   browserctl attach --cdp 9222 open https://example.com
   browserctl attach --cdp 9222 snapshot -i
   ```

   You work in a tab of your own.
4. When the task is done, let go of it with `browserctl attach --cdp 9222 close`,
   which leaves the browser open, and tell the user to close it: while it runs,
   any program on this computer can control it. The folder keeps what they signed
   in to until they delete it.

`--auto-connect` instead of `--cdp <port>` takes any running Chrome that offers
its port, and that can be the user's everyday one with all its logins. Use it only
when the user asked for exactly that.
