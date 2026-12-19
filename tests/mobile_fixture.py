"""Temporary, offline Verdant workspace for tests/mobile.cjs. No campaign worker."""
import os
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ['VERDANT_DATA'] = tmp
    import server
    server.init()
    def offline(*args, **kwargs):
        raise ValueError("Offline UI test")
    server.graph = offline
    at = datetime.now(timezone.utc)
    before = (at - timedelta(hours=2)).isoformat()
    with server.connect() as db:
        db.execute("INSERT INTO lists VALUES(1, 'November weekend customers', ?)", (before,))
        for i, status in enumerate(['completed', 'missed', 'interrupted', 'scheduled', 'draft'], 1):
            db.execute("""INSERT INTO campaigns(id,name,kind,body,language,tag,repeat,next_run,status,created)
                          VALUES(?,?,'Promotion','Hello {{1}}, your order is here.','sq','All contacts','once',?,?,?)""",
                       (i, ['Weekend offers', 'New arrivals', 'Collection update', 'Welcome series', 'Seasonal sale'][i-1],
                        (at + timedelta(days=1)).isoformat(), status, before))
        for i in range(1, 105):
            phone, name = f'+3556900{i:05d}', f'Alex Customer {i}'
            db.execute("INSERT INTO contacts(id,name,phone,consent,unsubscribed,created) VALUES(?,?,?,?,?,?)",
                       (i,name,phone,int(i%3!=0),int(i%7==0),before))
            db.execute("INSERT INTO list_members VALUES(1,?)",(i,))
            db.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created,delivered_at) VALUES(1,?,?,?,?,?,?)",
                       (before,i,phone, ['delivered','read','failed'][i%3],before,before))
            if i < 20:
                db.execute("INSERT INTO messages(phone,name,direction,kind,body,status,created) VALUES(?,?,'in','text','Can I pick this up this afternoon?','received',?)",
                           (phone,name,at.isoformat()))
        db.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created,error) VALUES(3,?,1,'+355690000001','cancelled',?,'Not sent: offline')",(before,before))
    with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
        server.PORT = http.server_port
        print(f'http://127.0.0.1:{server.PORT}', flush=True)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        sys.stdin.read()
        http.shutdown()
