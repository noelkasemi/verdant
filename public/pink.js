/* Pink Mode: a secret, reversible girly-pop skin. Only swaps whole UI strings (never customer data or message text). */
(function(root){
'use strict';

/* ---------- 1. The slang dictionary (exact UI string -> Pink string) ---------- */
const T=new Map(Object.entries({
/* brand + shell */
"v":"d","verdant":"pink ✨","WhatsApp workspace":"whatsapp but cute 🎀",
"Workspace":"The Vibe Zone","Workspace /":"The Vibe Zone /",
"Dashboard":"Slay HQ ✨","Conversations":"Girl Chat 💬","Campaigns":"Hype Zone 💅","Contacts":"Besties 💕",
"Templates":"Cute Words 🎀","Reports":"Receipts 🧾","Settings":"Glow Settings 🌸",
"Your local workspace":"Your private glam room 💖","Saved on this computer.":"Saved on this computer, babe.","Made for your business.":"Made for your girlboss business 💅",
"Albania · Personal workspace":"Albania · Main character workspace",
"Sending as":"Serving as 💅","Europe / Tirana":"Europe / Tirana ✨",
"● WhatsApp connected":"● Connected & vibing ✨","● Connect WhatsApp":"● Connect WhatsApp, bestie","Connect WhatsApp":"Connect WhatsApp, bestie",
"Your contacts stay in your local workspace.":"Your besties stay private on your computer, promise 🤫",
"Verdant · Made for meaningful connections":"Pink ✨ · Made for iconic connections 💖",
"Loading usage…":"Loading the tea… ☕","Usage · November":"The spend · November 💸",
"Free service messages":"Free chats 🎁","Marketing templates":"Marketing slays","Billed this month":"Billed this month 💸",
/* dashboard */
"A little closer to your customers.":"Customers? Obsessed with you. 💖",
"Your campaigns, contacts, and conversations. All in one place.":"Your campaigns, besties & chats. All in one iconic place ✨",
"New campaign":"New slay campaign 💅","Create your campaign":"Make it iconic ✨",
"GOOD MESSAGES. GREAT CONNECTIONS.":"Good vibes. Great connections. ✨",
"The right message.":"Main character message.","The perfect moment.":"Perfect timing, periodt.",
"Bring your next offer to life. Create a campaign your customers will be happy to hear from.":"Make your next offer ICONIC. Create a campaign your customers will be obsessed with 💖",
"MESSAGE PREVIEW":"Message preview (so cute) 🎀",
"A little something, just for you.":"A little something, just for you, babe 💕","Your next favorite is waiting.":"Your new fave is waiting, bestie.",
"✦ A personal touch, at scale":"✦ Personal touch? Serving. 💅",
"Opted-in contacts":"Besties who said yes 💕","Ready for your next campaign":"Ready for your next slay",
"Scheduled campaigns":"Scheduled slays 📅","Good things are on the way":"Main-character moments incoming",
"Messages delivered":"Messages served 💌","Confirmed by WhatsApp":"WhatsApp said periodt 💅",
"Messages read":"Messages read 👀","Read receipts, when available":"Read receipts, when WhatsApp spills 🍵",
"Recent campaigns":"Recent slays 💅","View all ↗":"See all the tea ↗","View ↗":"Peek ↗",
"Campaign":"Campaign 💅","Status":"Vibe check ✅","Schedule":"Date night ⏰","Not scheduled":"Not scheduled yet 🫶",
"Let’s get you ready":"Let’s glow you up 💅",
"Bring your contacts ↗":"Add your besties ↗","Import a CSV or Excel file. We’ll handle duplicates.":"Import a CSV or Excel file. We’ll handle the duplicates, queen 👑",
"Link your business account to start sending.":"Link your business account and let’s get slaying ✨",
"Make your first campaign ↗":"Slay your first campaign ↗","Choose an audience. Make it personal.":"Pick your audience. Make it personal, babe.",
"Your next connection starts here":"Your next iconic connection starts here ✨",
"Create your first campaign and turn a good message into a great conversation.":"Make your first campaign and turn a cute message into a main-character conversation 💅",
/* status labels */
"Draft":"Draft 📝","Scheduled":"Locked in ✨","Completed":"Ate it 💅","Cancelled":"Cancelled 👋","Queued":"In line 🎟️","Skipped":"Skipped 🙄","Paused":"Paused ⏸️","Disabled":"Disabled 🚫",
"Active":"Active 💖","Accepted":"Accepted ✨","Sending":"Sending 💌","Uncertain":"Unsure 🤔","Pending":"Still thinking 🤔","Failed":"Flopped 😭","Rejected":"Rejected 💔",
"Opted out":"Said bye 👋","Unsubscribed":"Unsubscribed 👋","Delivered":"Delivered 💌","Read":"Read 👀","Sent":"Sent 💌","Approved":"Approved ✨","Opted in":"Said yes 💕",
"Unclear: check WhatsApp":"Unclear: check WhatsApp, babe 🔎",
/* conversations */
"Replies from your customers. Answer them while the 24-hour window is open.":"Replies from your customers. Answer them while the 24-hour window is open, bestie ⏰","Replies from your customers, and everyone you have messaged. Answer while the 24-hour window is open.":"Replies from your customers, and everyone you texted. Answer while the 24-hour window is open, bestie ⏰","All chats":"All the chats 💬","Messaged by us":"Girls we texted 💌","Search name or phone…":"Find a bestie… 🔍","Nobody yet. People show up here once you send them a campaign or reply to them.":"Nobody yet, babe. Besties show up here once you send them a campaign or reply 💌","No one matches this search or list. Try another one, or clear the search.":"No besties match this. Try another squad, or clear the search 🔍",
"↻ Refresh":"↻ Refresh the tea","Pick a conversation":"Pick a chat, babe",
"Choose a customer on the left to read the thread and reply.":"Choose a bestie on the left to read the chat and reply 💬",
"Send":"Send 💌","Write a reply…":"Write a reply, bestie…",
"No messages from this person yet":"No messages from this person yet 🫥","Window closed":"Window closed 🔒",
"Free-form replies are allowed while the window is open.":"Free-form replies are allowed while the window is open, go off 💬",
"Replies are disabled":"Replies are disabled 🙅‍♀️",
"The 24-hour window is closed. WhatsApp only allows an approved template now. Send one from a campaign; once they reply, you can chat freely again.":"The 24-hour window is closed 🔒 WhatsApp only allows an approved template now. Send one from a campaign; once they reply, you can chat freely again.",
"This person asked to stop receiving messages, so you can’t reply.":"This person asked to stop receiving messages, so you can’t reply. Boundaries, babe 🙅‍♀️",
/* campaigns */
"Thoughtful messages. On your schedule.":"Cute messages. On your schedule. 💅","All":"All of it ✨",
"Search campaigns…":"Search your slays…","Search campaigns":"Search your slays",
/* contacts */
"Your people, in one place.":"Your besties, all in one place 💕","Who agreed to hear from you, who is still pending, and who asked to stop.":"Who said yes, who’s still thinking, and who asked to stop. (we’re fine, it’s fine) 🥲",
"Export CSV":"Export CSV 📤","Import contacts":"Import besties 💌","Total contacts":"Total besties 👯‍♀️","Unique phone numbers":"Unique phone numbers (no copycats)",
"Included in campaigns":"In the slay squad","Wrote to you; not opted in yet":"Texted you; hasn’t said yes yet","Never messaged again":"No more messages, ever",
"agreed to receive your messages. Only these get campaigns.":"means they agreed to get your messages. Only these get campaigns 💅",
"wrote to you but haven’t agreed to marketing yet. Reply to them in Conversations; mark them opted in once they agree.":"means they texted you but haven’t said yes to marketing yet. Chat with them in Girl Chat; mark them as yes once they agree 💬",
"sent STOP, NDALO or similar (or you opted them out). Never messaged.":"means they sent STOP, NDALO or similar (or you said bye). Never messaged. Respect the boundaries, babe 🙅‍♀️",
"Name":"Name","Phone number":"Phone number 📱","Group":"Squad 👯","Last reply":"Last tea ☕",
"Opt out":"Say bye 👋","Mark opted in":"Mark as yes 💕","Opt back in":"Welcome back, babe 💕","No reply yet":"Left on delivered 👻",
"Search name, phone, or list…":"Search name, phone, or list…","Search contacts":"Search besties",
"Make room for your customers":"Make room for your besties 💕","Import your contact list, or wait for customers to write to you. New senders show up here as pending.":"Import your contact list, or wait for customers to text you. New senders show up here as still thinking 🤔",
"Opt this person out?":"Say bye to this person? 👋","They will be excluded from all campaigns and any queued messages. You can still see them here.":"They will be excluded from all campaigns and any queued messages. You can still see them here. No hard feelings 🥲",
"Mark as opted in?":"Mark as a yes? 💕","Only do this if this person agreed to receive your WhatsApp messages (in person, by phone, or in writing). They will be included in campaigns.":"Only do this if this person agreed to receive your WhatsApp messages (in person, by phone, or in writing). They will be included in campaigns. Consent is cute 💅",
"Opt this person back in?":"Welcome this person back? 💕","This person asked to stop receiving messages. Only continue if they clearly asked to hear from you again.":"This person asked to stop receiving messages. Only continue if they clearly asked to hear from you again. Boundaries are iconic 🙅‍♀️",
/* import */
"Bring your contacts along.":"Bring the besties along 👯‍♀️","Import, review, and you’re ready to connect.":"Import, review, and you’re ready to connect. Easy, babe ✨",
"← Back to contacts":"← Back to besties","01 / Choose your file":"01 / Pick your file 📁","Drop your contact list here":"Drop your bestie list here 💌",
"Browse files":"Browse files 🔍","I confirm everyone in this file agreed to receive our WhatsApp messages. Otherwise, use a":"I swear everyone in this file agreed to get our WhatsApp messages. Otherwise, use a",
"column with “yes” for each opted-in contact.":"column with “yes” for each opted-in bestie.","Review import":"Review import 🔎",
"A little preparation goes a long way.":"A little prep = main character energy 💅","Use these column names in the first row of your spreadsheet.":"Use these column names in the first row of your spreadsheet, queen.",
"Required":"Required (non-negotiable) 💅","Optional columns. A group becomes a list, like “VIP” or “Restaurants”; separate several with a semicolon. Consent accepts yes, true, 1, or po.":"Optional columns 💕 A group becomes a list, like “VIP” or “Restaurants”; separate several with a semicolon. Consent accepts yes, true, 1, or po.",
"↓ Download example CSV":"↓ Download the example CSV (so cute)",
"Duplicate numbers are listed so you can skip or update them, including existing contacts and repeats inside your file. Unsubscribed contacts stay unsubscribed.":"Duplicate numbers get listed so you can skip or update them (no copycats), including existing besties and repeats inside your file. Unsubscribed contacts stay unsubscribed. Boundaries! 🙅‍♀️",
/* templates list */
"Words worth sending.":"Words worth slaying with ✨","Start with an idea. Make it yours. Get it approved.":"Start with an idea. Make it yours. Get it approved. Periodt 💅",
"↻ Sync":"↻ Sync it","↻ Sync Meta templates":"↻ Sync Meta templates ✨",
"Create a template here and Verdant sends it to Meta for review. Once it shows Approved, use it in a campaign. The starters below are only ideas for wording: tap one to copy it into the new-template form.":"Make a template here and Pink sends it to Meta for review. Once it says Approved, use it in a campaign. The starters below are just ideas for the wording: tap one to copy it into the new-template form ✨",
"Starter":"Starter pack 🎁","A little something for you":"A little something for you, babe 💝","Start from this":"Use this one 💕",
"Meet your new favorites":"Meet your new faves 🛍️","Your order is on its way":"Your order is on its way, bestie 📦",
"From your WhatsApp account":"From your WhatsApp account (the real ones) ✨","Kind":"Kind (the vibe)","Meta status":"Meta’s verdict",
"Use template ↗":"Use this one ↗","Product list":"Product list 🛍️","Awaiting Meta’s review":"Meta is thinking… 🤞",
"Your templates will appear here":"Your cute templates will show up here 🎀","Create one here, or sync the ones you already have in Meta.":"Make one here, or sync the ones you already have in Meta ✨",
/* reports */
"Every message has a story.":"Every message has a story. Receipts included 🧾","See what was queued, accepted, delivered, and read.":"See what was queued, accepted, delivered, and read. The receipts, bestie 🧾",
"Export report":"Export the receipts 🧾","Actual message status":"The real tea ☕","API accepted; delivery not confirmed":"WhatsApp accepted it; delivery not confirmed yet",
"Check before resending":"Double-check before you resend, babe",
"Delivery and read updates require a reachable HTTPS webhook. API acceptance alone does not mean the message reached the customer. Read receipts depend on the recipient’s settings.":"Delivery and read updates require a reachable HTTPS webhook. WhatsApp accepting a message alone does not mean it reached your customer. Read receipts depend on the recipient’s settings. (some people are mysterious, it happens) 🕵️‍♀️",
"Message activity":"Message activity (the tea) ☕","Contact":"Bestie","Created":"Created ✨",
"A clear picture, once you send":"A clear picture, once you slay","Your real campaign activity will appear here. There are no sample delivery numbers.":"Your real campaign activity will appear here. No fake numbers, we’re honest queens 👑",
/* settings */
"Your workspace, your way.":"Your space, your rules, queen 👑","Connect your business and keep everything close to home.":"Connect your business and keep everything close to home. Cozy! 🏡",
"Verdant finds it from your token. Only fill this in if uploading a sample picture for a new template fails.":"Pink finds it from your token. Only fill this in if uploading a sample picture for a new template fails.",
"A token is saved. Leave blank to keep it.":"A token is saved 🔐 Leave blank to keep it.",
"Delivery updates & unsubscribe requests":"Delivery updates & unsubscribe requests 📬","Save connection":"Save connection 💾","Verify connection":"Verify connection ✅",
"Local by design.":"Private by design 🔒","One computer. Your workspace.":"One computer. Your whole glam room 💖",
"Contacts, drafts, schedules, and history are stored in a local SQLite database. Meta receives the message and recipient details when a campaign sends.":"Contacts, drafts, schedules, and history are stored in a local SQLite database. Meta receives the message and recipient details when a campaign sends. Everything else stays private 🤫",
"Keep the app running":"Keep the app running, bestie","The sender runs in the background while this app’s server is open. Closing the browser is fine. Turning off the computer pauses sending.":"The sender runs in the background while this app’s server is open. Closing the browser is fine. Turning off the computer pauses sending 😴",
"Make it reachable later":"Make it reachable later ✨","Your secrets stay on the server":"Your secrets stay secret 🤐",
"Tokens are never returned to the browser. They are stored in the local database; protect your Windows account and any backups.":"Tokens are never returned to the browser. They are stored in the local database; protect your Windows account and any backups. Guard them like your Notes app 🔐",
"Open Meta’s developer resources ↗":"Open Meta’s developer resources ↗ 🤓",
"Sending numbers":"Sending numbers 📱","Each number keeps its own contacts, conversations, campaigns and templates. Switch between them with “Sending as” at the top.":"Each number keeps its own contacts, conversations, campaigns and templates. Switch between them with “Serving as” at the top 💅",
"Not verified yet":"Not verified yet 🥺","Selected":"Selected 💖","Add a number":"Add a number ➕","Shown in the “Sending as” list, for example Beta.":"Shown in the “Serving as” list, for example Beta.",
"The account that owns this number’s templates.":"The account that owns this number’s templates.","Add number":"Add number 💕",
"Number added. Choose it under “Sending as” and click Verify connection.":"Number added 💖 Choose it under “Serving as” and click Verify connection.",
"Edit":"Edit ✏️","Edit number":"Edit number ✏️","Save changes":"Save changes 💖","Number updated":"Number updated 💅",
"Shown in the “Sending as” list. Clicking Verify connection can bring back the name registered with Meta.":"Shown in the “Serving as” list. Clicking Verify connection can bring back the name registered with Meta.",
"Saved. Choose this number under “Sending as” and click Verify connection.":"Saved 💖 Choose this number under “Serving as” and click Verify connection.",
"Optional. Leave empty to import without adding anyone to a list.":"Optional 💕 Leave empty to import without adding anyone to a list.","Choose one of your lists or type a new name.":"Choose one of your lists or type a new name 🎀","Choose one of your lists or type a new name to start one.":"Choose one of your lists or type a new name to start one 🎀","No lists match. Keep typing to create a new one.":"No lists match 🥺 Keep typing to create a new one.","You have no lists yet. Type a name to create your first one.":"You have no lists yet 🥺 Type a name to create your first one.","Add them to":"Add them to 💕",
"Add contact":"Add a bestie 💕","Add a contact":"Add a bestie 💕","Name (optional)":"Name (optional) 💌","Add to a list (optional)":"Add to a squad (optional) 👯","Keep this window open to add another person":"Keep this open to add another bestie 💕","Everyone you have, in one place.":"All your besties, one iconic place 💖","People who wrote to this number first.":"The ones who slid into your DMs first 💌","Sort":"Sort ✨","Delete":"Delete 🗑️","Delete draft":"Delete draft 🗑️","Stop sending":"Stop sending ✋","Stop future sends":"Stop future sends ✋","Edit campaign":"Edit campaign ✏️","Cancel campaign":"Cancel campaign 🙅‍♀️","Copy into a new campaign":"Copy into a new campaign ✨","Edit your campaign.":"Tweak your masterpiece ✏️","Save as draft (pause)":"Save as draft (pause) ⏸️","Review & save changes":"Review & save changes ✨","Opt in":"Say yes 💕","Lists":"Squads 👯","Everyone":"Everybody 💖","From WhatsApp replies":"From WhatsApp replies 💬","New list":"New list ➕","Edit list":"Edit list ✏️","Add to list":"Add to list 💕","Remove from this list":"Remove from this list 💔","Clear":"Clear ✨","Date & time":"Date night ⏰","Started":"Started 🚀","Stopped":"Stopped 🛑","Was due":"Was due ⏰","Last sent":"Last sent 💌","Text size":"Text size 🔍✨","Make everything bigger or smaller so it’s comfortable to read. It changes right away and is remembered on this device and browser.":"Make everything bigger or smaller so it’s comfy to read, bestie. It changes instantly and I’ll remember it on this device 💕","Small":"Small 🤏","Default":"Default 🎀","Large":"Large 💖","Extra large":"Extra large ✨","Huge":"Huge 🌸","Back to default":"Back to default 🎀","Preview":"Preview 👀",
"Tick people below to put them in a list.":"Tick your besties below to put them in a list 💕","Wrote to us first":"Wrote to us first 💌","None yet":"None yet 🥺","Nobody here yet":"Nobody here yet 🥺",
"List name":"List name 🏷️","Create list":"Create list 💖","Add to a list":"Add to a list 💕","Remove from this list?":"Remove from this list? 🥺","Delete list":"Delete list 🗑️","Click again to delete this list":"Click again to delete this list 🗑️",
"Deleting a list never deletes the people in it.":"Deleting a list never deletes the people in it 💕","List saved":"List saved 💅","Add everyone in this file to a list (optional)":"Add everyone in this file to a list (optional) 💕","Pick one of your lists or type a new name.":"Pick one of your lists or type a new name 🎀",
"Add people who write to this number for the first time to this list automatically.":"Add people who write to this number for the first time to this list automatically ✨","Tick at least one person first.":"Tick at least one person first 🥺",
/* template creator */
"Create a template.":"Make a cute template 🎀","Write it once and send it to Meta for review. Approval takes from a few minutes to a day.":"Write it once and send it to Meta for review. Approval takes a few minutes to a day, so be patient, babe ⏳",
"← All templates":"← All the templates","01 / What kind of message":"01 / What kind of message 💌",
"Marketing":"Marketing 💅","Offers, news, your catalogue":"Offers, news, your catalogue","Utility":"Utility 🧾","Updates about an order or account":"Updates about an order or account",
"Standard":"Standard ✨","Text, with a picture, video, document or buttons":"Text, with a picture, video, document or buttons","Catalog":"Catalog 🛍️","Opens your whole product catalogue":"Opens your whole product catalogue",
"Up to 30 products from your catalogue":"Up to 30 products from your catalogue",
"02 / Name and language":"02 / Name and language 🏷️","Template name":"Template name","Lowercase letters, numbers and underscores. It cannot be changed later.":"Lowercase letters, numbers and underscores. It cannot be changed later, so choose wisely, babe 💅",
"03 / Content":"03 / Content ✨","Header (optional)":"Header (optional)","Picture":"Picture 🖼️","Message":"Message 💬","＋ Add variable":"＋ Add variable ✨",
"Footer (optional, up to 60)":"Footer (optional, up to 60)","04 / Buttons (optional)":"04 / Buttons (optional) 🔘","Submit for review":"Submit for review 🤞",
"Keep quick replies together, before or after the other buttons. Up to 10 buttons, 2 websites, 1 call and 1 offer code.":"Keep quick replies together, before or after the other buttons. Up to 10 buttons, 2 websites, 1 call and 1 offer code.",
"Other kinds, such as call-permission requests, one-time codes, carousels and limited-time offers, are not available here yet. Create those in WhatsApp Manager.":"Other kinds, such as call-permission requests, one-time codes, carousels and limited-time offers, aren’t available here yet. Make those in WhatsApp Manager for now 🥺",
"A little preview of a good connection":"A little preview of an iconic connection 🎀","Your message appears here.":"Your message appears here. Slay! ✨",
"Preview only · the examples you type are shown in place of the variables.":"Preview only · the examples you type are shown in place of the variables.",
"Sample picture":"Sample picture 📸","Only a sample for Meta’s review. You choose the real file each time you send a campaign.":"Only a sample for Meta’s review. You choose the real file each time you send a campaign.",
"Header (required, text)":"Header (required, text)","Items from your catalog":"Items from your catalog 🛍️","☰ View items":"☰ View items 🛍️",
/* campaign builder */
"Make your next connection.":"Make your next iconic connection 💖","A great campaign starts with a personal message.":"A great campaign starts with a personal message. Make it cute 💌",
"← All campaigns":"← All the slays","01 / The essentials":"01 / The essentials 💅","Campaign name":"Campaign name",
"Only you see this name. E.g. November weekend offer.":"Only you see this name. E.g. November weekend offer.","Message type":"Message type 💌",
"Promotion":"Promotion 💅","Product listing":"Product listing 🛍️","Order update":"Order update 📦","Audience":"Audience 👯‍♀️",
"All contacts":"All the besties","Replied to us":"Replied to us 💬","Replied in the last 24 hours":"Replied in the last 24 hours ⏰",
"opted-in contacts in this audience. Unsubscribed contacts are always excluded.":"opted-in besties in this audience. Unsubscribed contacts are always excluded 🙅‍♀️",
"02 / Make it personal":"02 / Make it personal 💕","Approved WhatsApp template":"Approved WhatsApp template ✨","Choose an approved template…":"Choose an approved template, babe…",
"↻ Sync now":"↻ Sync now ✨","Template details":"Template details","The picture to send":"The picture to send 📸",
"Choose a file from this computer":"Choose a file from this computer","…or a public link to it":"…or a public link to it",
"Check personalization ↗":"Check personalization ↗ 🔎","Send test":"Send test 🧪","03 / Find the right moment":"03 / Find the right moment ⏰",
"Frequency":"Frequency","One time":"One time ✨","Every day":"Every day","Every week":"Every week","Every month":"Every month",
"First send · this device’s local time":"First send · this device’s local time","Save draft":"Save draft 📝","Review & schedule":"Review & schedule ✨","Schedule campaign":"Schedule campaign 💅",
"Preview only · “Arta” is a sample name.":"Preview only · “Arta” is a sample name. Hi Arta, you’re iconic 💕","Each recipient sees their own name.":"Each recipient sees their own name 💌",
"＋ Customer name":"＋ Bestie’s name","Ready to schedule?":"Ready to schedule? 🥹","Personalization preview":"Personalization preview 🔎",
"Local preview only. No WhatsApp message was sent.":"Local preview only. No WhatsApp message was sent 🙌",
"Send one test message":"Send one test message 🧪","Send test message":"Send test message 🧪",
"Send this message to one of your opted-in contacts (free text: they must have written to you in the last 24 hours). This sends a real WhatsApp message and may incur a Meta messaging charge.":"Send this message to one of your opted-in contacts (free text: they must have written to you in the last 24 hours). This sends a REAL WhatsApp message and may incur a Meta messaging charge 💸",
"Test recipient phone":"Test recipient phone","Import this number as an opted-in contact first.":"Import this number as an opted-in contact first, babe.",
"Cancel future sends":"Cancel future sends ✋","Open as new campaign":"Open as new campaign ✨",
/* misc buttons / modals */
"Close":"Close ✨","Cancel":"Cancel","Remove":"Remove 🗑️","Quick reply":"Quick reply ↩","Website":"Website 🔗","Call":"Call 📞","Copy offer code":"Copy offer code 🎟️","Offer code":"Offer code 🎟️",
"Usage this month":"The spend this month 💸","Figures come from Meta and can lag by about a day.":"Figures come from Meta and can lag by about a day ⏳",
"Type":"Type","Messages":"Messages","Cost":"Cost 💸","Marketing templates (paid)":"Marketing templates (paid) 💸","Utility templates":"Utility templates 🧾","Authentication":"Authentication 🔐",
"Service messages (free allowance)":"Service messages (free allowance) 🎁","Total billed":"Total billed 💸","Free allowance left this month:":"Free allowance left this month 🎁",
"Open usage details":"Peek at the spend 💸","Sending number":"Serving number 💅",
"Switch to dark mode":"Switch to dark mode","Switch to light mode":"Switch to light mode","Back to boring mode":"Back to boring mode 🥱",
/* toasts + client messages */
"Activity updated":"Tea refreshed ☕","Campaign scheduled":"Campaign scheduled. Slay! 💅","Choose a file smaller than 5 MB.":"Choose a file smaller than 5 MB, babe.",
"Connection settings saved":"Connection settings saved 💾✨","Conversations updated":"Chats refreshed 💬","Draft saved on this computer":"Draft saved on this computer 📝",
"File ready":"File ready 💌","Future sends cancelled. Any in-flight message may still complete.":"Future sends cancelled ✋ Any in-flight message may still complete.",
"Loading templates from Meta…":"Loading templates from Meta… 🎀","Verifying your Meta connection…":"Verifying your Meta connection… 🔎","WhatsApp connection verified":"WhatsApp connection verified. Slay! ✨",
"Test accepted by WhatsApp. Check Reports for delivery.":"Test accepted by WhatsApp ✨ Check Receipts for delivery.",
"Connect WhatsApp first.":"Connect WhatsApp first, bestie.","Connect WhatsApp in Settings first.":"Connect WhatsApp in Glow Settings first, bestie.",
"Give your campaign a name.":"Give your campaign a cute name.","Write the message first.":"Write the message first, babe.","Write a message or choose a template first.":"Write a message or choose a template first, babe.",
"Choose a first send time.":"Choose a first send time, babe ⏰","Import opted-in contacts first.":"Import opted-in besties first 💕",
"Unable to reach the local server. Restart the app and refresh.":"Can’t reach the local server 😭 Restart the app and refresh.",
"Request failed":"Request failed 😭",
"Connect WhatsApp ↗":"Connect WhatsApp, bestie ↗","New template":"New cute template 🎀","Template":"Template 🎀","Language":"Language 🌍","WhatsApp Business Platform":"WhatsApp Business Platform 💬",
"Typed text can only be sent to “Replied in the last 24 hours”. For this audience, choose an approved template above.":"Typed text can only be sent to “Replied in the last 24 hours”. For this audience, choose an approved template above, babe 💌",
"＋ Quick reply":"＋ Quick reply ↩","＋ Website":"＋ Website 🔗","＋ Call":"＋ Call 📞","＋ Offer code":"＋ Offer code 🎟️",
"Text":"Text ✍️","Video":"Video 🎬","Document (PDF)":"Document (PDF) 📄","Location":"Location 📍",
"Recurrences follow Europe/Tirane time. Keep this computer and the app running. A missed campaign runs once when the app restarts; missed repeats are skipped.":"Recurrences follow Europe/Tirane time. Keep this computer and the app running (no naps, babe) ⏰ A missed campaign runs once when the app restarts; missed repeats are skipped.",
"The “View items” button is added automatically. Your product catalogue must be connected to this WhatsApp account in Meta Commerce Manager before you can send it. You choose which products to show each time you send a campaign.":"The “View items” button is added automatically 🛍️ Your product catalogue must be connected to this WhatsApp account in Meta Commerce Manager before you can send it. You choose which products to show each time you send a campaign.",
"Offer code to copy":"Offer code to copy 🎟️",
/* product catalogue */
"Product catalogue":"Product glam catalogue 🛍️",
"Load catalogue":"Load the catalogue ✨",
"Refresh catalogue":"Refresh the catalogue ✨",
"Import products":"Import products 📥","You can also paste product links, the wa.me/p/… link from a product’s Share button, one per line. Verdant asks Meta for each product’s code, name, price and picture.":"You can also paste product links 🔗 the wa.me/p/… link from a product’s Share button, one per line. Verdant asks Meta for each product’s code, name, price and picture.","Download a sample file":"Download a sample file 📄","Paste an example":"Paste an example ✨","The example uses made-up codes. It is for trying out this screen, not for sending.":"The example uses made-up codes 🎀 just for trying out this screen, not for sending.","Import a product list":"Import a product list 📥","Choose a .csv or Excel file":"Pick a .csv or Excel file 📄","…or paste the list":"…or paste the list ✍️",
"One product per line. With a heading row (code, name, price, image link) the columns can come in any order.":"One product per line. With a heading row (code, name, price, image link) the columns can come in any order ✨",
"If Meta will not let Verdant read this catalogue, import your product list instead: a file or a pasted list is enough. You can also type the product codes by hand.":"If Meta won’t let Verdant peek at this catalogue, import your product list instead 💌 a file or a pasted list is enough. Typing the codes by hand works too.",
"No products yet. Load the catalogue connected to this WhatsApp number, or import your product list from a file, to pick products for product-list messages instead of typing their codes.":"No products yet 🛍️ Load the catalogue connected to this WhatsApp number, or import your product list from a file, to pick products for product-list messages instead of typing their codes.",
"Choose a file or paste your products first.":"Pick a file or paste your products first 💕","Reading…":"Reading…",
"Forget catalogue":"Forget the catalogue",
"Not loaded yet. Load the catalogue connected to this WhatsApp number to pick products for product-list messages instead of typing their codes.":"Not loaded yet 🥺 Load the catalogue connected to this WhatsApp number to pick products for product-list messages instead of typing their codes ✨",
"Catalogue ID (optional)":"Catalogue ID (optional) 🔢",
"Found automatically":"Found automatically ✨",
"Verdant asks Meta which catalogue is linked to this WhatsApp account. Only fill this in if it cannot find it.":"Verdant asks Meta which catalogue is linked to this WhatsApp account 💅 Only fill this in if it cannot find it.",
"Cover picture (optional)":"Cover pic (optional) 📸",
"If you choose none, WhatsApp uses the first item in your catalogue.":"If you choose none, WhatsApp uses the first item in your catalogue 💕",
"Products to show":"Products to flex 🛍️",
"Choose products":"Pick the goodies 🛍️",
"Change products":"Change the goodies 🛍️",
"Choose cover product":"Pick the cover star ⭐",
"Change cover product":"Change the cover star ⭐",
"No products chosen yet.":"No goodies picked yet 🥺",
"No cover product chosen.":"No cover star yet 🥺",
"Section title (up to 24)":"Section title (up to 24) 🎀",
"The heading above the products inside WhatsApp.":"The heading above the products inside WhatsApp 💖",
"Type the product codes by hand instead":"Type the codes by hand instead ✍️",
"Type the product code by hand instead":"Type the code by hand instead ✍️",
"Product code (SKU) for the picture":"Product code (SKU) for the pic",
"Product codes (SKUs), up to 30":"Product codes (SKUs), up to 30",
"Separate with commas or new lines. This is the “Content ID” in Commerce Manager.":"Separate with commas or new lines. This is the “Content ID” in Commerce Manager 💕",
"Choose the cover product":"Pick the cover star ⭐","Check catalogue access":"Check catalogue access 🔍","What Meta lets this token see":"What Meta lets this token see 🔍","This list never contains your token.":"This list never contains your token 🔒","Asking Meta what this token can see…":"Asking Meta what this token can see… 🔍","Nothing chosen yet":"Nothing picked yet 🥺","Refresh the catalogue from WhatsApp":"Refresh the catalogue from WhatsApp ✨",

"Use these products":"Use these goodies 💅",
"Use this picture":"Use this pic 📸",
"Search by name or code":"Search by name or code 🔍",
"Refresh":"Refresh ✨",
"Saved lists":"Saved lists 💾",
"Save as a list…":"Save as a list… 💾",
"Clear":"Clear ✨",
"Name this list, for example Bread":"Name this list, e.g. Bread 🥖",
"Save list":"Save list 💾",
"Keep it":"Keep it 💕",
"Which catalogue?":"Which catalogue, babe? 🛍️",
"Use this catalogue":"Use this catalogue 💅",
"Verdant found more than one catalogue it can read. Choose the one that belongs to this number.":"Verdant found more than one catalogue it can read. Pick the one that belongs to this number 💕",
"Your catalogue could not be loaded":"Oopsie, the catalogue didn’t load 🥺",
"Choose at least one product.":"Pick at least one product 🛍️",
"Choose a catalogue first.":"Pick a catalogue first 🛍️",
"Catalogue forgotten":"Catalogue forgotten 👋",
"Loading your catalogue from WhatsApp…":"Loading your catalogue from WhatsApp… ✨",
"List deleted":"List deleted 👋",
/* sending limit */
"Sending limit":"Send limit 💌","Limit reached":"Maxed out 🚨","Plenty of room":"Plenty of room 💖","Getting close":"Getting close 👀",
"Deliverability":"Delivery vibes 📬","Good":"Slaying 💖","At risk":"Kinda sus 👀","Poor":"Flopping 💀",
"Slots freeing up":"Slots opening up ✨","Who is using a slot":"Who’s hogging a slot 👀","Search by name, number or campaign":"Search by besties, numbers or slays 🔍",
"Person":"Bestie 💕","Took the slot":"Took the slot 💅","Frees up":"Frees up ✨","When":"When ⏰","Reaches":"Reaches 🎯",
"Nothing is holding a slot right now.":"Nobody’s holding a slot right now 🫶","No scheduled campaign is waiting.":"No slays waiting in line 💅","No slots are in use.":"No slots in use 🫶",
"A slot is one person you started a conversation with using a template. It frees up 24 hours after your last message to them.":"A slot is one bestie you started a chat with using a template. It frees up 24 hours after your last message to them 💕",
"Change limit":"Change limit ✏️","Change the limit":"Change the limit ✏️","Conversations per 24 hours":"Chats per 24 hours 💬",
"Blocked contacts":"Blocked besties 🚫","Blocked by the limit":"Blocked by the limit 🚫","Waiting for a retry":"Waiting for a retry 🔁","Reached since":"Reached since 💌",
"Never reached since the limit hit":"Never reached since the limit hit 🥲","Got a later message, so not listed":"Got a later message, so not listed 💌",
"People Meta would not let you message because of the daily limit. Collect them and send to them in a later campaign.":"Besties Meta wouldn’t let you message because of the daily limit. Collect them and slay them in a later campaign 💅",
"Export Excel":"Export Excel 📊","Make a list":"Make a squad 👯","Nobody is stuck":"Nobody’s stuck 🎉","Everyone the limit blocked has been reached since.":"Everyone the limit blocked got your message since 💖",
"Nobody selected. Actions below use everyone.":"Nobody picked. Actions use everyone 👯","See them":"See them 👀","Pick a name you will recognise.":"Pick a name you’ll recognise 💕"
}));
/* Reports tab slang */
Object.entries({"How your messages are doing: who got them, who read them, who replied, who clicked and what it all cost.": "The tea on your messages: who got them, who read them, who replied, who clicked and what it cost you 💅", "Messages over time": "Your glow-up over time 📈", "What stands out": "Main character moments ✨", "From sent to replied": "From sent to she replied 💌", "Where your messages are now": "Where your messages are rn 👀", "Where the messages are now": "Where your messages are rn 👀", "Delivery problems": "Plot twists (the bad kind) 🚨", "Best times to send": "Prime posting hours ⏰", "Best times": "Prime hours ⏰", "Top campaigns": "Campaigns that ate 💅", "Top pages": "Pages that ate 💅", "Spent on messages": "Bag spent on messages 💸", "Where the money went": "Where the bag went 💸", "Spent per day": "Bag spent per day 💸", "Paid messages": "Paid messages 💳", "Free service replies": "Free replies (we love that) 🆓", "Average per paid message": "Avg per paid message 🏷️", "See the breakdown →": "Spill the breakdown →", "See them": "Show me 👀", "All campaigns": "All the drops", "All time": "Since forever", "Compare with before": "Vs. the before era", "Include tests": "Add test sends 🧪", "Delivered, not read": "Delivered, left on read 👻", "On the way": "On its way 🚀", "Waiting or skipped": "Waiting or skipped ⏳", "Link visits": "Link visits 🔗", "Link clicks": "Link clicks 🔗", "Link taps": "Link taps 🔗", "Messages sent": "Messages sent 📨", "Messages received": "Messages received 📥", "Read rate": "Read rate 👀", "Click rate": "Click rate 🔗", "Visit rate": "Visit rate 🔗", "Visits over time": "Visits over time 📈", "Where visitors came from": "Where the visitors came from 🌍", "Who responded": "Who showed up 💬", "People worth a follow-up": "Warm leads to slide into 💌", "Who you can message": "Who you can message 💬", "Audience and conversations": "The audience and the chats 💬", "New contacts": "New besties 💖", "People on your list": "Besties on your list 💖", "Try again": "Try again, babe", "Check again": "Check again", "Update now": "Update now ✨", "Report updated": "Receipts refreshed ✨", "Could not make the report.": "Couldn't make the receipts, try again babe 🥲", "Preparing your report…": "Making your receipts… ✨", "Nothing sent yet.": "Nothing sent yet, go cook 👩‍🍳", "No campaigns in this period.": "No drops in this period 🫥", "No campaigns sent in this period.": "No drops in this period 🫥", "No messages in this period.": "No messages in this period 🫥", "Nothing was sent in this period": "Nothing sent in this era 🫥", "No delivery problems": "Zero plot twists, we ate 💅", "No spending to show yet": "No bag spent yet 💸", "Everything that was sent reached WhatsApp without errors.": "Everything reached WhatsApp, no drama 💅", "Nobody has replied or clicked yet.": "Nobody replied or clicked yet, give it time 🥺", "Your reports start with your first campaign": "Your receipts start with your first drop 🧾", "Once you send a campaign, you will see who received it, who read it, who replied and who clicked.": "Once you send a drop, you'll see who got it, who read it, who replied and who clicked 💅", "Send a few more messages and Verdant will point out what stands out.": "Send a few more messages and we'll point out the main character moments ✨", "Try a longer period, or clear the campaign and list filters.": "Try a longer era, or clear the filters babe 🔎", "Click a campaign to see its own numbers, timeline and links.": "Tap a campaign for its own numbers, timeline and links 👆", "Things Verdant noticed in your numbers, such as a campaign that did much better or worse than usual.": "Stuff we clocked in your numbers, like a drop that ate or flopped 👀", "How many messages made it to each step. The shorter a bar gets, the more people dropped off there.": "How many messages made it to each step. Shorter bar = more people ghosted 👻", "Each square is one day and hour. The darker it is, the better messages sent then did. Use it to choose when to send your next campaign.": "Each bubble is one day and hour. Darker = it ate harder. Use it to pick when to send your next drop 💅", "Share of delivered messages that were read, by the day and hour they were sent. Needs at least 5 delivered to colour a slot.": "Share of delivered messages that got read, by day and hour. Needs at least 5 delivered to colour a bubble 🎨", "Click a number above to compare it with the previous period": "Tap a number above to compare it with the last era", "The campaigns with the most messages sent, and the share of delivered messages that were read.": "The drops with the most sends, and how many got read 👀", "Meta bills per message, so each figure is an estimate. Click a campaign for its own numbers.": "Meta bills per message, so every number is an estimate. Tap a campaign for its own 💸", "Replies inside the 24-hour window after a customer writes to you. Free, up to Meta’s monthly allowance.": "Replies inside the 24-hour window after someone texts you. Free, up to Meta's monthly allowance 🆓", "Replies inside the 24-hour window after a customer writes to you. They cost nothing, up to Meta’s monthly allowance.": "Replies inside the 24-hour window after someone texts you. Free, up to Meta's monthly allowance 🆓", "People who replied or clicked a link in this period. They are the warmest contacts for a personal message.": "People who replied or clicked in this era. The warmest besties for a personal message 💌", "Replied or clicked a link in this period.": "Replied or clicked in this era 💌", "This campaign over time": "This drop over time 📈", "Campaigns linking to it": "Drops linking to it", "Links in this campaign": "Links in this drop 🔗", "Copy this campaign": "Copy this drop", "Visual report": "Pretty receipts 🎀", "Data only": "Just the data 📊", "With charts": "With charts 📈", "Tables of every message": "Tables of every message 📋", "Numbers, charts and tables to share": "Numbers, charts and tables to flex 💅", "Styled summary, charts and tables": "Cute summary, charts and tables 🎀", "Plain tables, ready to filter and sum": "Plain tables, ready to filter and sum 🧮", "Count link visits with Google Analytics": "Count link visits with Google Analytics 🔗", "Google Analytics is connected": "Google Analytics is connected ✅", "Google Analytics is disconnected": "Google Analytics is disconnected 💔", "Not counted yet. Set it up in Links": "Not counted yet. Set it up in Links 🔗", "Waiting for consent": "Waiting for the okay ⏳", "Last message": "Last message 💬", "Sent on": "Sent on 📅", "Week of": "Week of 📅", "One bar per day": "One bar per day", "One bar per week": "One bar per week", "Per day": "Per day", "Per hour": "Per hour", "Share of spending": "Share of the bag 💸", "Estimated cost": "Estimated cost 💸", "Every message": "Every message", "Each send": "Each send", "Quick replies": "Quick replies ⚡", "Messages with it": "Messages with it", "Link in the text": "Link in the text 🔗", "Opens a link": "Opens a link 🔗", "Buttons in this message": "Buttons in this message", "Where this message sends people": "Where this message sends people 🔗", "Other paid": "Other paid 💳", "Other visits": "Other visits", "Not linked from a campaign": "Not linked from a campaign", "By page": "By page", "Total clicks": "Total clicks", "Overview": "The Overview ✨", "Nothing spent": "Nothing spent 🫶", "Can be messaged": "Can be messaged 💬", "added to your list": "added to your besties 💖", "in this period": "in this era", "in total": "in total", "of delivered": "of delivered", "of sent": "of sent", "of your list": "of your list", "handed to WhatsApp": "handed to WhatsApp 📲", "one point per day": "one point per day", "one point per week": "one point per week", "over time": "over time"}).forEach(([k,v])=>T.set(k,v));

/* dynamic strings (numbers, names, plurals) */
const N=n=>String(n);
const R=[
 [/^Usage · (.+)$/,m=>'The spend · '+m[1]+' 💸'],
 [/^Connected to (.+)$/,m=>'Connected to '+m[1]+' · we’re vibing ✨'],
 [/^Window open · closes in (.+)$/,m=>'Window open · closes in '+m[1]+' ⏰ go go go'],
 [/^(\d+) approved templates? loaded from Meta\.$/,m=>m[1]+' approved template'+(m[1]==='1'?'':'s')+' loaded from Meta ✨'],
 [/^(\d+) approved template\(s\) available$/,m=>m[1]+' approved template(s) ready to slay ✨'],
 [/^List “(.+)” created$/,m=>'List “'+m[1]+'” created 💖'],
 [/^List “(.+)” deleted$/,m=>'List “'+m[1]+'” deleted 👋'],
 [/^(\d+) added to “(.+)”( \(\d+ already there\))?$/,m=>m[1]+' added to “'+m[2]+'” 💕'+(m[3]||'')],
 [/^(\d+) removed from “(.+)”$/,m=>m[1]+' removed from “'+m[2]+'” 👋'],
 [/^(\d+) products? loaded from “(.+)”$/,m=>m[1]+' product'+(m[1]==='1'?'':'s')+' loaded from “'+m[2]+'” 🛍️'],
 [/^(\d+) failed\. See Reports for why\.$/,m=>m[1]+' flopped 💀 see Reports for the tea ☕'],
 [/^(\d+) products? ready to pick$/,m=>m[1]+' product'+(m[1]==='1'?'':'s')+' ready to pick 🛍️'],
 [/^Keep the (\d+) products already here: add new ones and update matching codes$/,m=>'Keep the '+m[1]+' products already here: add new ones and update matching codes 💕'],
 [/^(\d+) of (\d+) chosen$/,m=>m[1]+' of '+m[2]+' picked 💅'],
 [/^(\d+) chosen$/,m=>m[1]+' picked 💅'],
 [/^(\d+) products loaded$/,m=>m[1]+' products loaded 🛍️'],
 [/^List “(.+)” (saved|updated)$/,m=>'List “'+m[1]+'” '+m[2]+' 💾'],
 [/^(\d+) products? (?:is|are) no longer in your catalogue\.$/,m=>m[1]+' product'+(m[1]==='1'?' is':'s are')+' no longer in your catalogue 🥺'],
 [/^A product list can show up to (\d+) products\.$/,m=>'A product list can show up to '+m[1]+' products 🛍️'],
 [/^(\d+) contacts imported\. (\d+) duplicates skipped\.$/,m=>m[1]+' besties imported 💅 '+m[2]+' duplicates skipped'],
 [/^(\d+) templates synced$/,m=>m[1]+' templates synced 🎀'],
 [/^Sent to Meta for review: (.+)$/,m=>'Sent to Meta for review: '+m[1]+' 🤞'],
 [/^Contact marked (.+)$/,m=>'Bestie marked '+m[1]+' 💕'],
 [/^Uploading (.+)$/,m=>'Uploading '+m[1]+' ✨'],
 [/^Value for (\{\{\d+\}\})$/,m=>'Value for '+m[1]+' ✨'],
 [/^Next slot in (.+)$/,m=>'Next slot in '+m[1]+' ⏰'],
 [/^left of (\d+)$/,m=>'left of '+m[1]+' ✨'],
 [/^Deliverability (\d+)$/,m=>'Delivery vibes '+m[1]+' 📬'],
 [/^(\d+) of (\d+) got through$/,m=>m[1]+' of '+m[2]+' got through 💌'],
 [/^(\d+) of (\d+) expected$/,m=>m[1]+' of '+m[2]+' expected 🔮'],
 [/^(\d+) of (\d+) if sent now$/,m=>m[1]+' of '+m[2]+' if sent now 🔮'],
 [/^(\d+) of (\d+) slots in use · (\d+) left$/,m=>m[1]+' of '+m[2]+' slots in use · '+m[3]+' left 💅'],
 [/^Make a list \((.+)\)$/,m=>'Make a squad ('+m[1]+') 👯'],
 [/^Blocked by limit \((\d+)\)$/,m=>'Blocked by limit ('+m[1]+') 🚫'],
 [/^\+(\d+) slots?$/,m=>'+'+m[1]+(m[1]==='1'?' slot':' slots')+' ✨'],
 [/^List “(.+)” created with (\d+) people$/,m=>'Squad “'+m[1]+'” created with '+m[2]+' besties 💖'],
 [/^Downloaded (.+)$/,m=>'Downloaded '+m[1]+' 💾']
];

const norm=s=>s.replace(/[\s ]+/g,' ').trim();
function tr(s){
  if(!s||s.length>400)return null;
  const k=norm(s);if(!k)return null;
  if(T.has(k))return T.get(k);
  for(let i=0;i<R.length;i++){const m=R[i][0].exec(k);if(m)return R[i][1](m)}
  if(k.indexOf(' · ')>0){
    const parts=k.split(' · ');let hit=false;
    const out=parts.map(p=>{if(T.has(p)){hit=true;return T.get(p)}return p});
    if(hit)return out.join(' · ');
  }
  return null;
}
/* keep the original whitespace around the swapped words */
function wrap(orig,out){const m=/^([\s ]*)[\s\S]*?([\s ]*)$/.exec(orig);return (m?m[1]:'')+out+(m?m[2]:'')}

/* ---------- 2. Reversible DOM swapper ---------- */
const SKIP='script,style,textarea,code,pre,noscript,.chat-bubble,.bubble,.wa-body,.wa-h,.wa-foot,.wa-btn,.lname,.pp-name,.prod-name,.pp-meta,.pp-info,.imp-preview,[data-nopink]';
const ATTRS=['placeholder','title','aria-label'];
const tnodes=new WeakMap(),anodes=new WeakMap();
let obs=null,on=false;
const ownText=el=>el&&el.matches&&el.matches('.title-cell,.conv-main b,.thread-head b');

function doText(n){
  const p=n.parentElement;if(!p||p.closest(SKIP))return;
  const prev=tnodes.get(n);
  if(prev&&n.data===prev.out)return;
  if(ownText(p))return;
  const out=tr(n.data);if(out==null)return;
  const full=wrap(n.data,out);tnodes.set(n,{orig:n.data,out:full});n.data=full;
}
function doAttrs(el){
  if(el.closest&&el.closest('[data-nopink],.chat-bubble,.bubble,.wa-body,.wa-btn'))return;
  for(const a of ATTRS){
    const v=el.getAttribute(a);if(!v)continue;
    let rec=anodes.get(el);const prev=rec&&rec[a];
    if(prev&&v===prev.out)continue;
    const out=tr(v);if(out==null)continue;
    if(!rec){rec={};anodes.set(el,rec)}
    rec[a]={orig:v,out};el.setAttribute(a,out);
  }
}
function scan(node){
  if(!node)return;
  if(node.nodeType===3){doText(node);return}
  if(node.nodeType!==1)return;
  if(node.matches&&node.matches('script,style'))return;
  const w=document.createTreeWalker(node,NodeFilter.SHOW_TEXT);let t;while(t=w.nextNode())doText(t);
  doAttrs(node);node.querySelectorAll('[placeholder],[title],[aria-label]').forEach(doAttrs);
}
function unscan(){
  const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let t;
  while(t=w.nextNode()){const r=tnodes.get(t);if(r&&t.data===r.out){t.data=r.orig}tnodes.delete(t)}
  document.querySelectorAll('[placeholder],[title],[aria-label]').forEach(el=>{
    const rec=anodes.get(el);if(!rec)return;
    for(const a in rec){if(el.getAttribute(a)===rec[a].out)el.setAttribute(a,rec[a].orig)}
    anodes.delete(el);
  });
}
const TITLE_ON='pink ✨ · whatsapp, but make it cute';
let titleOrig=null;
function apply(){
  if(on)return;on=true;
  scan(document.body);
  if(titleOrig===null)titleOrig=document.title;document.title=TITLE_ON;
  obs=new MutationObserver(recs=>{
    obs.disconnect();
    try{for(const r of recs){
      if(r.type==='characterData')doText(r.target);
      else if(r.type==='attributes')doAttrs(r.target);
      else r.addedNodes.forEach(scan);
    }}finally{if(on)obs.observe(document.body,OPTS)}
  });
  obs.observe(document.body,OPTS);
}
const OPTS={childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:ATTRS};
function restore(){
  if(!on)return;on=false;
  if(obs){obs.disconnect();obs=null}
  unscan();
  if(titleOrig!==null){document.title=titleOrig;titleOrig=null}
}

/* ---------- 3. The transformation (enter + exit) ---------- */
let busy=false;
const reduce=()=>{try{return matchMedia('(prefers-reduced-motion: reduce)').matches}catch(e){return false}};
function el(tag,cls,html){const e=document.createElement(tag);if(cls)e.className=cls;if(html!=null)e.innerHTML=html;return e}
const rnd=(a,b)=>a+Math.random()*(b-a);

function burst(host,n,glyphs,spread){
  for(let i=0;i<n;i++){
    const s=el('span','dfx-bit',glyphs[i%glyphs.length]);
    const ang=Math.random()*Math.PI*2,d=rnd(spread*.35,spread);
    s.style.setProperty('--dx',Math.round(Math.cos(ang)*d)+'px');
    s.style.setProperty('--dy',Math.round(Math.sin(ang)*d-rnd(10,90))+'px');
    s.style.setProperty('--r',Math.round(rnd(-220,220))+'deg');
    s.style.setProperty('--s',rnd(.7,1.6).toFixed(2));
    s.style.setProperty('--t',Math.round(rnd(900,1700))+'ms');
    s.style.setProperty('--w',Math.round(rnd(0,260))+'ms');
    host.appendChild(s);
  }
}
/* mode: 'in' (boring -> Pink) or 'out' (Pink -> boring). swap() flips the theme while the screen is covered. */
function transform(mode,from,swap,base){
  if(busy)return false;
  if(reduce()){swap();return true}
  busy=true;
  const W=innerWidth,H=innerHeight;
  const x=from&&from.x!=null?from.x:W-60,y=from&&from.y!=null?from.y:40;
  const far=Math.hypot(Math.max(x,W-x),Math.max(y,H-y))+40;
  const enter=mode==='in',dark=base==='dark';
  const fx=el('div','dfx '+(enter?'dfx-in':'dfx-out'));
  fx.setAttribute('role','status');fx.setAttribute('aria-live','polite');
  fx.style.setProperty('--x',x+'px');fx.style.setProperty('--y',y+'px');fx.style.setProperty('--far',Math.ceil(far)+'px');
  if(!enter){fx.style.setProperty('--bd-bg',dark?'#0e1512':'#f6f8f4');fx.style.setProperty('--bd-fg',dark?'#e6eee8':'#172e28');fx.style.setProperty('--bd-mut',dark?'#93a49b':'#76847d')}
  fx.appendChild(el('div','dfx-wipe'));
  const stage=el('div','dfx-stage');
  if(enter){
    stage.innerHTML='<div class="dfx-hero"><div class="dfx-ring"><i style="--i:0">✦</i><i style="--i:1">♡</i><i style="--i:2">✧</i><i style="--i:3">♡</i><i style="--i:4">✦</i><i style="--i:5">♡</i></div><div class="dfx-badge">♡</div></div><div class="dfx-title">Pink Mode</div><div class="dfx-sub">transforming… main character energy loading ✨</div><div class="dfx-bar"><i></i></div>';
  }else{
    stage.innerHTML='<div class="dfx-hero"><div class="dfx-badge">♡</div></div><div class="dfx-title">Boring mode</div><div class="dfx-sub">ok fine… back to being a functioning adult 🥱</div><div class="dfx-bar"><i></i></div>';
  }
  fx.appendChild(stage);
  const bits=el('div','dfx-bits');fx.appendChild(bits);
  document.body.appendChild(fx);
  const t=(ms,f)=>setTimeout(f,ms);
  if(enter){
    t(900,()=>{
      try{swap()}catch(e){console.error(e)}
      stage.querySelector('.dfx-title').textContent='Pink Mode: ON';
      stage.querySelector('.dfx-sub').textContent='slay, queen. you’ve been transformed 💖';
      burst(bits,46,['♡','♥','✦','✧','🎀','💖','✨','🌸'],Math.min(W,H)*.62);
    });
    t(2050,()=>fx.classList.add('dfx-leave'));
    t(2700,()=>{fx.remove();busy=false});
  }else{
    t(800,()=>{try{swap()}catch(e){console.error(e)}});
    t(1500,()=>fx.classList.add('dfx-leave'));
    t(2050,()=>{fx.remove();busy=false});
  }
  return true;
}

/* tap a button -> a little heart floats up (Pink Mode only, cosmetic) */
function pop(e){
  if(reduce()||document.documentElement.getAttribute('data-theme')!=='pink')return;
  const b=e.target.closest&&e.target.closest('.btn,.nav button,.tab,.text-btn,.chip-btn,.list-chip');if(!b)return;
  const s=el('span','dfx-pop',['♡','♥','✦','🎀'][Math.floor(Math.random()*4)]);
  s.style.left=e.clientX+'px';s.style.top=e.clientY+'px';
  s.style.setProperty('--dx',Math.round(rnd(-26,26))+'px');
  document.body.appendChild(s);setTimeout(()=>s.remove(),900);
}
if(typeof document!=='undefined')document.addEventListener('click',pop,true);

const Pink={apply,restore,transform,busy:()=>busy,tr,isOn:()=>on};
root.Pink=Pink;
if(typeof module!=='undefined'&&module.exports)module.exports={T,R,tr,norm,wrap};

/* page loaded while Pink Mode was already on */
if(typeof document!=='undefined'&&document.documentElement&&document.documentElement.getAttribute('data-theme')==='pink'){
  const go=()=>apply();
  if(document.body)go();else document.addEventListener('DOMContentLoaded',go);
}
})(typeof window!=='undefined'?window:globalThis);
