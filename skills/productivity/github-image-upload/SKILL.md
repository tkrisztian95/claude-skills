---
name: github-image-upload
description: >-
  Attach an image, screenshot, GIF or short video to a GitHub pull request,
  issue or comment. `gh` and the GitHub API cannot upload images, but the web
  comment box can: with browser automation in the browser signed in to GitHub
  (Claude in Chrome in your own Chrome first; never a fresh, signed-out debug
  Chrome from the Chrome DevTools MCP), drop the original image file
  onto the comment box, wait for GitHub to turn it into a
  https://github.com/user-attachments/assets/… URL, read that URL, clear the
  box without posting, then use the URL in the PR or issue description, a
  comment, or a review-thread reply. Crops from the original PNG with a bundled
  script and uploads that file, never a screenshot of a screenshot
  (that re-encodes to a scaled JPEG and blurs text). Checks the image for
  secrets first, never invents a URL, and posts nothing without your OK. Use
  whenever the user says
  "attach a screenshot to the PR", "add an image to PR 42", "put this
  screenshot in the description", "reply with a screenshot", "post a GIF on
  the issue", "upload an image to GitHub", "add before/after screenshots", or
  whenever you are about to say that `gh` can't upload images or to leave an
  image slot empty.
---

# Attach an image to a GitHub PR, issue or comment

`gh` and the GitHub REST/GraphQL API have no endpoint for image uploads. The
web UI does: any comment box on github.com uploads a dropped or pasted file and
inserts a `https://github.com/user-attachments/assets/<id>` URL. That URL works
anywhere in the same repo: PR or issue description, comment, review reply.

So the comment box is an **uploader**, not a place to post. Upload there, take
the URL, clear the box, then put the URL where it belongs with `gh`.

**Upload the original bytes.** The file GitHub gets is the PNG on disk (or its
lossless crop), unchanged. Never upload a screenshot of an image: no
`upload_image` (it sends only screenshots), no opening the PNG in a tab to screenshot
it. A browser screenshot is a scaled JPEG of the viewport, so small text turns
to mush and the reviewer can't read it.

## What you need

- **A browser tool that drives the browser signed in to GitHub** as the user,
  with access to the repo. See "Pick the browser" below: usually Claude in
  Chrome, not the Chrome DevTools MCP.
- **The image as a file on disk**, PNG for screenshots. Where it comes from:
  - a file path the user gave;
  - a file you rendered (a chart, a diagram export);
  - a page you capture yourself, saved straight to a PNG file: Chrome DevTools
    MCP `take_screenshot` with `format: "png"` and a `filePath` (add
    `fullPage: true` or a `uid` for one element), or on macOS
    `screencapture -x <out>.png` (whole screen, so crop hard and check for
    other windows). With Claude in Chrome only, use `computer` `screenshot`
    with `save_to_disk: true` on the live page as a last resort. Check the
    saved file's real type and size first: it can be a scaled JPEG. Keep the
    extension that matches its bytes, and never use this on an image.

  An image pasted into the chat may exist only in the conversation, not on
  disk; if you can't find a file for it, ask the user for the path. Do not
  rebuild it from a screenshot.

If any of these is missing, stop and say which one. Leave the image slot for
the user. Never write a guessed or placeholder `user-attachments` URL.

## Pick the browser

The upload uses the GitHub session of the browser that does it. The two
browser tools usually drive **different** browsers:

- **Claude in Chrome** drives the user's own Chrome, the one they use every
  day and are signed in to GitHub in.
- **The Chrome DevTools MCP** usually starts its own debug Chrome with a
  fresh profile. That browser is not signed in to GitHub, so a GitHub tab
  there shows a sign-in page and the upload cannot work.

So:

1. **Use Claude in Chrome when it is available.** Load its tools in one
   ToolSearch call (`tabs_context_mcp`, `tabs_create_mcp`, `navigate`,
   `find`, `file_upload`, `javascript_tool`), call `tabs_context_mcp`, and
   open the GitHub page with `tabs_create_mcp` and `navigate`. Do the whole
   upload with these tools. Do not call the DevTools MCP's `new_page`,
   `navigate_page`, `select_page` or `upload_file`, even when its tools are
   already loaded or load first.
2. **Use the DevTools MCP only** when Claude in Chrome is not available, or
   the user says to use it (for example, they set it up to attach to their
   own Chrome).
3. **Check the sign-in before you upload.** In the GitHub tab, run:

   ```js
   document.querySelector('meta[name="user-login"]')?.content || ''
   ```

   It returns the signed-in login, or an empty string when the browser is
   signed out. Never sign in yourself and never type a password.
   - Empty in the DevTools debug browser: close the tab you opened there and
     switch to Claude in Chrome. If Claude in Chrome is not available, stop
     and ask the user to connect it, or to sign in to GitHub in the debug
     browser themselves.
   - Empty in Claude in Chrome: if `list_connected_browsers` shows more than
     one browser, `select_browser` the next one and check again. Otherwise
     stop and ask the user to sign in to GitHub in that browser.

