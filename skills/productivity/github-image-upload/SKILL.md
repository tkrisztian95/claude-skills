---
name: github-image-upload
description: >-
  Attach an image, screenshot, GIF or short video to a GitHub pull request,
  issue or comment. `gh` and the GitHub API cannot upload images, but the web
  comment box can: with browser automation (Claude in Chrome or the Chrome
  DevTools MCP) in a browser signed in to GitHub, drop the file onto the comment
  box, wait for GitHub to turn it into a
  https://github.com/user-attachments/assets/… URL, read that URL, clear the
  box without posting, then use the URL in the PR or issue description, a
  comment, or a review-thread reply. Checks the image for secrets first, never
  invents a URL, and posts nothing without your OK. Use whenever the user says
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

## What you need

- **A browser tool**: Claude in Chrome (`upload_image`, `file_upload`,
  `javascript_tool`) or the Chrome DevTools MCP (`upload_file`,
  `evaluate_script`, `take_snapshot`). Load the tools before you start.
- **A browser signed in to GitHub** as the user, with access to the repo.
- **The image as a file or a browser screenshot.** A file path the user gave,
  a screenshot you took with the browser tool, or a file you rendered (step 2
  has a route for a file on disk). An image
  pasted into the chat may exist only in the conversation, not on disk; if you
  can't find a file for it, ask the user for the path.

If any of these is missing, stop and say which one. Leave the image slot for
the user. Never write a guessed or placeholder `user-attachments` URL.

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

Crop with the bundled script; do not write a crop script of your own or start
a browser to crop:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/crop.py box <in> <out> <x> <y> <w> <h>
python3 ${CLAUDE_SKILL_DIR}/scripts/crop.py top <h> <in>:<out> [<in>:<out> ...]
```

`x`, `y` is the box's top-left corner in image pixels; a box past the edge is
clamped. It reads PNG and JPEG, writes the format the `<out>` name says, and
prints `<out> <width>x<height>` for each file. It uses ImageMagick when
installed, else CoreGraphics through `osascript` on macOS; with neither it
exits 1 and says so. Do not fall back to `sips -c --cropOffset`: with an
offset of 0 it crops the centre, or not at all, without an error. Look at the
cropped image before you upload it.

## 2. Upload through the comment box

1. **Open a page in the same repo** that has a comment box: the PR or issue
   you are attaching to. Use the "Add a comment" box at the bottom of the
   Conversation tab. Uploading in the same repo keeps private-repo access the
   same as the target.
2. **Drop the image onto the comment textarea.** GitHub's current PR page has
   no `input[type="file"]` in the page until you click "Paste, drop, or click
   to add files", and that click opens a native file picker the browser tool
   cannot use. **Never click that link.** Drop the file onto the textarea
   instead:
   - Find the textarea (placeholder "Leave a comment"), scroll it into view,
     and read its centre with `getBoundingClientRect()`.
   - **Convert to the screenshot's coordinate frame.** Claude in Chrome reports
     a frame with each screenshot (for example `1512x789`), which can differ
     from the page's CSS viewport (for example `2504x1307`). Scale:
     `x * frameWidth / innerWidth`, `y * frameHeight / innerHeight`.
   - Claude in Chrome: `upload_image` with that `coordinate` and the
     screenshot's `imageId`. Its screenshots are JPEG, so name the file
     `.jpg`; a `.png` name on JPEG bytes has failed. Take the screenshot right
     before the drop: IDs expire after a few minutes, and a failed ID must not
     be reused.
   - **A PNG or other file on disk.** `upload_image` cannot send it: it takes
     only screenshot IDs. Keep the file's own bytes and name (no `.jpg`
     rename here). Pick the route for your tool:
     - **Chrome DevTools MCP.** `take_snapshot`, find the uid of the "Paste,
       drop, or click to add files" control under the comment box, and call
       `upload_file` with that uid and the absolute path. The tool catches the
       file chooser itself, so no native dialog opens. This is the only case
       where you may target that control. The path must be on the machine
       that runs the browser.
     - **Claude in Chrome.** `file_upload` needs an `input[type="file"]` ref,
       and the comment box has none. Add a temporary input, fill it, then hand
       the file to the textarea as a drop. No screenshot or coordinate scaling
       is needed:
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
     - **Neither works.** Stop and ask the user to drag the file into the
       comment box, then continue at step 3.

     Do not open the file in a tab and screenshot it for `upload_image`. That
     re-encodes it as a scaled JPEG.
3. **Wait for the upload.** GitHub first inserts
   `![Uploading <name>…]()`, then replaces it with one of:
   - `<img width="…" height="…" alt="…" src="https://github.com/user-attachments/assets/<id>" />`
   - `![name](https://github.com/user-attachments/assets/<id>)`
   - a bare `https://github.com/user-attachments/assets/<id>` line (videos)

   Poll the textarea's `value` with a script (about once a second, up to 30
   seconds). The upload **failed** when the value is
   `<!-- Failed to upload "<name>" -->`, when it is still empty after 30
   seconds (the drop did not land), or when `Uploading` is still there.
   Clear the box, take a new screenshot, and retry once at most. Then stop and
   tell the user.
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

<!-- shared:attribution -->
- **Attribution.** Every comment posted under the user's account says it was
  written by Claude Code: end it with the footer
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Never add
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
  that `naturalWidth` is above 0.
- After the URL is in the description or a comment: open that page and check
  the `img` renders.

If it does not render, say so and give the URL you used.

## Report

Tell the user where each image went (description section or comment link) and
show the URL. If you could not upload, say which step failed and what the user
needs to do: sign in, give a file path, or drag the image in by hand.
