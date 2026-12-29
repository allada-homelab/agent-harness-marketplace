---
name: artifacts
description: Build a local HTML artifact — a page, dashboard, report, chart, diagram or small interactive tool — as one self-contained file the user opens locally; design, dataviz and diagramming guidance plus a check-and-deliver flow. Use whenever a page would serve better than prose.
user-invocable: false
harness: [claude, pi, dsh]
tags: [artifacts, design, dataviz]
---

# artifacts

An artifact is one self-contained `.html` file on disk. Nothing hosts it: dsh shows it in the
right sidebar, a browser opens it from its path. No server, no publish step, no runtime.

## When a page beats prose

Design is a given: a designed page is no longer than a plain one, because its look comes from
colour, type and one focal picture rather than extra code. Documents open with their conclusion,
what the reader must do and one graphic; tools and dashboards are themselves the picture. A
single fact, a short list or an answer the user will act on at once stays prose.

## Procedure

1. **Read first.** `./references/design.md` — its *Local page contract* is binding; the
   *Design* section below it is the craft. For generic technology, business, money, data or
   office topics with no look of their own, run `python3 <skill dir>/artifactctl.py card` to
   draw three style cards from `./references/style-cards.md`. For a chart, graph, KPI row or dashboard
   also read `./references/dataviz/README.md`. Start from these validated five-slot categorical palettes, and run `./references/dataviz/scripts/validate_palette.py` (run it, don't read it) whenever you change or extend them: light on a near-white surface `#0072B2,#009E73,#D55E00,#B2548F,#C77F00`; dark on a near-black surface `#357FB5,#009E73,#D55E00,#A64E97,#C77F00`. Every template uses these; they supersede the example slots in `references/dataviz/references/palette.md`.
   For a diagram read `./references/diagramming.md`. When the page collects input the user
   hands back to you, or needs anything beyond one viewer's own browser storage, read
   `./references/runtime-seam.md`.
2. **Prepare the output dir.** `python3 <skill dir>/artifactctl.py prepare` prints the
   directory: one folder per project under `$AGENT_ARTIFACTS_DIR`, else `artifacts/` in the
   dsh home (`$DSH_HOME`, default `.dsh` under the user's home directory), named like dsh names
   that project's `sessions/`
   folder, never inside a repo.
   `prepare --here` instead uses `.artifacts/` under the working directory, git-excluded, when
   the user wants the page next to the code. The file is `<slug-of-title>.artifact.html` inside
   it (dsh gives that suffix the chat bridge); a revision overwrites the same file.
3. **Write the page.** Start from the closest template: read `./templates/README.md`, copy
   that file to the output dir as `<slug>.artifact.html`, replace its slots and its `DATA`, and
   keep its token block and interaction code — they already satisfy the contract. Only when no template
   is close write the document from scratch with the `write` tool: doctype, head, title,
   description meta, viewport with `viewport-fit=cover`, tokens on `:root`, body; scripts only
   from the CDN allowlist, everything else inline.
4. **Check, then look.** `python3 <skill dir>/artifactctl.py check <file>` — fix every `FAIL`,
   re-run, stop when it prints `ok`. A `WARN` is advice (unpinned CDN versions, missing
   `viewport-fit=cover`, raw color literals). Then
   `python3 <skill dir>/artifactctl.py render <file>`: it renders the page offline in headless Chrome
   at phone width, writes `<stem>.png` beside the file, and prints console errors plus `WARN layout:`
   findings (horizontal page overflow, clipped SVG labels, text smaller than 9px); pass `--allow-network`
   only when the page loads an allowlisted CDN library, and add `--sandbox` to render it inside the same `allow-scripts` frame dsh uses, which surfaces storage access and other runtime errors (a blocked form submit stays silent; the static `sandbox:` rule in `check` catches that); `skipped:`
   means no Chrome is installed and is not a defect. Read the PNG with your file-reading tool
   and look at it the way the user will: an empty bar, overlapping text, an unstyled block or a
   missing section is a defect the static check cannot see. Fix, re-check, re-render. If the
   tool returns the PNG as text rather than an image, rely on the console and layout lines. Build no other
   preview.
5. **Deliver.**
   - **dsh:** call the `present` tool with `files: [{ path, description }]`, the description
     being the page's one sentence. The card opens the page in the right sidebar, where it runs
     with scripts when *Coding Tools* (Settings → General) is on. Close with one line naming
     the file and that switch.
   - **pi:** run `python3 <skill dir>/artifactctl.py open <file>`. It opens the system browser
     when a display exists and always prints the absolute path. Close with that path.
   - **Claude Code:** this module is normally off here; Claude's own Artifact tool and skills
     apply. If it is on, deliver as for pi.

`<skill dir>` is the directory this SKILL.md sits in (the harness tells you where a skill
loaded from); the script sits beside it. Run it with `python3`, never import it.

## Rules that are not in the references

- One file per artifact; no sibling assets, no multi-page sites.
- Phone width first: dsh is used from a phone.
- Never a download link, never `window.claude`, never a claude.ai URL.
- Action buttons are `type="button"` with click handlers; a `submit` event never fires in the dsh
  preview.
- The agent sees only the file on disk, never what the user does on the page. When the page
  collects input you need back (ticks, picks, notes, edited values), give it one primary button
  that hands those answers over as text: `artifact.submit(text)` labelled *Send to chat* when
  `globalThis.artifact` exists (dsh puts the text in the user's message box), else
  *Copy for chat* through the clipboard (`checklist.html` has both). Close with one line telling
  the user to press it and send the message. Never say or imply you can see their ticks or entries.
- Say one plain sentence about the design direction at most; the token plan lives in the
  file, not in the reply.
