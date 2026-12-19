// First-run welcome and tutorial. Shown once per browser profile (the app's own window counts as one), replayable from the sidebar.
// It is static: it reads nothing and changes nothing, so it can show before the workspace password has even been chosen.
(() => {
  const KEY = "verdant.welcome.v1";
  const svg = (d) => `<i><svg viewBox="0 0 24 24" aria-hidden="true">${d}</svg></i>`;
  const ICON = {
    home: svg('<path d="M4 11 12 4l8 7v9H4z"/><path d="M10 20v-6h4v6"/>'),
    chat: svg('<path d="M5 5h14v11H10l-4 4v-4H5z"/>'),
    send: svg('<path d="m4 12 16-8-6 16-3-7z"/>'),
    people: svg('<circle cx="9" cy="9" r="3"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6M16 6.5a3 3 0 0 1 0 5.5M18 14.5c1.9.8 3 2.7 3 5.5"/>'),
    doc: svg('<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>'),
    chart: svg('<path d="M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-3"/>'),
    lock: svg('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'),
    check: svg('<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16 9.5"/>'),
    shield: svg('<path d="M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/>'),
  };
  const tile = (icon, title, text) => `<div class="ob-tile">${icon}<b>${title}</b><span>${text}</span></div>`;

  const STEPS = [
    {
      eyebrow: "Welcome", title: "Welcome to Verdant", next: "Get started",
      html: `<p class="ob-lead">Send WhatsApp messages to your customers, keep track of what they reply, and see what it all cost, from one computer you own.</p>
        <div class="ob-grid">
          ${tile(ICON.lock, "Your data stays here", "Contacts, conversations and reports are saved on this computer. No subscription, no cloud account.")}
          ${tile(ICON.shield, "Consent comes first", "STOP and similar replies opt people out at once. Opted-out people are never messaged.")}
          ${tile(ICON.check, "No double sends", "One message a second through a durable queue. A send that is uncertain is never retried.")}
        </div>`,
    },
    {
      eyebrow: "What is inside", title: "Everything in one workspace", next: "Next",
      html: `<p class="ob-lead"><span class="ob-wide">Seven pages in the sidebar, in the order you will use them.</span><span class="ob-phone" hidden>Use the bottom bar for Home, Chats, Campaigns and Contacts. Open <b>More</b> for Templates, Reports and Settings.</span></p>
        <div class="ob-grid is-two">
          ${tile(ICON.home, "Dashboard", "Where you stand, and what to set up next.")}
          ${tile(ICON.chat, "Conversations", "Everything customers write back, with the 24-hour reply window shown.")}
          ${tile(ICON.send, "Campaigns", "Write once, then send now or schedule it once, daily, weekly or monthly.")}
          ${tile(ICON.people, "Contacts", "Import from CSV or Excel, group into lists, track each person's consent.")}
          ${tile(ICON.doc, "Templates", "Build message templates and sync their approval status.")}
          ${tile(ICON.chart, "Reports", "Delivery, replies, link visits and spend, exported to Excel or PDF.")}
        </div>`,
    },
    {
      eyebrow: "Step 1", title: "Choose your password", next: "Next",
      html: `<p class="ob-lead">The first time you open Verdant you create a workspace password. It protects everything stored on this computer.</p>
        <ul class="ob-list">
          <li><b>At least 12 characters.</b> A few random words works well.</li>
          <li><b>There is no email reset.</b> Keep it somewhere safe, such as a password manager.</li>
          <li>Anyone with access to this Windows account can reach the data folder, so also keep the computer itself locked.</li>
        </ul>`,
    },
    {
      eyebrow: "Step 2", title: "Connect your WhatsApp", next: "Next", settings: true,
      html: `<p class="ob-lead">Verdant sends through your own WhatsApp Business account (Meta's WhatsApp Cloud API). <span class="ob-wide">Open <b>Settings</b></span><span class="ob-phone" hidden>Open <b>More → Settings → WhatsApp</b></span> and enter these from your Meta developer dashboard:</p>
        <ul class="ob-list">
          <li><b>Phone number ID</b> and <b>Business account ID</b></li>
          <li><b>Access token</b> of a system user with messaging and management permissions</li>
          <li><b>App secret</b>, to check that incoming calls are genuine</li>
          <li><b>Verify token</b>: any text you choose, used again when you register the webhook</li>
        </ul>
        <p class="ob-lead" style="margin-top:14px">Then press <b>Verify connection</b>. It checks the number and template access without sending anything. You can do this later; Verdant starts empty.</p>
        <div class="ob-actions" id="ob-settings-slot"></div>`,
    },
    {
      eyebrow: "Step 3", title: "Replies and keeping it open", next: "Next",
      html: `<p class="ob-lead">Two things to know before you send for real.</p>
        <ul class="ob-list">
          <li><b>Sending works straight away.</b> Delivery updates, customer replies and automatic opt-outs only arrive if WhatsApp can reach this computer at <span class="ob-code">/webhook</span>, for example through a tunnel. Expose only that path.</li>
          <li><b>Keep Verdant open.</b> Campaigns only send, and scheduled ones only start, while the app is running. Closing the window asks you first.</li>
        </ul>
        <div class="ob-note">Your data lives in <span class="ob-code">%APPDATA%\\Verdant\\data</span>. Copy that folder to move to a new computer, and keep it private: it holds your contacts and access codes.</div>`,
    },
    {
      eyebrow: "All set", title: "You're ready", next: "Start",
      html: `<p class="ob-lead">A good first run:</p>
        <ul class="ob-list">
          <li><b>Import your contacts</b> from CSV or Excel, and tick the consent box only for people who agreed.</li>
          <li><b>Create a template</b> and submit it for approval.</li>
          <li><b>Send a first campaign to yourself</b> before anyone else.</li>
        </ul>
        <div class="ob-note is-green">Want this tour again? Press <b>Take the tour</b> <span class="ob-wide">at the bottom of the sidebar.</span><span class="ob-phone" hidden>in the <b>More</b> menu.</span></div>`,
    },
  ];

  let root = null, step = 0;
  const loggedIn = () => !!document.querySelector('[data-nav="settings"]');

  function render() {
    const s = STEPS[step], last = step === STEPS.length - 1;
    root.querySelector(".ob-eyebrow").textContent = s.eyebrow;
    root.querySelector(".ob-title").textContent = s.title;
    const main = root.querySelector(".ob-main");
    main.outerHTML = `<div class="ob-main">${s.html}</div>`;
    if (typeof phoneUI !== 'undefined' && phoneUI.screen.matches) {
      const labels = {Dashboard:'Home', Conversations:'Chats'};
      root.querySelectorAll('.ob-grid.is-two .ob-tile b').forEach(b => { b.textContent=labels[b.textContent]||b.textContent; });
    }
    root.querySelector(".ob-dots").innerHTML = STEPS.map((_, i) => `<i class="${i === step ? "on" : ""}"></i>`).join("");
    const back = root.querySelector(".ob-back"), next = root.querySelector(".ob-next");
    back.hidden = step === 0;
    next.textContent = s.next;
    next.onclick = () => (last ? finish() : (step++, render()));
    back.onclick = () => (step--, render());
    const slot = root.querySelector("#ob-settings-slot");
    if (slot && loggedIn()) {
      slot.innerHTML = '<button type="button" class="ob-btn">Open Settings</button>';
      slot.firstChild.onclick = () => { finish(); document.querySelector('[data-nav="settings"]')?.click();
        if (document.querySelector('.mobile-dock')) document.querySelector('[data-set-tab="connection"]')?.click(); };
    }
    next.focus({ preventScroll: true });
  }

  function onKey(e) {
    if (e.key === "Escape") return finish();
    if (e.key === "ArrowRight") root.querySelector(".ob-next").click();
    if (e.key === "ArrowLeft" && step > 0) root.querySelector(".ob-back").click();
    if (e.key === "Tab") {
      const f = [...root.querySelectorAll("button:not([disabled]):not([hidden])")];
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }

  function finish() {
    try { localStorage.setItem(KEY, "1"); } catch {}
    if (!root) return;
    document.removeEventListener("keydown", onKey);
    const gone = root; root = null;
    gone.classList.add("is-leaving");
    setTimeout(() => gone.remove(), 320);
  }

  function open() {
    if (root) return;
    step = 0;
    root = document.createElement("div");
    root.className = "ob";
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-labelledby", "ob-title");
    root.innerHTML = `<div class="ob-card"><div class="ob-head"><button type="button" class="ob-skip">Skip</button><img class="ob-logo" src="/logo.svg" alt="" />
      <div class="ob-eyebrow"></div><h2 class="ob-title" id="ob-title"></h2></div><div class="ob-main"></div>
      <div class="ob-foot"><div class="ob-dots"></div><div class="ob-nav"><button type="button" class="ob-btn ob-back" hidden>Back</button><button type="button" class="ob-btn is-primary ob-next">Next</button></div></div></div>`;
    document.body.appendChild(root);
    root.querySelector(".ob-skip").onclick = finish;
    document.addEventListener("keydown", onKey);
    render();
  }

  // The app redraws its whole page on every change, so the replay link is put back whenever the sidebar is rebuilt.
  new MutationObserver(() => {
    const bottom = document.querySelector(".sidebar-bottom");
    if (bottom && !bottom.querySelector(".tour-link")) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "tour-link";
      b.textContent = "Take the tour";
      b.onclick = open;
      bottom.appendChild(b);
    }
  }).observe(document.body, { childList: true, subtree: true });

  let seen = false;
  try { seen = !!localStorage.getItem(KEY); } catch {}
  if (!seen) setTimeout(open, 600);
})();