## 1. Check the image before uploading

Look at it. Uploads on a public repo are public, and on a private repo anyone
with repo access can open them. Stop and show the image to the user if it
contains any of:

- tokens, API keys, passwords, session cookies;
- personal data (emails, names, addresses) the change does not need;
- customer content, internal URLs, or other tabs and windows.

Crop to the part that matters. For a bug fix, prefer a before/after pair taken
at the same URL, viewport and state. GitHub caps upload size (about 10 MB for
an image); if the upload is refused, crop, resize or compress and try again.

Crop the original file with the bundled script; do not write a crop script of
your own or start a browser to crop. For a PNG, give the `<out>` a `.png`
name so the crop stays lossless; a `.jpg` name re-encodes it:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/crop.py box <in> <out> <x> <y> <w> <h>
python3 ${CLAUDE_SKILL_DIR}/scripts/crop.py top <h> <in>:<out> [<in>:<out> ...]
```

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

`x`, `y` is the box's top-left corner in image pixels; a box past the edge is
clamped. It reads PNG and JPEG, writes the format the `<out>` name says, and
prints `<out> <width>x<height>` for each file. It uses ImageMagick when
installed, else CoreGraphics through `osascript` on macOS; with neither it
exits 1 and says so. Do not fall back to `sips -c --cropOffset`: with an
offset of 0 it crops the centre, or not at all, without an error. Look at the
cropped image before you upload it.

## 2. Upload through the comment box

1. **Open a page in the same repo** that has a comment box: the PR or issue
   you are attaching to, in the browser you picked and checked above. Use
   the "Add a comment" box at the bottom of the Conversation tab. Uploading
   in the same repo keeps private-repo access the same as the target.
2. **Hand the file to the comment textarea.** GitHub's current PR page has
   no `input[type="file"]` in the page until you click "Paste, drop, or click
   to add files", and that click opens a native file picker the browser tool
   cannot use. **Never click that link** (one exception: the DevTools route
   below). Keep the file's own bytes and name. Pick the route for the tool
   you chose in "Pick the browser":

   - **Claude in Chrome** (the default). `file_upload` needs an
     `input[type="file"]` ref, and the comment box has none. Add a temporary input, fill it, then hand
     the file to the textarea as a drop:
     1. `javascript_tool`:

        ```js
        const i = document.createElement('input');
        i.type = 'file'; i.id = 'claude-upload'; i.multiple = true;
        document.body.append(i);
        ```

     2. `find` the input (`#claude-upload`) to get its ref, then
        `file_upload` with that ref and the absolute path.
     3. `javascript_tool`:

        ```js
        const i = document.getElementById('claude-upload');
        const t = document.querySelector('textarea[placeholder="Leave a comment"]');
        const dt = new DataTransfer();
        for (const f of i.files) dt.items.add(f);
        for (const type of ['dragenter', 'dragover', 'drop'])
          t.dispatchEvent(new DragEvent(type, { dataTransfer: dt, bubbles: true, cancelable: true }));
        i.remove();
        ```

     `file_upload` takes only files shared with the session (chat
     attachments, the session's uploads or outputs folders, folders the user
     connected), under 10 MB per call. It rejects any other path: ask the
     user to share the file or connect its folder.
   - **Chrome DevTools MCP** (only when "Pick the browser" chose it and the
     sign-in check passed). `take_snapshot`, find the uid of the "Paste,
     drop, or click to add files" control under the comment box, and call
     `upload_file` with that uid and the absolute path. The tool catches the
     file chooser itself, so no native dialog opens. This is the only case
     where you may target that control. The path must be on the machine
     that runs the browser.
   - **Neither works.** Stop and ask the user to drag the file into the
     comment box, then continue at step 3. Do not fall back to
     `upload_image` with a screenshot of the file: see "Upload the original
     bytes" above.
3. **Wait for the upload.** GitHub first inserts
   `![Uploading <name>…]()`, then replaces it with one of:
   - `<img width="…" height="…" alt="…" src="https://github.com/user-attachments/assets/<id>" />`
   - `![name](https://github.com/user-attachments/assets/<id>)`
   - a bare `https://github.com/user-attachments/assets/<id>` line (videos)

   Poll the textarea's `value` with a script (about once a second, up to 30
   seconds). The upload **failed** when the value is
   `<!-- Failed to upload "<name>" -->`, when it is still empty after 30
   seconds (the drop did not land), or when `Uploading` is still there.
   Clear the box and retry the same file once at most. Then stop and tell the
   user.
4. **Copy the URL** from the textarea value. Take only what GitHub inserted.
5. **Clear the box and do not click Comment.** The textarea is a React field:
   setting `.value` alone can leave GitHub's state (and its saved draft)
   behind. Use the native setter and fire an `input` event:

   ```js
   const t = document.querySelector('textarea[placeholder="Leave a comment"]');
   Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(t, '');
   t.dispatchEvent(new Event('input', { bubbles: true }));
   ```

   The uploaded file stays valid without posting anything. Never post a
   comment just to get an upload URL.

