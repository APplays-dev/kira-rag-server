# Loading Information into Kira — Super Simple Guide

**(For the person who takes care of the Kira kiosk — the "main client")**

## Your job in one sentence

You give Kira its **documents** and its **forms**. Kira does the rest.

## What you need

- The Kira computer (your LAN server)
- Your documents as **PDF**, **Markdown (.md)**, or **text (.txt)** files
- A web browser

---

## Part 1: Check that Kira is awake

1. On the Kira computer, open a browser.
2. Go to: **http://127.0.0.1:8095**
3. You should see Kira's screen.

Can't see it? Kira is asleep. Wake it up — see **"Wake up / restart Kira"**
at the bottom of this guide.

---

## Part 2: Give Kira a document (two easy ways)

### Way A — the Upload button

1. Look at the panel on the right side of the screen.
2. Find **Indexed Documents**.
3. Click the **Upload** button.
4. Pick your PDF / MD / TXT file.
5. Wait for the message *"Indexed … chunks"*.
6. The file now appears in the list. **Done!**

### Way B — the drop folder

1. Open the folder **`docs/drop`** (inside the `kira-rag-server` folder).
2. Copy your PDF / MD / TXT file into it.
3. Wait about **15 seconds**.
4. Kira picks the file up by itself. Check the list on the right to be sure.

---

## Part 3: Fix or remove a document

- **Made a mistake?** Click the little **✕** next to the file's name in the
  list. That removes it from Kira's brain.
- **Updated a file?** Upload it again **with the same file name**. Kira
  swaps the old one for the new one automatically.
- **Scanned paper (a picture of a page)?** Kira cannot read pictures of
  text. Type the text out, or run it through an OCR tool first.

---

## Part 4: Update the forms (like STD 215)

Forms live in ONE file: **`data/forms_routing.json`**

1. Open that file in any text editor.
2. Copy an existing form entry (the STD 215 sample is a good template).
3. Change the words: `form_id`, `name`, `routing` steps, `contacts`.
4. Save the file.
5. **Restart Kira** (see below) so it reads the changes.
6. **Test it:** type the form number (for example **STD 215**) into Kira's
   chat. The form should appear in the **Form Routing** panel on the right.

---

## Quick health check

1. In a browser, open: **http://127.0.0.1:8095/health**
2. You should see the word **"ok"**.
3. Look at **`indexed_chunks`** — that is how many pieces Kira has read.
   - `0` means no documents are loaded yet!
   - A bigger number means more documents.

---

## Wake up / restart Kira

On the Kira computer, open Terminal and type:

```bash
cd kira-rag-server
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8095
```

Leave that window open — that IS Kira running.

If Kira was set up as a service instead, use:

```bash
sudo systemctl restart kira-rag
```

(Full setup details: see `docs/DEPLOYMENT.md`.)

---

## Golden rules

1. **Kira only answers from what you loaded.** No document = no answer.
   When users report missing answers, add the document.
2. **Keep the badge green.** Do not put internet addresses (like openai.com)
   into the `.env` file unless your boss explicitly says it is okay. The
   badge in the top right tells you: green = stays in the building.
3. **Keep a backup** of `data/forms_routing.json` — it is hand-written and
   cannot be re-created automatically.
4. **Important stuff gets a human check.** Kira is a helper, not the boss.

---

## If something is wrong

| Problem | What to do |
|---------|------------|
| Page won't open | Kira is asleep → wake it up (above). Still stuck → see the troubleshooting table in `docs/DEPLOYMENT.md`. |
| Upload says "unsupported file type" | The file must be PDF, MD, or TXT. |
| Upload says "could not index" | The PDF is probably a scanned picture → use OCR first. |
| Chat answer errors | Check http://127.0.0.1:11434/v1/models — the AI models (llama-swap) may be off. |
| Form changes did not appear | You forgot to restart Kira. Restart, then test again. |