# Pink Mode

A hidden, reversible, playful skin for the whole app.

- **Turn it on:** click the theme button seven times in a row (like the developer-mode trick on a phone). After the fourth click a hint counts down.
- **Turn it off:** click the theme button once while in Pink Mode.
- **What changes:** the colour scheme, the font (`public/fonts/pink-*.woff`), the mouse cursor (`public/cursors/pink-paw*.png`), and the wording of whole interface strings, which `public/pink.js` swaps from a dictionary. Customer data and message text are never touched.
- **Where it lives:** `public/pink.js` (words and transition), the `:root[data-theme=pink]` rules in `public/style.css`, and the `verdant_pink` entry in the browser's local storage.
- **Adding words:** add `"Exact original text": "New pink text"` to the dictionary in `public/pink.js`. The original text must match the interface string exactly.