Repeat for each image. You can upload several into the same box and copy all
the URLs at once.

## 3. Put the URL where it belongs

Write the markup yourself so the size and alt text are right:

```html
<img width="400" alt="Settings dialog after the fix" src="https://github.com/user-attachments/assets/<id>" />
```

`alt` says what the image shows. A fixed `width` keeps big screenshots
readable. For a before/after pair, use a table:

```markdown
| Before | After |
| ------ | ----- |
| <img width="400" alt="Settings dialog before" src="https://github.com/user-attachments/assets/<id>" /> | <img width="400" alt="Settings dialog after" src="https://github.com/user-attachments/assets/<id>" /> |
```

A video URL goes on its own line, with no markup around it; GitHub renders a
player.

### Into a PR or issue description

Never rewrite the description from scratch: the author may have added images,
ticked boxes or written text by hand. Edit only the image section:

1. Fetch the current body: `gh pr view <n> --json body -q .body > body.md`
   (or `gh issue view <n> --json body -q .body`). Write it to a scratch
   directory, not the repo.
2. Replace only the image slot (for example the `## Screenshot` section). If
   there is no slot, add a `## Screenshot` section after the summary. Keep
   everything else exactly as it was.
3. Write it back: `gh pr edit <n> --body-file body.md` (or `gh issue edit`).

### Into a comment or a review-thread reply

A comment goes out under the user's name. Show the exact text, with the image
markup, and post only after the user says to post it. Then post through `gh`,
not the browser's Comment button, so the text is exactly the one approved:

- PR or issue comment: `gh pr comment <n> --body-file c.md` or
  `gh issue comment <n> --body-file c.md`.
- Reply in a review thread: use the GraphQL thread mutation with the thread's
  `PRRT_…` id (the REST `/replies` route 404s in some setups):

  ```bash
  gh api graphql -f threadId=PRRT_xxx -F body=@c.md -f query='
  mutation($threadId:ID!,$body:String!){
    addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$threadId, body:$body}){ comment{ url } } }'
  ```

Two rules for any text you post:

<!-- shared:footer-text -->
- **Footer text.** The attribution footer is the user's Claude Code
  `attribution.pr` setting, used word for word. If the session already shows
  Claude Code's attribution guidance for pull requests, follow it: Claude Code
  has read every settings file for it. Otherwise take the value from the first
  of these files that sets it, from the repo root:
  `.claude/settings.local.json`, `.claude/settings.json`,
  `~/.claude/settings.json`.

  ```bash
  for f in .claude/settings.local.json .claude/settings.json ~/.claude/settings.json; do
    [ -f "$f" ] && v=$(jq -c '.attribution.pr // null' "$f" 2>/dev/null) &&
      [ "$v" != null ] && { echo "$v"; break; }
  done
  ```

  If no file sets it, use the default
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
  An empty string (`""`) turns the footer off. Then add no footer to PR
  bodies, comments or replies.
<!-- /shared:footer-text -->
<!-- shared:attribution -->
- **Attribution.** Every comment posted under the user's account says it was
  written by Claude Code: end it with the footer from **Footer text**. When
  the footer is off, add none. Never add
  the user's own @-handle — the comment is already posted under their account.
  **Footer exception:** a reply that only confirms a fix to review feedback
  ("Fixed in commit `<sha>` …") omits the footer — the SHA and reply context
  already mark it as automated follow-up. Pushback, follow-up notes, and
  questions keep it.
<!-- /shared:attribution -->

<!-- shared:auto-link -->
- **`#N` and `@name` auto-link.** In GitHub markdown a bare `#` followed by a
  number links to that issue/PR (`#2` → issue/PR 2), and a bare `@name` pings
  that user. Write `#N` only for a genuine cross-reference. Otherwise word it
  ("option 2"), escape it (`\#2`), or backtick it.
<!-- /shared:auto-link -->

## 4. Verify

Check in the browser, not with `curl`. An upload that is not yet in any posted
text returns 404 to `curl` without the user's session, even on a public repo.

- Right after the upload: load the URL as an image in the GitHub tab and check
  that `naturalWidth` and `naturalHeight` equal the uploaded file's size (for a
  crop, the `<width>x<height>` that `crop.py` printed). A different size means
  the wrong or a rescaled image went up: fix it before you use the URL. A match
  does not prove the bytes are the same, so also look at the text in the image.
- After the URL is in the description or a comment: open that page and check
  the `img` renders.

If it does not render, say so and give the URL you used.

## Report

Tell the user where each image went (description section or comment link) and
show the URL. If you could not upload, say which step failed and what the user
needs to do: sign in, give a file path, or drag the image in by hand.
