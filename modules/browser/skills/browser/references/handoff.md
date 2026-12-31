# When a person has to sign in

Do this when the snapshot shows a password or one-time-code field, a "Sign in"
button in place of the page you expected, a CAPTCHA, or the address of a sign-in
service (`accounts.google.com`, `login.microsoftonline.com`, …).

1. If the user named no identity for this site, ask which one to use or how a
   new one should be called. Nobody there to ask, or to sign in? Report that the
   task needs a login, and stop.
2. Close the browser you have, because a login can be open in only one, then
   open the page in a window:

   ```bash
   browserctl close                        # with the --identity and --session you used
   browserctl --identity work --mode hybrid open <url>
   ```

   Refused because there is no display? Then nobody can sign in on this
   machine: say so and stop.
3. Tell the user in one message which site, which account, and that they should
   reply `done` when they see the page they expect. Then wait for the reply. Do
   not poll the page: a sign-in goes through several addresses, and none of them
   proves that it worked.
4. After `done`: `browserctl --identity work --mode hybrid snapshot -i`, and go on
   in the same window, with `--mode hybrid` on each call: without it the window
   closes after 30 quiet minutes. The user may click there too, so take a new
   snapshot before each action. While the screen is locked, reading works but a
   screenshot times out.
5. When the task is done: `browserctl --identity work close`. The login is kept;
   next time `browserctl --identity work open <url>` needs no window.

If the user says stop, close it and report.
