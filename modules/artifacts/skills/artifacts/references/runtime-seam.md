# Handing input back

A page cannot send anything back by itself: the agent reads only the file on disk. What the user
ticks, picks or types reaches the agent only when the user copies it into the chat.

- **One primary button, *Copy for chat*.** It copies the answers as plain text or Markdown from
  inside its click handler. When the clipboard is refused, show the text selected in a `<textarea>`.
  `../templates/checklist.html` is the reference.
- **Input lives only in the page** (and in `localStorage` where the browser allows it). Closing the
  page without copying loses it; say so in the page's intro when that matters.
- **No hosted references.** `window.claude`, `claude.use(`, `claude.ai` and `ArtifactData`
  fail `artifactctl.py check`.
- **Downloads are a path, not a link.** The agent hands the user the file path in its closing
  line; the page never offers `<a download>`.
