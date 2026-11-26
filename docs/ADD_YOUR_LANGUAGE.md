# Add your language 🌍

Thank you for helping other players! You do **not** need Git, Python or any technical skill.
You only need a free [GitHub account](https://github.com/signup) to send me a message.

There are two ways to contribute. Choose the one that fits you.

---

## Option A: "I already have a finished PDF"

You have already made (or found) a complete quick guide in your language and you want to share it.

1. Open the form **[➕ Add a language](https://github.com/ruomosis/root-complete-quick-guide/issues/new?template=new-language.yml)**.
2. In _"How do you want to contribute?"_ choose **"I have a finished PDF"**.
3. Write the name of your language.
4. **Drag and drop your PDF** into the _"Your PDF"_ box.
   If GitHub says the file is too big, upload it to Google Drive, Dropbox or WeTransfer
   and paste the link instead.
5. Click **Submit new issue**. That's it!

I will publish it in the next release, exactly as you sent it.
Please only send guides that come from official sources, without changing the rules.

---

## Option B: "Please build it for me"

You have the official guides in your language, and you would like a PDF with the same cover,
table of contents and improved images as the other languages.

1. Open the form **[➕ Add a language](https://github.com/ruomosis/root-complete-quick-guide/issues/new?template=new-language.yml)**.
2. In _"How do you want to contribute?"_ choose **"Please build it for me"**.
3. Fill in the boxes. Each one has an example:
   - **Links to the official guides** in your language (or drag the PDFs into the box).
     Tell us which expansion each one is. If an expansion is not available in your language,
     just say so: we can use the English one for now.
   - **Cover title** on two short lines, e.g. _"Guida Rapida / Completa"_.
   - **Table of contents texts**: four short phrases (examples are in the form).
   - **Expansion names** as they appear in your edition of the game.
4. Click **Submit new issue**.

I will create the PDF and publish it in the next release. I may ask you a question in the issue
(you will get an email), for example to check a translation.

---

## Want to use your own cover?

The release file `Root_Covers.zip` has a **blank cover** (no title, logo without subtitle) in PDF
and in PNG at 300 dpi. You can add your title with any image editor. Fonts, sizes and colors are in
[FONTS.md](FONTS.md#cover-title).

---

## For people who know Git (optional)

1. Copy [`languages/_template.json`](../languages/_template.json) to `languages/<code>.json`
   (e.g. `es.json`, `de.json`, `fr.json`).
2. Translate the texts and list the guides in the right order. If a guide can be downloaded from an
   official website, put the link in `"url"`. If you made a finished PDF, see `"prebuilt"`.
3. Open a pull request. Please do **not** add PDFs or artwork to the repository: they only go in the releases.
