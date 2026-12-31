# browser

One skill, `browser`, and its launcher `browserctl`, which any agent can use to
drive a real browser:

```bash
browserctl open http://localhost:3000
browserctl snapshot -i
browserctl click @e3 --observe
browserctl close
browserctl check-page http://localhost:3000   # errors, failed requests, phone width, accessibility, screenshots
```

It runs [agent-browser](https://github.com/vercel-labs/agent-browser) with a
Chrome of its own, so your everyday browser stays out of it. A browser starts
empty and forgets everything, unless you name an *identity*, a login that is
kept: you sign in once in a window, and the agent goes on from there. It can also
attach to a browser that you opened yourself.

## Install

```bash
npm install -g agent-browser && agent-browser install
```

`browserctl doctor` says what is still missing. Signing in needs a display. On
Linux systems that restrict unprivileged user namespaces (Ubuntu 23.10 and
newer), Chrome for Testing has no usable sandbox of its own; `browserctl` then
borrows the setuid `chrome-sandbox` of an installed google-chrome (or
`CHROME_DEVEL_SANDBOX`). It never asks for Chrome without its sandbox. As root or
in a container, agent-browser starts it without one on its own accord, so there
use it only with pages you trust.
