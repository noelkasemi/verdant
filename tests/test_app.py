import re, unittest, shutil, time, tempfile, os, base64, io, json, hmac, hashlib, threading, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from openpyxl import Workbook

class BaseCase(unittest.TestCase):
    def setUp(self):
        root=Path(os.environ.get('VERDANT_TEST_TEMP',str(Path(__file__).parent/'scratch')))
        root.mkdir(exist_ok=True,parents=True)
        self.temp=tempfile.TemporaryDirectory(dir=root); server.DB=Path(self.temp.name)/'test.db';server.init()
    def tearDown(self): self.temp.cleanup()
    def payload(self,text): return {'filename':'test.csv','data':base64.b64encode(text.encode()).decode()}

class LogicTests(BaseCase):
    def test_phone_normalization(self):
        for p in ['0691234567','+355 69 123 4567','00355691234567','355691234567',"'+355691234567"]:
            self.assertEqual(server.normalize_phone(p),'+355691234567')
        for p in ['+441234567890','hello','=SUM(A1)','+3551']:
            with self.assertRaises(ValueError):server.normalize_phone(p)
    def test_thousand_contacts(self):
        lines=['name,phone,consent']+[f'Client {i},+35569{i:07d},yes' for i in range(1000)]
        lines += ['Duplicate,0690000000,yes']
        r=server.parse_import(self.payload('\n'.join(lines)))
        self.assertEqual(len(r['contacts']),1000);self.assertEqual(r['duplicates'],1)
    def test_restart_never_retries_uncertain_request(self):
        with server.connect() as c:c.execute("INSERT INTO deliveries(status) VALUES('sending')")
        server.init()
        with server.connect() as c:self.assertEqual(c.execute('SELECT status FROM deliveries').fetchone()[0],'uncertain')
    def test_csv_duplicates_consent_and_invalid(self):
        server.settings_save({'x':'y'})
        r=server.parse_import(self.payload('name,phone,consent\nArta,0691234567,yes\nArta,+355691234567,yes\nNo,0681234567,no\nBad,abc,yes\n'))
        self.assertEqual(len(r['contacts']),1); self.assertEqual(r['duplicates'],1); self.assertEqual(len(r['issues']),2)
    def test_xlsx(self):
        wb=Workbook();ws=wb.active;ws.append(['name','phone','group','consent']);ws.append(['Arta','0691234567','VIP','yes']);stream=io.BytesIO();wb.save(stream)
        r=server.parse_import({'filename':'test.xlsx','data':base64.b64encode(stream.getvalue()).decode()})
        self.assertEqual(r['contacts'][0]['tag'],'VIP')
    def test_exported_unsubscribed_is_excluded(self):
        p=self.payload('name,phone,consent,unsubscribed\nArta,0691234567,yes,yes');p['consent']=True
        self.assertEqual(len(server.parse_import(p)['contacts']),0)
    def test_existing_suppression(self):
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,consent,unsubscribed) VALUES('Arta','+355691234567',1,1)")
        r=server.parse_import(self.payload('phone,consent\n0691234567,yes'))
        self.assertEqual(r['duplicates'],1);self.assertFalse(r['contacts'])
    def test_recurrence_dst_and_month_end(self):
        # 09:00 Tirana before/after spring daylight saving.
        self.assertEqual(server.next_occurrence('2026-03-28T08:00:00+00:00','daily'),'2026-03-29T07:00:00+00:00')
        self.assertEqual(server.next_occurrence('2026-01-31T08:00:00+00:00','monthly'),'2026-02-28T08:00:00+00:00')
    def test_queue_dedup_and_send(self):
        server.settings_save({'verified':'yes','phone_id':'123'})
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Arta','+355691234567','VIP',1)")
            c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed) VALUES('No','+355681234567','VIP',1,1)")
            c.execute("INSERT INTO campaigns(name,body,template,language,tag,repeat,next_run,status) VALUES('Test','Hi {{1}}','test','sq','VIP','once',?,'scheduled')",((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),))
        calls=[];original=server.graph
        server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.test'}]})
        try:server.tick();server.tick()
        finally:server.graph=original
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]['template']['components'][0]['parameters'][0]['text'],'Arta')
        with server.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM deliveries').fetchone()[0],'accepted')
            self.assertEqual(c.execute('SELECT status FROM campaigns').fetchone()[0],'completed')

class LoggingTests(BaseCase):
    def capture(self,fn):
        import io,contextlib
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf): fn()
        return buf.getvalue()
    def test_log_masks_phone_and_dedupes_repeats(self):
        self.assertEqual(server.mask('+355691234567'),'...4567')
        server._last_logged.clear()
        out=self.capture(lambda:[server.log('same problem',key='k') for _ in range(5)])
        self.assertEqual(out.count('same problem'),1)
    def test_sender_errors_are_logged_not_swallowed(self):
        server._last_logged.clear()
        original=server.tick
        def boom(): raise RuntimeError('database is locked')
        server.tick=boom
        calls={'n':0}
        real_sleep=server.time.sleep
        def stop(_):
            calls['n']+=1
            if calls['n']>=2: raise KeyboardInterrupt
        server.time.sleep=stop
        try:
            out=self.capture(lambda:self._run_worker())
        finally: server.tick=original; server.time.sleep=real_sleep
        self.assertIn('sender error: RuntimeError: database is locked',out)
        self.assertEqual(out.count('database is locked'),1)
    def _run_worker(self):
        try: server.worker()
        except KeyboardInterrupt: pass
    def test_default_api_version_used_when_unset(self):
        server.settings_save({'phone_id':'123'})
        seen={}
        class R:
            def __enter__(s): return s
            def __exit__(s,*a): return False
            def read(s): return b'{}'
        def fake_urlopen(req,timeout=0): seen['url']=req.full_url; return R()
        original=server.urllib.request.urlopen
        server.urllib.request.urlopen=fake_urlopen
        try: server.graph('123')
        finally: server.urllib.request.urlopen=original
        self.assertIn('/v25.0/123',seen['url'])
    def test_meta_reasons_are_shown_in_full_and_failed_campaigns_say_so(self):
        def refuse(body):
            def op(req,timeout=0): raise urllib.error.HTTPError(req.full_url,400,'Bad',{},io.BytesIO(json.dumps(body).encode()))
            return op
        original=server.urllib.request.urlopen
        try:
            server.urllib.request.urlopen=refuse({'error':{'message':'(#131009) Parameter value is not valid','code':131009,'error_data':{'messaging_product':'whatsapp','details':'Product 112233 was not found in the catalogue'}}})
            with self.assertRaises(ValueError) as e: server.graph('222/messages',{})
            self.assertEqual(str(e.exception),'(#131009) Parameter value is not valid (Product 112233 was not found in the catalogue)')     # Meta names the value it did not accept
            server.urllib.request.urlopen=refuse({'error':{'message':'(#100) Invalid parameter','error_data':{'details':'invalid parameter'}}})
            with self.assertRaises(ValueError) as e: server.graph('222/messages',{})
            self.assertEqual(str(e.exception),'(#100) Invalid parameter')                                                                # nothing new in the details: not said twice
            server.urllib.request.urlopen=refuse({'error':{'message':'Nope'}})
            with self.assertRaises(ValueError) as e: server.graph('222/messages',{})
            self.assertEqual(str(e.exception),'Nope')
        finally: server.urllib.request.urlopen=original
        js=(Path(server.__file__).parent/'public'/'app.js').read_text(encoding='utf-8')
        for needle in ('See Reports for why','bad&&!good'): self.assertIn(needle,js)           # a campaign whose messages all failed does not look "Completed"

class HttpTests(BaseCase):
    def setUp(self):
        super().setUp();server.SESSIONS.clear()
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        threading.Thread(target=self.http.serve_forever,daemon=True).start();self.base='http://127.0.0.1:'+str(self.http.server_port)
    def tearDown(self):self.http.shutdown();self.http.server_close();super().tearDown()
    def request(self,path,payload=None,cookie='',headers=None):
        req=urllib.request.Request(self.base+path,data=json.dumps(payload).encode() if payload is not None else None,headers={'Content-Type':'application/json','Cookie':cookie,**(headers or {})})
        try:r=urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:r=e
        return r.status,r.read(),r.headers
    def test_auth_import_and_draft(self):
        self.assertEqual(self.request('/api/state')[0],401)
        status,_,headers=self.request('/api/login',{'password':'test-password-long'})
        self.assertEqual(status,200);cookie=headers['Set-Cookie'].split(';')[0]
        p=self.payload('name,phone,consent\nArta,0691234567,yes')
        self.assertEqual(json.loads(self.request('/api/import',p,cookie)[1])['imported'],1)
        self.assertEqual(json.loads(self.request('/api/import',p,cookie)[1])['imported'],0)
        self.assertEqual(self.request('/api/campaign',{'name':'Draft','repeat':'once','body':'Hello'},cookie)[0],200)
        self.assertEqual(self.request('/api/campaign',{'name':'Live','repeat':'once','schedule':True},cookie)[0],400)
        self.assertEqual(self.request('/api/settings',{},cookie,{'Origin':'https://evil.example'})[0],403)
        server.settings_save({'token':'secret-token'})
        self.assertNotIn(b'secret-token',self.request('/api/state',cookie=cookie)[1])
    def test_webhook_signature_stop_and_status(self):
        server.settings_save({'app_secret':'test-secret'})
        with server.connect() as c:
            c.execute("INSERT INTO contacts(phone,consent) VALUES('+355691234567',1)")
            c.execute("INSERT INTO deliveries(message_id,status) VALUES('m1','accepted')")
        p={'entry':[{'changes':[{'value':{'messages':[{'from':'355691234567','text':{'body':'NDALO'}}],'statuses':[{'id':'m1','status':'read'}]}}]}]}
        self.assertEqual(self.request('/webhook',p)[0],403)
        sig='sha256='+hmac.new(b'test-secret',json.dumps(p).encode(),hashlib.sha256).hexdigest()
        self.assertEqual(self.request('/webhook',p,headers={'X-Hub-Signature-256':sig})[0],200)
        with server.connect() as c:
            self.assertEqual(c.execute('SELECT unsubscribed FROM contacts').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT status FROM deliveries').fetchone()[0],'read')
    def test_webhook_logging_and_verification_messages(self):
        import io,contextlib
        server.settings_save({'app_secret':'test-secret','verify_token':'right-token'})
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(self.request('/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=1')[0],403)
            code,body,_=self.request('/webhook?hub.mode=subscribe&hub.verify_token=right-token&hub.challenge=777')
            self.assertEqual((code,body),(200,b'777'))
            self.assertEqual(self.request('/webhook',{'entry':[]})[0],403)
        out=buf.getvalue()
        self.assertIn('REJECTED',out);self.assertIn('accepted',out);self.assertIn('signature does not match',out)
        self.assertNotIn('right-token',out);self.assertNotIn('test-secret',out)
    def test_login_throttle_and_secure_cookie_behind_https_proxy(self):
        server._failed_logins.clear()
        original_sleep=server.time.sleep
        server.time.sleep=lambda _:None
        try:
            status,_,headers=self.request('/api/login',{'password':'test-password-long'},headers={'X-Forwarded-Proto':'https'})
            self.assertEqual(status,200);self.assertIn('Secure',headers['Set-Cookie'])
            status,_,headers=self.request('/api/login',{'password':'test-password-long'})
            self.assertEqual(status,200);self.assertNotIn('Secure',headers['Set-Cookie'])
            for _ in range(8):self.assertEqual(self.request('/api/login',{'password':'wrong-password-guess'})[0],401)
            self.assertEqual(self.request('/api/login',{'password':'wrong-password-guess'})[0],429)
            self.assertEqual(self.request('/api/login',{'password':'test-password-long'})[0],429)
            server._failed_logins[:]=[time.time()-700 for _ in range(8)]
            self.assertEqual(self.request('/api/login',{'password':'test-password-long'})[0],200)
        finally:
            server.time.sleep=original_sleep;server._failed_logins.clear()
    def test_wrong_password_does_not_hold_the_global_lock(self):
        server._failed_logins.clear()
        self.request('/api/login',{'password':'test-password-long'})
        started=time.time();acquired=[]
        def probe():
            time.sleep(0.3)
            with server.LOCK:acquired.append(time.time()-started)
        threading.Thread(target=probe).start()
        self.assertEqual(self.request('/api/login',{'password':'wrong-password-guess'})[0],401)
        time.sleep(0.2)
        self.assertTrue(acquired and acquired[0]<0.9,acquired)
        server._failed_logins.clear()
    def test_live_test_message_uses_approved_template_and_tracks_result(self):
        server.settings_save({'verified':'yes','phone_id':'123'})
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,consent) VALUES('Arta','+355691234567',1)")
        server.SESSIONS.add('test-session')
        original_graph,original_templates=server.graph,server.templates
        calls=[]
        server.templates=lambda:[{'name':'approved','language':'sq','status':'APPROVED','supported':True,'body':'Hi {{1}}'}]
        server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.test'}]})
        try:
            code,body,_=self.request('/api/test/send',{'phone':'0691234567','template':'approved','language':'sq'},'session=test-session')
            self.assertEqual(code,200);self.assertEqual(json.loads(body)['status'],'accepted');self.assertEqual(len(calls),1)
            self.assertEqual(self.request('/api/test/send',{'phone':'0681234567','template':'approved','language':'sq'},'session=test-session')[0],400)
        finally:server.graph,server.templates=original_graph,original_templates
        with server.connect() as c:self.assertEqual(c.execute('SELECT status FROM deliveries').fetchone()[0],'accepted')

if __name__=='__main__':unittest.main()

class ConversationTests(HttpTests):
    cookie='session=conv-session'
    def setUp(self):
        super().setUp();server.SESSIONS.add('conv-session')
        server.settings_save({'app_secret':'test-secret','verified':'yes','phone_id':'123'})
    def inbound(self,text='Përshëndetje',wa_id='wamid.in1',ts=None,frm='355691234567',kind='text'):
        msg={'from':frm,'id':wa_id,'timestamp':str(int(ts or time.time())),'type':kind}
        msg['text']={'body':text} if kind=='text' else {}
        p={'entry':[{'changes':[{'field':'messages','value':{'contacts':[{'wa_id':frm,'profile':{'name':'Arta K'}}],'messages':[msg]}}]}]}
        raw=json.dumps(p).encode()
        sig='sha256='+hmac.new(b'test-secret',raw,hashlib.sha256).hexdigest()
        return self.request('/webhook',p,headers={'X-Hub-Signature-256':sig})[0]
    def get(self,path): return json.loads(self.request(path,cookie=self.cookie)[1])
    def post(self,path,payload): 
        code,body,_=self.request(path,payload,self.cookie);return code,json.loads(body)
    def test_incoming_messages_are_stored_once_with_profile_name_and_unread(self):
        self.assertEqual(self.inbound(),200);self.assertEqual(self.inbound(),200)
        r=self.get('/api/conversations')
        self.assertEqual(len(r['conversations']),1);c=r['conversations'][0]
        self.assertEqual((c['name'],c['unread'],c['window'],c['phone']),('Arta K',1,True,'+355691234567'))
        self.assertEqual(self.get('/api/state')['unread'],1)
        self.assertEqual(self.post('/api/conversations/read',{'phone':'+355691234567'})[0],200)
        self.assertEqual(self.get('/api/state')['unread'],0)
    def test_mark_all_as_read_clears_every_unread_badge_and_sends_nothing(self):
        self.inbound();self.inbound(wa_id='wamid.two')
        self.assertGreaterEqual(self.get('/api/state')['unread'],1)
        sent=[];real=server.graph;server.graph=lambda *a,**k:sent.append(a) or {}
        try: code,r=self.post('/api/conversations/read',{'all':True})
        finally: server.graph=real
        self.assertEqual(code,200);self.assertGreaterEqual(r['marked'],1);self.assertEqual(sent,[])           # nothing goes to WhatsApp
        self.assertEqual(self.get('/api/state')['unread'],0)
        self.assertEqual(self.post('/api/conversations/read',{'all':True})[1]['marked'],0)
        self.assertEqual(len(self.get('/api/conversations')['conversations']),1)                              # the chats themselves stay
    def test_contact_name_wins_and_media_gets_a_label(self):
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,consent) VALUES('Arta Contact','+355691234567',1)")
        self.inbound(kind='image',wa_id='wamid.img')
        c=self.get('/api/conversations')['conversations'][0]
        self.assertEqual(c['name'],'Arta Contact');self.assertEqual(c['preview'],'[Photo]')
    def test_reply_inside_window_sends_text_and_is_stored(self):
        self.inbound()
        original=server.graph;calls=[]
        server.graph=lambda path,payload:(calls.append((path,payload)) or {'messages':[{'id':'wamid.out1'}]})
        try:code,body=self.post('/api/conversations/reply',{'phone':'+355691234567','text':'  Faleminderit!  '})
        finally:server.graph=original
        self.assertEqual(code,200);self.assertEqual(calls[0][0],'123/messages')
        self.assertEqual(calls[0][1]['type'],'text');self.assertEqual(calls[0][1]['to'],'355691234567');self.assertEqual(calls[0][1]['text']['body'],'Faleminderit!')
        t=self.get('/api/thread?phone=%2B355691234567')
        self.assertEqual([m['direction'] for m in t['messages']],['in','out']);self.assertEqual(t['messages'][1]['status'],'accepted')
        # delivery receipts for the reply update the stored message
        p={'entry':[{'changes':[{'value':{'statuses':[{'id':'wamid.out1','status':'delivered','recipient_id':'355691234567'}]}}]}]}
        raw=json.dumps(p).encode();sig='sha256='+hmac.new(b'test-secret',raw,hashlib.sha256).hexdigest()
        self.request('/webhook',p,headers={'X-Hub-Signature-256':sig})
        self.assertEqual(self.get('/api/thread?phone=%2B355691234567')['messages'][1]['status'],'delivered')
    def test_reply_refused_after_24_hours(self):
        self.inbound(ts=time.time()-25*3600)
        t=self.get('/api/thread?phone=%2B355691234567');self.assertFalse(t['window']['open'])
        original=server.graph;server.graph=lambda *a:self.fail('must not call Meta')
        try:code,body=self.post('/api/conversations/reply',{'phone':'+355691234567','text':'hello'})
        finally:server.graph=original
        self.assertEqual(code,400);self.assertIn('24-hour',body['error'])
    def test_window_reopens_when_customer_writes_again(self):
        self.inbound(ts=time.time()-30*3600,wa_id='old');self.assertFalse(self.get('/api/conversations')['conversations'][0]['window'])
        self.inbound(wa_id='new');self.assertTrue(self.get('/api/conversations')['conversations'][0]['window'])
    def test_reply_refused_for_unknown_people_unsubscribed_and_empty(self):
        original=server.graph;server.graph=lambda *a:self.fail('must not call Meta')
        try:
            self.assertEqual(self.post('/api/conversations/reply',{'phone':'+355691234567','text':'hi'})[0],400)
            self.inbound(text='NDALO')
            code,body=self.post('/api/conversations/reply',{'phone':'+355691234567','text':'hi'});self.assertEqual(code,400);self.assertIn('stop',body['error'])
            with server.connect() as c:c.execute("INSERT OR REPLACE INTO contacts(phone,name,consent,unsubscribed) VALUES('+355691234567','A',1,1)")
            self.assertIn('stop',self.post('/api/conversations/reply',{'phone':'+355691234567','text':'hi'})[1]['error'])
            self.inbound(wa_id='w2',frm='355681234567')
            self.assertEqual(self.post('/api/conversations/reply',{'phone':'+355681234567','text':'   '})[0],400)
            self.assertEqual(self.post('/api/conversations/reply',{'phone':'+355681234567','text':'x'*5000})[0],400)
        finally:server.graph=original
    def test_failed_send_is_recorded_and_reported(self):
        self.inbound()
        def boom(*a): raise ValueError('(#131047) Re-engagement message')
        original=server.graph;server.graph=boom
        try:code,body=self.post('/api/conversations/reply',{'phone':'+355691234567','text':'hi'})
        finally:server.graph=original
        self.assertEqual(code,400);self.assertIn('131047',body['error'])
        self.assertEqual(self.get('/api/thread?phone=%2B355691234567')['messages'][-1]['status'],'failed')
    def test_campaign_message_appears_in_thread_and_requires_login(self):
        with server.connect() as c:
            c.execute("INSERT INTO contacts(id,name,phone,consent) VALUES(1,'Arta','+355691234567',1)")
            c.execute("INSERT INTO campaigns(id,name,body) VALUES(1,'C','Hi {{1}}!')")
            c.execute("INSERT INTO deliveries(campaign,contact,phone,status,created) VALUES(1,1,'+355691234567','delivered',?)",((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),))
        self.inbound(text='Po, faleminderit')
        bodies=[m['body'] for m in self.get('/api/thread?phone=%2B355691234567')['messages']]
        self.assertEqual(bodies,['Hi Arta!','Po, faleminderit'])
        self.assertEqual(self.request('/api/conversations')[0],401)

class ConsentTests(ConversationTests):
    def contacts(self): return {c['phone']:c for c in self.get('/api/state')['contacts']}
    def test_opt_out_detection_is_generous_but_not_for_long_sentences(self):
        for t in ['STOP','Ndalo!','ndalo ju lutem','Mos më shkruaj më','Unsubscribe','Çregjistrohu','mos me shkruani']: self.assertTrue(server.is_opt_out(t),t)
        for t in ['Po, më intereson','Faleminderit, a mund ta ndalojmë porosinë e dytë deri nesër','Stoli i ri','','Dy kuti']: self.assertFalse(server.is_opt_out(t),t)
    def test_unknown_sender_becomes_pending_and_stop_from_unknown_is_recorded(self):
        self.inbound(text='Përshëndetje')
        c=self.contacts()['+355691234567'];self.assertEqual((c['status'],c['name'],c['tag'],c['last_reply'] is not None),('pending','Arta K','Inbound',True))
        self.inbound(text='NDALO',wa_id='s',frm='355682222222')
        self.assertEqual(self.contacts()['+355682222222']['status'],'opted_out')
        self.assertEqual(self.get('/api/conversations')['conversations'][0]['status'] in ('pending','opted_out'),True)
    def test_replying_does_not_opt_anyone_in_and_stop_opts_out_an_opted_in_contact(self):
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Arta','+355691234567','Clients',1)")
        self.inbound(text='Po, faleminderit');self.assertEqual(self.contacts()['+355691234567']['status'],'opted_in')
        self.inbound(text='Ndalo',wa_id='x');self.assertEqual(self.contacts()['+355691234567']['status'],'opted_out')
        self.inbound(text='Përshëndetje prap',wa_id='y');self.assertEqual(self.contacts()['+355691234567']['status'],'opted_out')
    def test_manual_status_changes(self):
        self.inbound();cid=self.contacts()['+355691234567']['id']
        self.assertEqual(self.post('/api/contact/status',{'id':cid,'status':'opted_in'})[0],200);self.assertEqual(self.contacts()['+355691234567']['status'],'opted_in')
        self.post('/api/contact/status',{'id':cid,'status':'opted_out'});self.assertEqual(self.contacts()['+355691234567']['status'],'opted_out')
        self.post('/api/contact/status',{'id':cid,'status':'opted_in'});self.assertEqual(self.contacts()['+355691234567']['status'],'opted_in')
        self.assertEqual(self.post('/api/contact/status',{'id':cid,'status':'bogus'})[0],400);self.assertEqual(self.post('/api/contact/status',{'id':999,'status':'pending'})[0],400)
        self.assertEqual(self.get('/api/thread?phone=%2B355691234567')['status'],'opted_in')
    def test_import_upgrades_pending_but_never_resubscribes_opted_out(self):
        self.inbound();self.inbound(text='stop',wa_id='z',frm='355682222222')
        p=self.payload('name,phone,consent\nArta,0691234567,yes\nBesnik,0682222222,yes\n');p['consent']=True
        self.assertEqual(self.post('/api/import',p)[1]['imported'],1)
        c=self.contacts();self.assertEqual((c['+355691234567']['status'],c['+355682222222']['status']),('opted_in','opted_out'))
        self.assertEqual(c['+355691234567']['name'],'Arta K')
    def test_audiences_only_include_opted_in_people_who_replied(self):
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Silent','+355690000001','Clients',1)")
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Recent','+355690000002','Clients',1)")
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Old','+355690000003','Clients',1)")
        self.inbound(frm='355690000002',wa_id='a');self.inbound(frm='355690000003',wa_id='b',ts=time.time()-30*3600);self.inbound(frm='355690000009',wa_id='c')
        with server.connect() as c:
            names=lambda tag:sorted(r['name'] for r in server.audience_contacts(c,tag))
            self.assertEqual(names('All contacts'),['Old','Recent','Silent']);self.assertEqual(names('Clients'),['Old','Recent','Silent'])
            self.assertEqual(names(server.AUD_REPLIED),['Old','Recent']);self.assertEqual(names(server.AUD_RECENT),['Recent'])
    def test_scheduling_a_replied_audience_campaign(self):
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Recent','+355690000002','Clients',1)")
        original=server.templates;server.templates=lambda:[{'name':'t','language':'sq','status':'APPROVED','supported':True,'body':'Hi {{1}}'}]
        future=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        try:
            body={'name':'C','repeat':'once','schedule':True,'template':'t','language':'sq','tag':server.AUD_REPLIED,'next_run':future}
            self.assertEqual(self.post('/api/campaign',body)[0],400)
            self.inbound(frm='355690000002')
            self.assertEqual(self.post('/api/campaign',body)[0],200)
        finally:server.templates=original
    def test_old_messages_from_strangers_are_backfilled_as_contacts_on_startup(self):
        with server.connect() as c:
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,body,created) VALUES('o1','+355691111111','Old Friend','in','Mirëdita',?)",(server.now(),))
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,body,created) VALUES('o2','+355692222222','Quit','in','NDALO',?)",(server.now(),))
        server.init();c=self.contacts()
        self.assertEqual((c['+355691111111']['status'],c['+355692222222']['status']),('pending','opted_out'))

class ListTests(ConversationTests):
    """Lists: named groups of people. A person can be in many lists; campaigns can target a list."""
    def person(self,name,phone,consent=1,unsub=0,tag='Clients'):
        with server.connect() as c: return c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed,created,source) VALUES(?,?,?,?,?,?,'import')",(name,phone,tag,consent,unsub,server.now())).lastrowid
    def lists(self): return {l['name']:l for l in self.get('/api/state')['lists']}
    def contacts(self): return {c['phone']:c for c in self.get('/api/state')['contacts']}
    def future(self): return (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
    def test_creating_a_list_checks_the_name(self):
        self.assertEqual(self.lists(),{})
        code,r=self.post('/api/list/create',{'name':'  Restaurants  '});self.assertEqual(code,200);self.assertEqual(r['name'],'Restaurants')
        self.assertEqual(self.post('/api/list/create',{'name':'   '})[0],400)
        code,r=self.post('/api/list/create',{'name':'RESTAURANTS'});self.assertEqual(code,400);self.assertIn('already',r['error'])
        self.assertEqual(self.post('/api/list/create',{'name':'Café'})[0],200);self.assertEqual(self.post('/api/list/create',{'name':'cafe'})[0],400)   # accents and capitals are ignored
        self.assertEqual(self.post('/api/list/create',{'name':'x'*200})[0],200);self.assertEqual(max(len(n) for n in self.lists()),60)
        self.assertEqual(list(self.lists())[:2],['Café','Restaurants'])                                                                   # alphabetical
    def test_adding_and_removing_people(self):
        a=self.person('Arta','+355690000001');b=self.person('Besa','+355690000002');c=self.person('Gent','+355690000003',consent=0)
        lid=self.post('/api/list/create',{'name':'Hotels','contact_ids':[a]})[1]['id']
        code,r=self.post('/api/list/add',{'id':lid,'contact_ids':[a,b,c,b]});self.assertEqual((code,r['added']),(200,2))                 # Arta was already in it
        self.assertEqual(self.post('/api/list/add',{'id':lid,'contact_ids':[a,b]})[1]['added'],0)
        l=self.lists()['Hotels'];self.assertEqual((l['people'],l['opted_in']),(3,2))                                                      # Gent has not opted in
        st=self.contacts();self.assertEqual(st['+355690000001']['lists'],[lid]);self.assertEqual(st['+355690000003']['lists'],[lid])
        self.assertEqual(self.post('/api/list/remove',{'id':lid,'contact_ids':[b,a]})[1]['removed'],2)
        self.assertEqual(self.post('/api/list/remove',{'id':lid,'contact_ids':[b]})[1]['removed'],0)
        self.assertEqual(self.lists()['Hotels']['people'],1);self.assertEqual(self.contacts()['+355690000001']['lists'],[])
        for bad in ([],None,['x'],'7'): self.assertEqual(self.post('/api/list/add',{'id':lid,'contact_ids':bad})[0],400,bad)
        self.assertEqual(self.post('/api/list/add',{'id':lid,'contact_ids':[9999]})[0],400)
        self.assertEqual(self.post('/api/list/add',{'id':9999,'contact_ids':[a]})[0],400);self.assertEqual(self.post('/api/list/remove',{'id':9999,'contact_ids':[a]})[0],400)
    def test_a_person_can_be_in_several_lists_and_add_by_name_reuses_or_creates(self):
        a=self.person('Arta','+355690000001')
        self.post('/api/list/add',{'name':'VIP','contact_ids':[a]});self.post('/api/list/add',{'name':'vip','contact_ids':[a]});self.post('/api/list/add',{'name':'Bakers','contact_ids':[a]})
        self.assertEqual(sorted(self.lists()),['Bakers','VIP']);self.assertEqual(len(self.contacts()['+355690000001']['lists']),2)
        self.assertEqual(self.post('/api/list/add',{'name':'  ','contact_ids':[a]})[0],400)
    def test_renaming_and_deleting_keeps_the_people(self):
        a=self.person('Arta','+355690000001');one=self.post('/api/list/create',{'name':'One','contact_ids':[a]})[1]['id'];two=self.post('/api/list/create',{'name':'Two'})[1]['id']
        code,r=self.post('/api/list/update',{'id':two,'name':'one'});self.assertEqual(code,400);self.assertIn('already',r['error'])
        self.assertEqual(self.post('/api/list/update',{'id':one,'name':'ONE renamed'})[0],200);self.assertEqual(self.post('/api/list/update',{'id':one,'name':'ONE renamed'})[0],200)
        self.assertEqual(self.post('/api/list/update',{'id':one,'name':''})[0],400);self.assertEqual(self.post('/api/list/update',{'id':999,'name':'x'})[0],400)
        self.assertEqual(self.lists()['ONE renamed']['people'],1)
        self.assertEqual(self.post('/api/list/delete',{'id':one})[0],200);self.assertEqual(list(self.lists()),['Two'])
        self.assertIn('+355690000001',self.contacts());self.assertEqual(self.contacts()['+355690000001']['lists'],[])
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM list_members').fetchone()[0],0)
        self.assertEqual(self.post('/api/list/delete',{'id':one})[0],400)
    def test_a_list_is_a_campaign_audience_for_opted_in_people_only(self):
        a=self.person('Arta','+355690000001');b=self.person('Besa','+355690000002');c=self.person('Gent','+355690000003',consent=0);d=self.person('Dritan','+355690000004',unsub=1);self.person('Outside','+355690000005')
        lid=self.post('/api/list/create',{'name':'Hotels','contact_ids':[a,c,d]})[1]['id']
        with server.connect() as cn:
            self.assertEqual([r['name'] for r in server.audience_contacts(cn,'list:%d'%lid)],['Arta'])
            self.assertEqual(server.audience_contacts(cn,'list:999'),[]);self.assertEqual(server.audience_contacts(cn,'list:abc'),[])
        original=server.templates;server.templates=lambda:[{'name':'t','language':'sq','status':'APPROVED','supported':True,'body':'Hi {{1}}'}]
        try:
            body={'name':'Hotel offer','repeat':'once','schedule':True,'template':'t','language':'sq','tag':'list:%d'%lid,'next_run':self.future()}
            self.assertEqual(self.post('/api/campaign',{**body,'tag':'list:999'})[0],400)                                              # a list that does not exist
            self.assertEqual(self.post('/api/campaign',{**body,'schedule':False,'tag':'list:999'})[0],400)
            empty=self.post('/api/list/create',{'name':'Empty'})[1]['id'];self.assertEqual(self.post('/api/campaign',{**body,'tag':'list:%d'%empty})[0],400)
            self.assertEqual(self.post('/api/campaign',body)[0],200)
            code,r=self.post('/api/list/delete',{'id':lid});self.assertEqual(code,400);self.assertIn('Hotel offer',r['error'])         # still needed by a scheduled campaign
            cid=[x for x in self.get('/api/state')['campaigns'] if x['name']=='Hotel offer'][0]['id']
            self.assertEqual(self.post('/api/campaign/cancel',{'id':cid})[0],200);self.assertEqual(self.post('/api/list/delete',{'id':lid})[0],200)
        finally: server.templates=original
    def test_the_audience_only_changes_when_the_list_changes(self):
        a=self.person('Arta','+355690000001');b=self.person('Besa','+355690000002');lid=self.post('/api/list/create',{'name':'L','contact_ids':[a]})[1]['id']
        def names():
            with server.connect() as db:
                return [r['name'] for r in server.audience_contacts(db,'list:%d'%lid)]
        self.assertEqual(names(),['Arta']);self.post('/api/list/add',{'id':lid,'contact_ids':[b]});self.assertEqual(sorted(names()),['Arta','Besa'])
        self.post('/api/contact/status',{'id':b,'status':'opted_out'});self.assertEqual(names(),['Arta'])
    def test_new_people_who_write_in_can_join_a_list_automatically(self):
        lid=self.post('/api/list/create',{'name':'WhatsApp'})[1]['id'];self.assertFalse(self.lists()['WhatsApp']['auto'])
        self.assertEqual(self.inbound(frm='355691110001',wa_id='n1'),200);self.assertEqual(self.contacts()['+355691110001']['lists'],[])
        self.assertEqual(self.post('/api/list/update',{'id':lid,'name':'WhatsApp','auto':True})[0],200);self.assertTrue(self.lists()['WhatsApp']['auto'])
        self.assertEqual(self.inbound(frm='355691110002',wa_id='n2'),200);self.assertEqual(self.contacts()['+355691110002']['lists'],[lid])
        self.assertEqual(self.inbound(frm='355691110002',wa_id='n3'),200);self.assertEqual(self.lists()['WhatsApp']['people'],1)       # same person again
        self.assertEqual(self.contacts()['+355691110001']['lists'],[])                                                                    # earlier people are not touched
        other=self.post('/api/list/create',{'name':'Other'})[1]['id'];self.post('/api/list/update',{'id':other,'name':'Other','auto':True})
        self.assertEqual([l['name'] for l in self.get('/api/state')['lists'] if l['auto']],['Other'])                                     # only one list is automatic
        self.post('/api/list/update',{'id':lid,'name':'WhatsApp','auto':False});self.assertTrue(self.lists()['Other']['auto'])             # switching off another list changes nothing
        self.post('/api/list/update',{'id':other,'name':'Other','auto':False});self.inbound(frm='355691110003',wa_id='n4');self.assertEqual(self.contacts()['+355691110003']['lists'],[])
        self.post('/api/list/update',{'id':lid,'name':'WhatsApp','auto':True});self.post('/api/list/delete',{'id':lid})
        self.inbound(frm='355691110004',wa_id='n5');self.assertEqual(self.contacts()['+355691110004']['lists'],[]);self.assertFalse(any(l['auto'] for l in self.get('/api/state')['lists']))
    def test_opting_out_through_a_stop_message_keeps_list_membership(self):
        lid=self.post('/api/list/create',{'name':'L'})[1]['id'];self.post('/api/list/update',{'id':lid,'name':'L','auto':True})
        self.inbound(text='STOP',frm='355691110009',wa_id='s1');st=self.contacts()['+355691110009'];self.assertEqual((st['status'],st['lists']),('opted_out',[lid]))
        with server.connect() as c: self.assertEqual(server.audience_contacts(c,'list:%d'%lid),[])
    def test_import_puts_people_in_the_lists_named_in_the_file_and_the_chosen_one(self):
        self.inbound(frm='355691110001',wa_id='p1')                                                                                          # already known, still pending
        p=self.payload('name,phone,group,consent\nArta,0691234567,VIP; Restaurants,yes\nBesa,0682222222,,yes\nGent,0691110001,restaurants,yes\n');p['list']='  Tirana  '
        r=self.post('/api/import',p)[1];self.assertEqual(r['imported'],3);self.assertEqual(sorted(r['lists']),['Restaurants','Tirana','VIP'])
        c=self.contacts();names={l['id']:l['name'] for l in self.get('/api/state')['lists']}
        of=lambda phone:sorted(names[i] for i in c[phone]['lists'])
        self.assertEqual(of('+355691234567'),['Restaurants','Tirana','VIP']);self.assertEqual(of('+355682222222'),['Tirana']);self.assertEqual(of('+355691110001'),['Restaurants','Tirana'])
        self.assertEqual(c['+355682222222']['tag'],'Clients');self.assertEqual(c['+355691234567']['tag'],'VIP; Restaurants')                 # the old group text is kept as it was
        self.assertEqual(self.lists()['Tirana']['people'],3)
        p2=self.payload('phone,consent\n0699999999,yes\n');p2['list']='   ';r=self.post('/api/import',p2)[1];self.assertEqual(r['lists'],[])    # a blank list name means no list
    def test_preview_shows_which_lists_a_row_will_join(self):
        r=self.post('/api/import/preview',self.payload('name,phone,group,consent\nArta,0691234567,VIP;Cafes,yes\n'))[1]
        self.assertEqual(r['contacts'][0]['lists'],['VIP','Cafes']);self.assertEqual(self.lists(),{})                                       # a preview never creates anything
    def test_old_groups_become_lists_once_and_inbound_people_do_not(self):
        self.person('A','+355690000001',tag='VIP');self.person('B','+355690000002',tag='vip');self.person('C','+355690000003',tag='Inbound');self.person('D','+355690000004',tag='Clients');self.person('E','+355690000005',tag='')
        with server.connect() as c: c.execute("DELETE FROM settings WHERE key='lists_seeded'")
        server.init();ls=self.lists();self.assertEqual(sorted(ls),['Clients','VIP']);self.assertEqual((ls['VIP']['people'],ls['Clients']['people']),(2,1))
        self.post('/api/list/delete',{'id':ls['VIP']['id']});server.init();self.assertEqual(sorted(self.lists()),['Clients'])               # deleted lists stay deleted
    def test_lists_page_assets_are_wired_up(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('list/create','list/add','list/remove','list/update','list/delete','data-sel-all','chip-btn','combo-input','bindCombo','contact/add','campaign/update','campaign/delete','data-edit-campaign','data-cancel-campaign','list-search','data-list-view'): self.assertIn(needle,js,needle)
        css=self.request('/style.css')[1].decode()
        for sel in ('.chip-btn','.combo-menu','.lists-rail','.rail-item','.lists-toggle',':root[data-theme=dark] .rail-item',':root[data-theme=pink] .rail-item'): self.assertIn(sel,css,sel)
        self.assertNotIn('.list-chip',css)                                   # the old row of chips is gone: lists live in a scrolling, searchable panel now

    # ---- deleting a list can delete its people ----
    def _msg(self,phone,body='Hello',direction='in'):
        with server.connect() as c: c.execute("INSERT INTO messages(wa_id,phone,name,direction,body,created) VALUES(?,?,'X',?,?,?)",('w'+phone+body,phone,direction,body,server.now()))
    def _setup_delete(self,off=0):
        ph=lambda n:'+3556900%05d'%(off+n);s=str(off) if off else ''
        a=self.person('Arta',ph(1));b=self.person('Besa',ph(2));c=self.person('Gent',ph(3));d=self.person('Dritan',ph(4),unsub=1)
        e=self.person('Elda',ph(5));f=self.person('Fatos',ph(6),unsub=1)
        hotels=self.post('/api/list/create',{'name':'Hotels'+s,'contact_ids':[a,b,c,d,e,f]})[1]['id'];vip=self.post('/api/list/create',{'name':'VIP'+s,'contact_ids':[b,c,f]})[1]['id']
        return dict(a=a,b=b,c=c,d=d,e=e,f=f,hotels=hotels,vip=vip)
    def test_the_delete_preview_separates_people_only_here_from_people_in_other_lists(self):
        x=self._setup_delete();code,r=self.post('/api/list/delete-preview',{'id':x['hotels']});self.assertEqual(code,200)
        self.assertEqual((r['name'],r['people'],r['only']['count'],r['only']['opted_out'],r['shared_total']),('Hotels',6,3,1,3))
        sh={p['phone']:p for p in r['shared']};self.assertEqual(sh['+355690000002']['lists'],['VIP']);self.assertEqual(sh['+355690000006']['status'],'opted_out')
        self.assertEqual(self.post('/api/list/delete-preview',{'id':9999})[0],400)
    def test_deleting_with_people_removes_only_the_people_in_no_other_list_and_never_touches_messages(self):
        x=self._setup_delete()
        for ph in ('+355690000001','+355690000005','+355690000002'): self._msg(ph)
        code,r=self.post('/api/list/delete',{'id':x['hotels'],'people':'delete'});self.assertEqual(code,200);self.assertEqual((r['deleted'],r['kept'],r['kept_opted_out']),(2,4,1))
        ph=self.contacts();self.assertNotIn('+355690000001',ph);self.assertNotIn('+355690000005',ph)             # only in Hotels: deleted
        for keep in ('+355690000002','+355690000003','+355690000006','+355690000004'): self.assertIn(keep,ph,keep)  # in VIP too, or opted out: stay
        self.assertEqual(ph['+355690000002']['lists'],[x['vip']]);self.assertEqual(ph['+355690000004']['lists'],[])
        self.assertEqual(list(self.lists()),['VIP'])
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM messages').fetchone()[0],3)       # every message is still there
        server.init();self.assertNotIn('+355690000001',self.contacts())                                           # start-up does not bring a deleted person back
    def test_people_in_other_lists_are_deleted_entirely_only_when_picked_and_opted_out_are_never_deleted(self):
        x=self._setup_delete()
        code,r=self.post('/api/list/delete',{'id':x['hotels'],'people':'delete','shared_delete':[x['b'],x['f'],'junk',9999]});self.assertEqual(code,200)
        ph=self.contacts();self.assertNotIn('+355690000002',ph);self.assertIn('+355690000003',ph);self.assertIn('+355690000006',ph)   # Besa picked: gone. Gent not picked: stays. Fatos opted out: stays
        self.assertEqual(ph['+355690000003']['lists'],[x['vip']]);self.assertEqual((r['deleted'],r['kept_opted_out']),(3,2))
    def test_deleting_only_the_list_keeps_everyone_and_the_old_call_still_does_that(self):
        x=self._setup_delete();self.assertEqual(self.post('/api/list/delete',{'id':x['hotels'],'people':'keep'})[1]['deleted'],0)
        self.assertEqual(len(self.contacts()),6);self.assertEqual(self.post('/api/list/delete',{'id':x['vip']})[0],200);self.assertEqual(len(self.contacts()),6)
        y=self._setup_delete(100)
        for bad in ('everyone',1,None): 
            if bad is not None: self.assertEqual(self.post('/api/list/delete',{'id':y['hotels'],'people':bad})[0],400,bad)
        self.assertEqual(self.post('/api/list/delete',{'id':y['hotels'],'people':'delete','shared_delete':'x'})[0],400)
        self.assertEqual(len(self.lists()),2+0)
    def test_a_deleted_person_waiting_in_a_send_queue_is_skipped_and_a_scheduled_list_still_blocks_deletion(self):
        x=self._setup_delete()
        with server.connect() as c:
            cid=c.execute("INSERT INTO campaigns(name,kind,body,template,language,tag,repeat,next_run,status,created) VALUES('Q','template','','t','sq','list:%d','once',?,'active',?)"%x['hotels'],(server.now(),server.now())).lastrowid
            c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,?,?,'queued',?)",(cid,'r',x['a'],'+355690000001',server.now()))
            c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,?,?,'queued',?)",(cid,'r',x['b'],'+355690000002',server.now()))
        self.assertEqual(self.post('/api/list/delete',{'id':x['hotels'],'people':'delete'})[0],200)
        with server.connect() as c: st={r['phone']:(r['status'],r['error']) for r in c.execute('SELECT phone,status,error FROM deliveries')}
        self.assertEqual(st['+355690000001'],('skipped','Contact deleted'));self.assertEqual(st['+355690000002'][0],'queued')
        z=self._setup_delete(200)
        with server.connect() as c: c.execute("INSERT INTO campaigns(name,kind,body,template,language,tag,repeat,next_run,status,created) VALUES('Later','template','','t','sq','list:%d','once',?,'scheduled',?)"%z['hotels'],(server.now(),server.now()))
        code,r=self.post('/api/list/delete',{'id':z['hotels'],'people':'delete'});self.assertEqual(code,400);self.assertEqual(len([p for p in self.contacts() if p.startswith('+3556900002')]),6)
    def test_the_delete_dialog_is_wired_up(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('list/delete-preview','shared_delete','deleteListFlow','data-del-all','Delete the list and its people','Delete only the list'): self.assertIn(needle,js,needle)


class FreeTextCampaignTests(ConversationTests):
    def test_free_text_campaign_only_for_recent_audience_and_checks_window_at_send(self):
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Recent','+355690000002','Clients',1)")
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Old','+355690000003','Clients',1)")
        self.inbound(frm='355690000002',wa_id='a')
        future=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        body={'name':'F','repeat':'once','schedule':True,'template':'','language':'sq','body':'Përshëndetje {{1}}, porosia u nis.','tag':'Clients','next_run':future}
        self.assertEqual(self.post('/api/campaign',body)[0],400)                       # wrong audience
        self.assertEqual(self.post('/api/campaign',{**body,'tag':server.AUD_RECENT,'body':'  '})[0],400)  # empty text
        self.assertEqual(self.post('/api/campaign',{**body,'tag':server.AUD_RECENT})[0],200)
        with server.connect() as c: c.execute("UPDATE campaigns SET next_run=?",((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),))
        # Old person's window closes before the send happens: both are queued, then re-checked.
        self.inbound(frm='355690000003',wa_id='b')
        with server.connect() as c: c.execute("UPDATE messages SET created=? WHERE wa_id='b'",((datetime.now(timezone.utc)-timedelta(hours=30)).isoformat(),))
        calls=[];original=server.graph
        server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.f1'}]})
        try:
            for _ in range(4): server.tick()
        finally:server.graph=original
        self.assertEqual(len(calls),1);self.assertEqual(calls[0]['type'],'text');self.assertEqual(calls[0]['text']['body'],'Përshëndetje Recent, porosia u nis.')
        with server.connect() as c: self.assertEqual(sorted(r[0] for r in c.execute('SELECT status FROM deliveries')),['accepted'])
    def test_free_text_test_message_needs_open_window(self):
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Me','+355691234567','Clients',1)")
        original=server.graph;calls=[];server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.t'}]})
        try:
            self.assertEqual(self.post('/api/test/send',{'phone':'0691234567','body':'Hi'})[0],400)
            self.inbound()
            code,r=self.post('/api/test/send',{'phone':'0691234567','body':'Hi {{1}}'})
        finally:server.graph=original
        self.assertEqual((code,r['status'],calls[0]['type'],calls[0]['text']['body']),(200,'accepted','text','Hi Me'))

class SenderTests(ConversationTests):
    def setUp(self):
        super().setUp();server.settings_save({'token':'shared-token','verify_token':'vt','version':'v25.0','phone_id':'123','business_name':'Alpha'})
    def api(self,path,payload=None,sender='main'):
        code,body,_=self.request(path,payload,self.cookie,{'X-Sender':sender});return code,json.loads(body)
    def add_beta(self):
        code,r=self.api('/api/senders',{'name':'Beta','phone_id':'222','waba':'999'});self.assertEqual(code,200);return r['id']
    def hook(self,phone_number_id,text,frm='355691234567',wa='w1'):
        p={'entry':[{'changes':[{'field':'messages','value':{'metadata':{'phone_number_id':phone_number_id},'contacts':[{'wa_id':frm,'profile':{'name':'Klient'}}],'messages':[{'from':frm,'id':wa,'timestamp':str(int(time.time())),'type':'text','text':{'body':text}}]}}]}]}
        raw=json.dumps(p).encode();sig='sha256='+hmac.new(b'test-secret',raw,hashlib.sha256).hexdigest()
        return self.request('/webhook',p,headers={'X-Hub-Signature-256':sig})[0]
    def test_adding_a_sender_validates_and_lists_it(self):
        self.assertEqual(self.api('/api/senders',{'name':'','phone_id':'1','waba':'2'})[0],400)
        self.assertEqual(self.api('/api/senders',{'name':'X','phone_id':'abc','waba':'2'})[0],400)
        sid=self.add_beta();self.assertEqual(sid,'beta')
        self.assertEqual(self.add_beta(),'beta-2')
        names=[x['name'] for x in self.api('/api/state')[1]['senders']];self.assertEqual(names[:2],['Alpha','Beta'])
    def test_a_sending_number_can_be_renamed(self):
        sid=self.add_beta()
        code,r=self.api('/api/senders/update',{'id':sid,'name':'  Beta Bakery  '});self.assertEqual(code,200);self.assertFalse(r['reverify'])
        names=[x['name'] for x in self.api('/api/state')[1]['senders']];self.assertEqual(names,['Alpha','Beta Bakery'])
        self.assertEqual(self.api('/api/state',sender=sid)[1]['settings']['business_name'],'Beta Bakery')
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'Beta'},sender=sid)[0],200)      # works from any selected sender
        self.assertEqual([x['name'] for x in self.api('/api/state')[1]['senders']],['Alpha','Beta'])
    def test_renaming_keeps_ids_verification_and_data(self):
        sid=self.add_beta()
        with server.use_db(server.sender_path(sid)):
            server.settings_save({'verified':'yes','display_phone':'+355 69 123 4567'})
            with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Klient','+355690000002','Clients',1)")
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'Beta'})[0],200)
        st=self.api('/api/state',sender=sid)[1]
        self.assertEqual(st['settings']['phone_id'],'222');self.assertEqual(st['settings']['verified'],'yes');self.assertEqual(len(st['contacts']),1)
        row=[x for x in self.api('/api/state')[1]['senders'] if x['id']==sid][0];self.assertEqual(row['phone'],'+355 69 123 4567')
        self.assertEqual(self.hook('222','Përshëndetje',wa='e1'),200)         # webhook routing still works after the rename
        self.assertEqual([c['preview'] for c in self.api('/api/conversations',sender=sid)[1]['conversations']],['Përshëndetje'])
    def test_the_main_number_can_be_renamed_too(self):
        sid=self.add_beta()
        self.assertEqual(self.api('/api/senders/update',{'id':'main','name':'Alpha Store'})[0],200)
        self.assertEqual([x['name'] for x in self.api('/api/state')[1]['senders']],['Alpha Store','Beta'])
        self.assertEqual(self.api('/api/state')[1]['settings']['phone_id'],'123')
    def test_rename_rejects_bad_input(self):
        sid=self.add_beta()
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'   '})[0],400)
        self.assertEqual(self.api('/api/senders/update',{'id':'ghost','name':'Ghost'})[0],400)
        code,r=self.api('/api/senders/update',{'id':sid,'name':' alpha '});self.assertEqual(code,400);self.assertIn('already',r['error'])
        code,r=self.api('/api/senders/update',{'id':'main','name':'BÉTA'});self.assertEqual(code,400)
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'x'*200})[0],200)
        self.assertEqual(len([x for x in self.api('/api/state')[1]['senders'] if x['id']==sid][0]['name']),60)
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'Beta'})[0],200)               # keeping your own name is fine
        self.assertEqual(self.api('/api/senders/update',{'name':'Beta'})[0],400)
    def test_changing_ids_validates_and_asks_for_a_new_verification(self):
        sid=self.add_beta()
        with server.use_db(server.sender_path(sid)): server.settings_save({'verified':'yes'})
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'Beta','phone_id':'12a'})[0],400)
        self.assertEqual(self.api('/api/senders/update',{'id':sid,'name':'Beta','waba':''})[0],400)
        code,r=self.api('/api/senders/update',{'id':sid,'name':'Beta','phone_id':'123'});self.assertEqual(code,400);self.assertIn('Phone Number ID',r['error'])   # main already uses 123
        self.assertEqual(self.api('/api/state',sender=sid)[1]['settings']['verified'],'yes')               # rejected edits change nothing
        code,r=self.api('/api/senders/update',{'id':sid,'name':'Beta','phone_id':'222','waba':'999'});self.assertEqual((code,r['reverify']),(200,False))
        self.assertEqual(self.api('/api/state',sender=sid)[1]['settings']['verified'],'yes')               # same IDs: stays verified
        code,r=self.api('/api/senders/update',{'id':sid,'name':'Beta','phone_id':'333','waba':'888'});self.assertEqual((code,r['reverify']),(200,True))
        st=self.api('/api/state',sender=sid)[1]['settings'];self.assertEqual((st['phone_id'],st['waba'],st['verified']),('333','888','no'))
        self.assertEqual(self.hook('333','Hej',wa='e2'),200);self.assertEqual(len(self.api('/api/conversations',sender=sid)[1]['conversations']),1)
    def test_main_ignores_id_fields_on_rename(self):
        self.assertEqual(self.api('/api/senders/update',{'id':'main','name':'Alpha','phone_id':'999999','waba':'1'})[0],200)
        self.assertEqual(self.api('/api/state')[1]['settings']['phone_id'],'123')
    def test_every_sender_keeps_its_own_lists(self):
        sid=self.add_beta()
        with server.connect() as c: cid=c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Alpha client','+355690000001','Clients',1)").lastrowid
        self.assertEqual(self.api('/api/list/create',{'name':'Restaurants','contact_ids':[cid]})[0],200)
        self.assertEqual([l['name'] for l in self.api('/api/state')[1]['lists']],['Restaurants']);self.assertEqual(self.api('/api/state',sender=sid)[1]['lists'],[])
        self.assertEqual(self.api('/api/list/create',{'name':'Restaurants'},sender=sid)[0],200)                      # the same name is fine on another number
        self.assertEqual(self.api('/api/list/add',{'name':'Cafes','contact_ids':[cid]},sender=sid)[0],400)          # Alpha's contact does not exist at Beta
        self.hook('222','Pyetje',wa='x1');pan=self.api('/api/state',sender=sid)[1]
        self.assertEqual(self.api('/api/list/update',{'id':pan['lists'][0]['id'],'name':'Restaurants','auto':True},sender=sid)[0],200)
        self.hook('222','Pyetje 2',frm='355692222222',wa='x2')
        self.assertEqual([x['lists'] for x in self.api('/api/state',sender=sid)[1]['contacts'] if x['phone']=='+355692222222'],[[pan['lists'][0]['id']]])
        self.assertEqual([l['auto'] for l in self.api('/api/state')[1]['lists']],[False])
    def test_each_sender_has_its_own_contacts_messages_and_settings(self):
        sid=self.add_beta()
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Alpha client','+355690000001','Clients',1)")
        st=self.api('/api/state',sender=sid)[1]
        self.assertEqual(st['contacts'],[]);self.assertEqual(st['settings']['phone_id'],'222');self.assertEqual(st['settings']['business_name'],'Beta')
        self.assertTrue(st['settings']['has_token'] and st['settings']['has_webhook'])   # shared secrets
        self.assertNotIn(b'shared-token',self.request('/api/state',cookie=self.cookie,headers={'X-Sender':sid})[1])
        self.assertEqual(len(self.api('/api/state')[1]['contacts']),1)
        self.assertEqual(self.api('/api/state',sender='nonsense')[1]['settings']['phone_id'],'123')   # unknown id falls back to main
    def test_webhook_is_routed_by_phone_number_id(self):
        sid=self.add_beta()
        self.assertEqual(self.hook('222','Pyetje për Beta',wa='p1'),200);self.assertEqual(self.hook('123','Pyetje për Alpha',wa='r1'),200)
        alpha=self.api('/api/conversations')[1];pan=self.api('/api/conversations',sender=sid)[1]
        self.assertEqual([c['preview'] for c in alpha['conversations']],['Pyetje për Alpha']);self.assertEqual([c['preview'] for c in pan['conversations']],['Pyetje për Beta'])
        self.assertEqual({x['id']:x['unread'] for x in alpha['senders']},{'main':1,'beta':1})
        self.assertEqual(self.api('/api/state',sender=sid)[1]['contacts'][0]['status'],'pending')
    def test_replies_and_stop_stay_with_the_right_sender(self):
        sid=self.add_beta();self.hook('222','Hello',wa='p1');self.hook('123','NDALO',wa='r1')
        original=server.graph;calls=[];server.graph=lambda path,payload:(calls.append(path) or {'messages':[{'id':'wamid.x'}]})
        try:
            self.api('/api/settings',{'phone_id':'123'}) # keeps main as verified? ensure both verified
            with server.use_db(server.sender_path(sid)): server.settings_save({'verified':'yes'})
            code,_=self.api('/api/conversations/reply',{'phone':'+355691234567','text':'Mirë se erdhët'},sender=sid)
            code2,_=self.api('/api/conversations/reply',{'phone':'+355691234567','text':'x'})
        finally:server.graph=original
        self.assertEqual((code,code2),(200,400));self.assertEqual(calls,['222/messages'])
        self.assertEqual(self.api('/api/state',sender=sid)[1]['contacts'][0]['status'],'pending')
    def test_the_sender_loop_sends_each_campaign_from_its_own_number(self):
        sid=self.add_beta()
        for path,pid in ((None,'123'),(server.sender_path(sid),'222')):
            with server.use_db(path):
                server.settings_save({'verified':'yes','phone_id':pid})
                with server.connect() as c:
                    c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('A','+355691234567','T',1)")
                    c.execute("INSERT INTO campaigns(name,body,template,language,tag,repeat,next_run,status) VALUES('C','Hi','t','sq','T','once',?,'scheduled')",((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),))
        calls=[];original=server.graph;server.graph=lambda path,payload:(calls.append(path) or {'messages':[{'id':'wamid.'+path}]})
        try:
            for _ in range(2):
                for path in server.all_paths():
                    with server.use_db(path): server.tick()
        finally:server.graph=original
        self.assertEqual(sorted(calls),['123/messages','222/messages'])

import tpl
JPEG=b'\xff\xd8\xff\xe0'+b'0'*200
PDF=b'%PDF-1.4 '+b'0'*200

class CatalogTests(SenderTests):
    """The product catalogue linked to a WhatsApp number is loaded into Verdant so products can be ticked instead of typed."""
    PNG=b'\x89PNG\r\n\x1a\n'+b'0'*40
    def setUp(self):
        super().setUp();self.calls=[];self.original=server.graph,server.fetch_picture,server.CAT_IMG
        server.CAT_IMG=Path(self.temp.name)/'catimg'
        server._pic_fail.clear()
        self.catalogs=[{'id':'555','name':'Beta catalogue'}]
        server.graph=self.fake_graph
    def tearDown(self):
        server.graph,server.fetch_picture,server.CAT_IMG=self.original;super().tearDown()
    def fake_graph(self,path,payload=None):
        self.calls.append(path)
        if path.startswith('999/product_catalogs'): return {'data':self.catalogs}
        if path.startswith('555/products') or path.startswith('777/products'):
            if 'after=PAGE2' not in path:
                return {'data':[{'retailer_id':'bun','name':'Burger bun','price':'€1.20','image_url':'https://cdn.example/bun.jpg','availability':'in stock','visibility':'published'},
                                {'retailer_id':'','name':'No code'},{'retailer_id':'toast','name':'Toast bread','price':'€2.00','availability':'out of stock'}],
                        'paging':{'cursors':{'after':'PAGE2'},'next':'https://graph.facebook.com/next'}}
            return {'data':[{'retailer_id':'bun','name':'Duplicate'},{'retailer_id':'pizza','name':'Pizza dough','image_url':'https://cdn.example/pizza.jpg'}],'paging':{'cursors':{'after':'END'}}}
        if path.startswith('555?fields=name'): return {'name':'Beta catalogue'}
        if path.startswith('777?fields=name'): return {'name':'Other catalogue'}
        raise ValueError('(#100) unexpected '+path)
    def sync(self,sender='main',**kw): return self.api('/api/catalog/sync',kw,sender=sender)
    def cat(self,sender='main'): return self.api('/api/catalog',sender=sender)[1]
    def test_the_catalogue_linked_to_the_whatsapp_account_is_found_and_loaded(self):
        sid=self.add_beta();code,r=self.sync(sid);self.assertEqual((code,r['count'],r['name']),(200,3,'Beta catalogue'))
        c=self.cat(sid);self.assertEqual([i['id'] for i in c['items']],['bun','toast','pizza'])                                   # two pages, a duplicate and a row without a code are dropped
        self.assertEqual((c['info']['id'],c['info']['name'],c['info']['count']),('555','Beta catalogue',3));self.assertTrue(c['info']['synced'])
        self.assertEqual([i['img'] for i in c['items']],[True,False,True]);self.assertNotIn('cdn.example',json.dumps(c))     # picture addresses stay on this computer
        self.assertEqual(self.api('/api/state',sender=sid)[1]['settings']['catalog_count'],3)
    def test_every_number_has_its_own_catalogue(self):
        sid=self.add_beta();self.sync(sid)
        self.assertEqual(self.cat()['items'],[]);self.assertEqual(len(self.cat(sid)['items']),3)
        self.assertEqual(self.sync()[0],400)                                                    # the first number has no WhatsApp account id, so nothing can be discovered
    def test_several_catalogues_ask_which_one(self):
        sid=self.add_beta();self.catalogs=[{'id':'555','name':'A'},{'id':'777','name':'B'}]
        code,r=self.sync(sid);self.assertEqual(code,200);self.assertEqual([x['id'] for x in r['choose']],['555','777']);self.assertEqual(self.cat(sid)['items'],[])
        code,r=self.sync(sid,catalog_id='777');self.assertEqual((code,r['name']),(200,'Other catalogue'))
        self.catalogs=[];self.calls.clear();self.assertEqual(self.sync(sid)[0],200);self.assertFalse([c for c in self.calls if 'product_catalogs' in c])   # remembered, no need to ask again
    def test_the_catalogue_is_still_found_when_meta_refuses_extra_parameters(self):
        sid=self.add_beta();good=self.fake_graph
        def picky(path,payload=None):
            if path.startswith('999/product_catalogs?'): raise ValueError('(#100) Tried accessing nonexisting field')
            return good(path,payload)
        server.graph=picky;code,r=self.sync(sid);self.assertEqual((code,r['count']),(200,3))
    def test_the_error_says_whether_the_token_or_the_catalogue_access_is_missing(self):
        sid=self.add_beta();state={'scopes':['whatsapp_business_management','whatsapp_business_messaging'],'valid':True,'cats':[]}
        good=self.fake_graph
        def fake(path,payload=None):
            if path.startswith('debug_token'): return {'data':{'scopes':state['scopes'],'is_valid':state['valid'],'granular_scopes':[{'scope':'catalog_management','target_ids':state['cats']}] if state['cats'] else []}}
            if path.startswith('555/products'): raise ValueError('(#200) Requires catalog_management permission')
            return good(path,payload)
        server.graph=fake
        code,r=self.sync(sid,catalog_id='555');self.assertEqual(code,400)                         # a token without the permission: say so, list what it has
        self.assertIn('does not have the “catalog_management” permission',r['error']);self.assertIn('whatsapp_business_messaging',r['error']);self.assertIn('Generate token',r['error'])
        state['scopes'].append('catalog_management');state['cats']=['699052032268440']
        code,r=self.sync(sid,catalog_id='555');self.assertEqual(code,400)                         # the token is fine: the catalogue itself is not shared with the system user
        self.assertIn('has the catalogue permission',r['error']);self.assertIn('Full access',r['error']);self.assertIn('699052032268440',r['error'])
        state['valid']=False;self.assertIn('no longer valid',self.sync(sid,catalog_id='555')[1]['error'])
        state['valid']=True;state['scopes']=['whatsapp_business_management'];self.catalogs=[]
        code,r=self.sync(sid);self.assertIn('catalog_management',r['error'])                      # an empty answer from a token without the permission is the same story
        state['scopes'].append('catalog_management');code,r=self.sync(sid)
        self.assertIn('no catalogue for the WhatsApp account ID saved in Settings (999)',r['error'].replace('Meta lists','Meta lists'));self.assertIn('Catalogue ID',r['error'])
    def test_numbers_also_used_in_the_whatsapp_business_app_are_found_through_the_token(self):
        sid=self.add_beta();good=self.fake_graph;st={'cats':['555','777'],'assigned':[]};calls=[]
        def smb(path,payload=None):
            calls.append(path)
            if path.startswith('999/product_catalogs'): raise ValueError('(#10) This operation can not be performed on SMB business type')
            if path.startswith('debug_token'): return {'data':{'scopes':['catalog_management'],'user_id':'6159','granular_scopes':[{'scope':'catalog_management','target_ids':st['cats']}] if st['cats'] else []}}
            if path.startswith('6159/assigned_product_catalogs'): return {'data':[{'id':i} for i in st['assigned']]}
            if path.startswith('555?fields=name,product_count'): return {'name':'WhatsApp Product Catalog','product_count':12}
            if path.startswith('777?fields=name,product_count'): return {'name':'WhatsApp Product Catalog','product_count':40}
            if path.startswith('888?fields=name,product_count'): raise ValueError('(#200) no access')
            return good(path,payload)
        server.graph=smb
        code,r=self.sync(sid);self.assertEqual(code,200)                                          # two catalogues with the same name: the product counts tell them apart
        self.assertEqual([(x['id'],x['name']) for x in r['choose']],[('555','WhatsApp Product Catalog · 12 products'),('777','WhatsApp Product Catalog · 40 products')]);self.assertEqual(self.cat(sid)['items'],[])
        st['cats']=['555','888'];code,r=self.sync(sid);self.assertEqual((code,r['count'],r['name']),(200,3,'WhatsApp Product Catalog'))          # 888 cannot be read, so it is not offered; the one left is used
        self.api('/api/catalog/forget',{},sender=sid);st['cats']=[];st['assigned']=['777','777','abc']                                       # found through the system user instead
        code,r=self.sync(sid);self.assertEqual((code,r['count']),(200,3));self.assertEqual(self.cat(sid)['info']['id'],'777')
        self.api('/api/catalog/forget',{},sender=sid);st['assigned']=[]
        code,r=self.sync(sid);self.assertEqual(code,400);self.assertIn('SMB business type',r['error']);self.assertIn('Catalogue ID',r['error']);self.assertIn('Commerce Manager',r['error'])
        calls.clear();code,r=self.sync(sid,catalog_id='555');self.assertEqual(code,200);self.assertFalse([c for c in calls if 'product_catalogs' in c])   # a pasted ID never needs the account lookup
    def test_the_catalogue_access_check_reports_each_step_and_never_the_token(self):
        sid=self.add_beta()
        def fake(path,payload=None):
            if path.startswith('debug_token'): return {'data':{'type':'SYSTEM_USER','app_id':'1901','user_id':'6159','scopes':['catalog_management','whatsapp_business_management'],'granular_scopes':[{'scope':'catalog_management','target_ids':['777']}]}}
            if path.startswith('6159/assigned_product_catalogs'): return {'data':[{'id':'777','name':'WhatsApp Product Catalog','product_count':5}]}
            if path.startswith('6159?fields'): return {'business':{'id':'1094','name':'Alpha'}}
            if path.startswith('1094/owned_product_catalogs'): return {'data':[]}
            if path.startswith('999/product_catalogs'): raise ValueError('(#10) This operation can not be performed on SMB business type')
            if path.startswith('555?fields'): raise ValueError('Unsupported get request. Object with ID 555 does not exist')
            if path.startswith('777?fields'): return {'name':'WhatsApp Product Catalog','product_count':5}
            if path.startswith('777/products'): return {'data':[{'retailer_id':'bun','name':'Burger bun'}]}
            if path.startswith('222/whatsapp_commerce_settings'): return {'data':[{'is_cart_enabled':False,'is_catalog_visible':True}]}
            raise ValueError('unexpected '+path)
        server.graph=fake
        self.assertEqual(self.request('/api/catalog/diagnose',{})[0],401)
        code,r=self.api('/api/catalog/diagnose',{'catalog_id':'555'},sender=sid);self.assertEqual(code,200);rows={l['title']:l for l in r['lines']}
        self.assertTrue(rows['Access token']['ok']);self.assertIn('catalog_management: 777',rows['Access token']['detail']);self.assertNotIn('shared-token',json.dumps(r))
        self.assertIn('777 (WhatsApp Product Catalog, 5 products)',rows['Catalogues given to the system user']['detail']);self.assertTrue(rows['Catalogues owned by that business']['ok'])
        self.assertEqual(rows['Catalogue shown on this number']['detail'],'shown to customers; shopping cart off')
        lookup=[l for l in r['lines'] if l['title'].startswith('Lookup through')][0];self.assertFalse(lookup['ok']);self.assertIn('SMB business type',lookup['detail'])
        self.assertFalse(rows['Catalogue 555']['ok']);self.assertIn('Unsupported get request',rows['Catalogue 555']['detail']);self.assertFalse(rows['Products in catalogue 555']['ok'])
        code,r=self.api('/api/catalog/diagnose',{'catalog_id':'777'},sender=sid);rows={l['title']:l for l in r['lines']}
        self.assertEqual(rows['Products in catalogue 777']['detail'],'Burger bun');self.assertTrue(rows['Catalogue 777']['ok'])
        server.graph=lambda path,payload=None:(_ for _ in ()).throw(ValueError('Meta is down'))
        code,r=self.api('/api/catalog/diagnose',{},sender=sid);self.assertEqual(code,200);self.assertFalse(r['lines'][0]['ok'])      # still answers when Meta cannot be reached
    def imp(self,sender='main',**kw): return self.api('/api/catalog/import',kw,sender=sender)
    def test_a_pasted_list_is_previewed_and_only_stored_when_confirmed(self):
        sid=self.add_beta();self.assertEqual(self.request('/api/catalog/import',{})[0],401)
        text='code,name,price,image\nbun,Burger bun,€1.20,https://cdn.example/bun.jpg\ntoast,Toast bread,€2.00,not a link\nbun,Duplicate,,\n,No code,,\n'
        code,r=self.imp(sid,text=text);self.assertEqual(code,200);self.assertEqual((r['count'],r['skipped'],r['stored']),(2,2,False))
        self.assertEqual(r['sample'][0],{'id':'bun','name':'Burger bun','price':'€1.20'})
        self.assertEqual(self.cat(sid)['items'],[])                                                      # a preview stores nothing
        code,r=self.imp(sid,text=text,commit=True);self.assertEqual((code,r['total'],r['stored']),(200,2,True))
        c=self.cat(sid);self.assertEqual([i['id'] for i in c['items']],['bun','toast']);self.assertEqual([i['img'] for i in c['items']],[True,False])
        self.assertEqual((c['info']['name'],c['info']['source'],c['info']['count']),('Imported list','import',2));self.assertNotIn('cdn.example',json.dumps(c))
        self.assertEqual(self.api('/api/state',sender=sid)[1]['settings']['catalog_count'],2);self.assertEqual(self.cat()['items'],[])     # the first number is untouched
        server.fetch_picture=lambda url:self.PNG
        self.assertEqual(self.request('/api/catalog/image?id=bun&s='+sid,cookie=self.cookie)[0],200)    # pictures of imported products are served like any other
    def test_headings_in_any_order_and_plain_lists_are_understood(self):
        r=self.imp(text='Title\tContent ID\tÇmimi\tAvailability\tImage Link\nBurger bun\tbun\t1.20 EUR\tIn Stock\thttps://cdn.example/bun.jpg\nToast\ttoast\t2\tsold\t\n')[1]
        self.assertEqual(r['columns'],{'name':'Title','id':'Content ID','price':'Çmimi','availability':'Availability','image':'Image Link'});self.assertEqual(r['count'],2)
        self.imp(text='Title\tContent ID\tÇmimi\tAvailability\tImage Link\nBurger bun\tbun\t1.20 EUR\tIn Stock\thttps://cdn.example/bun.jpg\nToast\ttoast\t2\tsold\t\n',commit=True)
        items=self.cat()['items'];self.assertEqual([(i['id'],i['name'],i['price'],i['stock']) for i in items],[('bun','Burger bun','1.20 EUR','in stock'),('toast','Toast','2','')])
        r=self.imp(text='bun; Burger bun; 1.20\ntoast; Toast bread')[1];self.assertEqual((r['count'],r['columns']),(2,None));self.assertEqual(r['sample'][1]['name'],'Toast bread')
        r=self.imp(text='bun\ntoast\npizza')[1];self.assertEqual((r['count'],r['sample'][2]['name']),(3,'pizza'))        # a column of codes is enough
        r=self.imp(text='"bun","Bread, white",1.20')[1];self.assertEqual(r['sample'][0]['name'],'Bread, white')               # quoted commas
    def test_adding_keeps_what_is_there_and_replacing_does_not(self):
        self.imp(text='bun,Burger bun,€1.20,https://cdn.example/bun.jpg\ntoast,Toast bread',commit=True)
        r=self.imp(text='toast,,€2.00\npizza,Pizza dough',commit=True,keep=True)[1];self.assertEqual(r['total'],3)
        items={i['id']:i for i in self.cat()['items']};self.assertEqual(list(items),['bun','toast','pizza'])
        self.assertEqual((items['toast']['name'],items['toast']['price']),('Toast bread','€2.00'));self.assertTrue(items['bun']['img'])   # a blank cell does not wipe what is known
        r=self.imp(text='pizza,Pizza dough',commit=True)[1];self.assertEqual(r['total'],1);self.assertEqual([i['id'] for i in self.cat()['items']],['pizza'])
        self.assertEqual(self.cat()['info']['name'],'Imported list')
        self.api('/api/catalog/forget',{});c=self.cat();self.assertEqual((c['items'],c['info']['source'],c['info']['name']),([],'',''))
    def test_excel_and_csv_files_can_be_uploaded(self):
        wb=Workbook();ws=wb.active;ws.append(['SKU','Name','Price']);ws.append([1001,'Burger bun',1.2]);ws.append(['toast','Toast bread',2.0]);buf=io.BytesIO();wb.save(buf)
        r=self.imp(filename='products.xlsx',data=base64.b64encode(buf.getvalue()).decode())[1]
        self.assertEqual((r['count'],r['sample'][0],r['sample'][1]['price']),(2,{'id':'1001','name':'Burger bun','price':'1.2'},'2'))
        latin=base64.b64encode('code,name\nbyrek,Byrek me djathë\n'.encode('cp1252')).decode()
        self.assertEqual(self.imp(filename='list.csv',data=latin)[1]['sample'][0]['name'],'Byrek me djathë')
        self.assertEqual(self.imp(filename='list.csv',data=base64.b64encode('﻿code;name\nbun;Bun\n'.encode('utf-8')).decode())[1]['count'],1)   # Excel's UTF-8 files start with a marker
    def test_import_problems_are_explained(self):
        self.assertIn('nothing to import',self.imp(text='  \n')[1]['error']);self.assertEqual(self.imp(text='')[0],400)
        code,r=self.imp(text='name,price\nBun,1');self.assertEqual(code,400);self.assertIn('product codes',r['error'])                  # headings but no code column
        self.assertEqual(self.imp(filename='x.xlsx',data=base64.b64encode(b'not a workbook').decode())[0],400)
        self.assertIn('.csv',self.imp(filename='x.pdf',data=base64.b64encode(b'a,b').decode())[1]['error'])
        self.assertEqual(self.imp(text=',x\n,y')[0],400)                                                                                   # rows without any code
        big='\n'.join(f'p{i},Product {i}' for i in range(server.CAT_MAX+1))
        code,r=self.imp(text=big);self.assertEqual(code,400);self.assertIn(str(server.CAT_MAX),r['error'])
        self.imp(text='a,A',commit=True);server.CAT_MAX,keep=2,server.CAT_MAX
        try:
            code,r=self.imp(text='b,B\nc,C',commit=True,keep=True);self.assertEqual(code,400);self.assertEqual(len(self.cat()['items']),1)  # adding must not overfill the catalogue
        finally: server.CAT_MAX=keep
    def test_pasted_product_links_are_looked_up_with_meta(self):
        sid=self.add_beta();seen=[]
        products={'28182753031385906':{'retailer_id':'toast-850','name':'Bukë Tost Integrale 850g','price':'350 ALL','image_url':'https://cdn.example/bun.png','availability':'in stock','visibility':'published'},
                  '555111':{'retailer_id':'bun-1','name':'Burger bun','price':'120 ALL'}}
        def fake(path,payload=None):
            seen.append(path);pid=path.split('?')[0]
            if pid in products: return products[pid]
            if pid=='777777': return {'name':'No code'}
            raise ValueError('Unsupported get request. Object with ID '+pid+' does not exist')
        server.graph=fake
        text='Bukë https://wa.me/p/28182753031385906/265339405340758\nhttps://wa.me/p/555111/355691234567\nhttps://wa.me/p/28182753031385906/265339405340758\nhttps://wa.me/p/999999/355691234567\nhttps://wa.me/p/777777/355691234567'
        code,r=self.imp(sid,text=text);self.assertEqual((code,r['links'],r['stored']),(200,4,False));self.assertEqual(seen,[])        # a preview does not call Meta, and a repeated link counts once
        code,r=self.imp(sid,text=text,commit=True);self.assertEqual(code,200);self.assertEqual((r['links'],r['count'],r['total'],r['failed_count']),(4,2,2,2))
        self.assertEqual({f['id'] for f in r['failed']},{'999999','777777'});self.assertIn('does not exist',[f for f in r['failed'] if f['id']=='999999'][0]['error'])
        c=self.cat(sid);self.assertEqual([(i['id'],i['name'],i['price'],i['img'],i['visible']) for i in c['items']],[('toast-850','Bukë Tost Integrale 850g','350 ALL',True,'published'),('bun-1','Burger bun','120 ALL',False,'')])
        self.assertEqual(c['info']['source'],'import')
        products['4242']={'retailer_id':'pizza-1','name':'Pizza dough'}
        r=self.imp(sid,text='https://www.whatsapp.com/product/4242/355691234567/',commit=True,keep=True)[1];self.assertEqual(r['total'],3)   # adding keeps the earlier products
        code,r=self.imp(sid,text='https://wa.me/p/999999/355691234567',commit=True)
        self.assertEqual(code,400);self.assertIn('WhatsApp Business app',r['error']);self.assertIn('does not exist',r['error']);self.assertEqual(len(self.cat(sid)['items']),3)   # nothing readable: clear error, old list untouched
        self.assertEqual(self.imp(sid,text='\n'.join(f'https://wa.me/p/{100000+i}/1' for i in range(101)))[0],400)                              # too many at once
        self.assertEqual(self.imp(sid,filename='x.csv',data=base64.b64encode(b'code,name\nhttps://wa.me/p/555111/1,Link in a file').decode())[1]['count'],1)  # a file is always read as a table
    def test_the_access_check_stays_quiet_when_the_system_user_has_no_business_field(self):
        def fake(path,payload=None):
            if path.startswith('debug_token'): return {'data':{'type':'SYSTEM_USER','app_id':'1901','user_id':'6159','scopes':['catalog_management']}}
            if path.startswith('6159/assigned_product_catalogs'): return {'data':[]}
            if path.startswith('6159?fields'): raise ValueError('(#100) Tried accessing nonexisting field (business)')
            raise ValueError('unexpected '+path)
        server.graph=fake;sid=self.add_beta();r=self.api('/api/catalog/diagnose',{},sender=sid)[1]
        self.assertEqual([l['title'] for l in r['lines'] if not l['title'].startswith(('Lookup','Catalogue shown'))],['Access token','Catalogues given to the system user'])   # no red mark for a field that simply is not there
        self.assertIn('SYSTEM_USER 6159 for app 1901',r['lines'][0]['detail'])
    def test_helpful_errors(self):
        sid=self.add_beta();self.catalogs=[]
        code,r=self.sync(sid);self.assertEqual(code,400);self.assertIn('Meta lists no catalogue',r['error']);self.assertIn('Catalogue ID',r['error'])
        self.assertEqual(self.sync(sid,catalog_id='abc')[0],400)
        def denied(path,payload=None): raise ValueError('(#200) Requires catalog_management permission')
        server.graph=denied;code,r=self.sync(sid);self.assertEqual(code,400);self.assertIn('catalog_management',r['error']);self.assertIn('System users',r['error'])
        self.assertEqual(self.cat(sid)['info']['count'],0)
    def test_a_failed_refresh_keeps_the_old_copy_and_a_good_one_replaces_it(self):
        sid=self.add_beta();self.sync(sid)
        def broken(path,payload=None): raise ValueError('Meta is busy')
        server.graph=broken;self.assertEqual(self.sync(sid)[0],400);self.assertEqual(len(self.cat(sid)['items']),3)
        def smaller(path,payload=None): return {'data':[{'retailer_id':'only','name':'Only one'}]} if '/products' in path else {'name':'Beta catalogue'}
        server.graph=smaller;self.assertEqual(self.sync(sid)[1]['count'],1);self.assertEqual([i['id'] for i in self.cat(sid)['items']],['only'])
    def test_forgetting_the_catalogue(self):
        sid=self.add_beta();self.sync(sid);self.assertEqual(self.api('/api/catalog/forget',{},sender=sid)[0],200)
        c=self.cat(sid);self.assertEqual((c['items'],c['info']['id'],c['info']['synced']),([],'',''))
    def test_pictures_are_fetched_once_kept_locally_and_only_real_pictures_are_served(self):
        sid=self.add_beta();self.sync(sid);fetched=[]
        def fake_fetch(url): fetched.append(url);return self.PNG if 'bun' in url else b'<html>not a picture</html>'
        server.fetch_picture=fake_fetch
        for _ in range(2):
            code,body,h=self.request('/api/catalog/image?id=bun&s='+sid,cookie=self.cookie);self.assertEqual((code,h['Content-Type']),(200,'image/png'));self.assertEqual(body,self.PNG);self.assertIn('max-age',h['Cache-Control'])
        self.assertEqual(fetched,['https://cdn.example/bun.jpg'])
        self.assertEqual(self.request('/api/catalog/image?id=pizza&s='+sid,cookie=self.cookie)[0],404)    # not an image
        self.assertEqual(self.request('/api/catalog/image?id=toast&s='+sid,cookie=self.cookie)[0],404)    # no picture
        self.assertEqual(self.request('/api/catalog/image?id=nope&s='+sid,cookie=self.cookie)[0],404)
        self.assertEqual(self.request('/api/catalog/image?id=bun')[0],401)                                  # signed in only
        self.assertEqual(self.request('/api/catalog/image?id=bun',cookie=self.cookie)[0],404)             # another number does not have it
        before=len(fetched);self.sync(sid)                                                                   # a refresh keeps pictures whose address did not change
        self.assertEqual(self.request('/api/catalog/image?id=bun&s='+sid,cookie=self.cookie)[0],200);self.assertEqual(len(fetched),before)
    def test_a_picture_that_cannot_be_loaded_is_not_requested_again_and_again(self):
        sid=self.add_beta();self.sync(sid);server._pic_fail.clear();tries=[]
        def dead(url): tries.append(url);raise ValueError('expired')
        server.fetch_picture=dead
        for _ in range(3): self.assertEqual(self.request('/api/catalog/image?id=bun&s='+sid,cookie=self.cookie)[0],404)
        self.assertEqual(len(tries),1)
    def test_picture_downloads_refuse_private_addresses(self):
        for url in ('http://127.0.0.1:9/x.jpg','http://localhost/x.jpg','http://192.168.1.5/x.jpg','http://169.254.169.254/latest','ftp://example.com/x.jpg','file:///etc/passwd'):
            with self.assertRaises(Exception,msg=url): server.fetch_picture(url)
    def test_saved_product_lists(self):
        sid=self.add_beta()
        code,r=self.api('/api/product-list/save',{'name':' Bread ','items':['bun','toast','bun'],'thumb':'toast'},sender=sid);self.assertEqual((code,r['name'],r['updated']),(200,'Bread',False))
        l=self.cat(sid)['lists'];self.assertEqual([(x['name'],x['items'],x['thumb']) for x in l],[('Bread',['bun','toast'],'toast')])
        code,r=self.api('/api/product-list/save',{'name':'BREAD','items':['pizza'],'thumb':'not-in-list'},sender=sid);self.assertEqual((code,r['updated']),(200,True))   # same name, ignoring capitals: updated
        l=self.cat(sid)['lists'];self.assertEqual(len(l),1);self.assertEqual((l[0]['name'],l[0]['items'],l[0]['thumb']),('BREAD',['pizza'],'pizza'))
        for bad in ({'name':'','items':['a']},{'name':'X','items':[]},{'name':'X','items':[str(i) for i in range(31)]}): self.assertEqual(self.api('/api/product-list/save',bad,sender=sid)[0],400)
        self.assertEqual(self.cat()['lists'],[])                                                              # the first number does not see Beta's lists
        self.assertEqual(self.api('/api/product-list/delete',{'id':l[0]['id']},sender=sid)[0],200);self.assertEqual(self.cat(sid)['lists'],[])
        self.assertEqual(self.api('/api/product-list/delete',{'id':999},sender=sid)[0],400)
    def test_catalogue_page_assets_are_wired_up(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('catalog/sync','catalog/image','product-list/save','product-list/delete','pick-products','pp-grid','catalog/import','imp-sample','imp-example','SAMPLE_CSV'): self.assertIn(needle,js,needle)
        css=self.request('/style.css')[1].decode()
        for needle in ('.pp-card','.pp-grid','.prod-strip'): self.assertIn(needle,css,needle)

class TemplateRulesTests(unittest.TestCase):
    base={'name':'beta_intro','language':'sq','category':'MARKETING','type':'default','body':'Përshëndetje {{1}}, shihni ofertën tonë sot.','examples':['Arta']}
    def err(self,**kw):
        with self.assertRaises(ValueError) as cm: tpl.build_create({**self.base,**kw},'H')
        return str(cm.exception)
    def test_default_template_with_every_part(self):
        r=tpl.build_create({**self.base,'header':{'format':'IMAGE'},'footer':'Shkruani STOP','buttons':[
            {'type':'QUICK_REPLY','text':'PO'},{'type':'URL','text':'Shiko','url':'https://beta.al/p/{{1}}','example':'buke'},
            {'type':'PHONE_NUMBER','text':'Na telefono','phone':'+355 69 123 4567'},{'type':'COPY_CODE','example':'BETA10'}]},'4::abc')
        self.assertEqual(r['category'],'MARKETING');c={x['type']:x for x in r['components']}
        self.assertEqual(c['HEADER'],{'type':'HEADER','format':'IMAGE','example':{'header_handle':['4::abc']}})
        self.assertEqual(c['BODY']['example'],{'body_text':[['Arta']]});self.assertEqual(c['FOOTER']['text'],'Shkruani STOP')
        self.assertEqual(c['BUTTONS']['buttons'],[{'type':'QUICK_REPLY','text':'PO'},{'type':'URL','text':'Shiko','url':'https://beta.al/p/{{1}}','example':['https://beta.al/p/buke']},
            {'type':'PHONE_NUMBER','text':'Na telefono','phone_number':'+355691234567'},{'type':'COPY_CODE','example':'BETA10'}])
    def test_text_header_and_location_header(self):
        r=tpl.build_create({**self.base,'header':{'format':'TEXT','text':'Mirë se vini {{1}}','example':'Arta'}},None)
        self.assertEqual(r['components'][0],{'type':'HEADER','format':'TEXT','text':'Mirë se vini {{1}}','example':{'header_text':['Arta']}})
        self.assertEqual(tpl.build_create({**self.base,'header':{'format':'LOCATION'}},None)['components'][0],{'type':'HEADER','format':'LOCATION'})
    def test_catalog_and_product_list_templates(self):
        c=tpl.build_create({**self.base,'type':'catalog','body':'Shihni katalogun tonë.','examples':[]},None)
        self.assertEqual(c['components'][-1],{'type':'BUTTONS','buttons':[{'type':'CATALOG','text':'View catalog'}]})
        m=tpl.build_create({**self.base,'type':'mpm','header':{'format':'TEXT','text':'Produktet'},'body':'Zgjidhni nga lista.','examples':[]},None)
        self.assertEqual(m['components'][-1]['buttons'],[{'type':'MPM','text':'View items'}])
        self.assertIn('Marketing',self.err(type='catalog',category='UTILITY'))
        self.assertIn('header',self.err(type='catalog',header={'format':'TEXT','text':'x'}))
        self.assertIn('text header',self.err(type='mpm',header={'format':'IMAGE'},body='Zgjidhni nga lista.',examples=[]))
        self.assertIn('text header',self.err(type='mpm',body='Zgjidhni nga lista.',examples=[]))
    def test_mistakes_are_explained_before_anything_is_sent(self):
        self.assertIn('lowercase',self.err(name='Beta Intro'))
        self.assertIn('example',self.err(examples=[]))
        self.assertIn('start or end',self.err(body='Përshëndetje tonë, {{1}}',examples=['Arta']))
        self.assertIn('60',self.err(header={'format':'TEXT','text':'x'*61}))
        with self.assertRaises(ValueError) as cm: tpl.build_create({**self.base,'header':{'format':'IMAGE'}},None)
        self.assertIn('sample',str(cm.exception))
        self.assertIn('https',self.err(buttons=[{'type':'URL','text':'Shiko','url':'http://x.al'}]))
        self.assertIn('at most 2',self.err(buttons=[{'type':'URL','text':str(i),'url':'https://x.al/'+str(i)} for i in range(3)]))
        self.assertIn('together',self.err(buttons=[{'type':'QUICK_REPLY','text':'A'},{'type':'URL','text':'U','url':'https://x.al'},{'type':'QUICK_REPLY','text':'B'}]))
        self.assertIn('25',self.err(buttons=[{'type':'QUICK_REPLY','text':'x'*26}]))
        self.assertIn('country code',self.err(buttons=[{'type':'PHONE_NUMBER','text':'Call','phone':'12'}]))
    def test_describe_finds_what_a_template_needs(self):
        d=tpl.describe([{'type':'HEADER','format':'DOCUMENT'},{'type':'BODY','text':'Hi {{1}} and {{2}}'},{'type':'BUTTONS','buttons':[{'type':'QUICK_REPLY','text':'PO'},{'type':'URL','text':'Go','url':'https://x.al/{{1}}'},{'type':'COPY_CODE','example':'X'}]}])
        self.assertTrue(d['supported']);n=d['needs']
        self.assertEqual((n['header'],n['body_vars'],n['url_buttons'][0]['index'],n['copy_code']),('DOCUMENT',2,1,True))
        self.assertEqual(tpl.describe([{'type':'BODY','text':'x'},{'type':'BUTTONS','buttons':[{'type':'MPM','text':'View items'}]}])['needs']['catalog'],'MPM')
        for odd in ([{'type':'BODY','text':'x'},{'type':'CAROUSEL','cards':[]}],[{'type':'BODY','text':'Hi {{3}}'}],[{'type':'HEADER','format':'GIF'},{'type':'BODY','text':'x'}]):
            self.assertFalse(tpl.describe(odd)['supported'])
        self.assertFalse(tpl.describe([{'type':'BODY','text':'Hi {{name}}'}],'NAMED')['supported'])
    def test_send_components_for_each_kind(self):
        ref=lambda kind,h:{'id':'MEDIA1'} if h.get('media') else {'link':h['link']}
        comps=[{'type':'HEADER','format':'DOCUMENT'},{'type':'BODY','text':'Hi {{1}}, kodi {{2}}'},{'type':'BUTTONS','buttons':[{'type':'URL','text':'Go','url':'https://x.al/{{1}}'},{'type':'COPY_CODE','example':'X'}]}]
        out=tpl.build_send(comps,{'header':{'media':'m','filename':'Katalog 2026.pdf'},'body':['','a\nb  c'],'urls':{'0':'buke'},'code':'BETA10'},'Arta',ref)
        self.assertEqual(out[0],{'type':'header','parameters':[{'type':'document','document':{'id':'MEDIA1','filename':'Katalog 2026.pdf'}}]})
        self.assertEqual(out[1],{'type':'body','parameters':[{'type':'text','text':'Arta'},{'type':'text','text':'a b c'}]})
        self.assertEqual(out[2],{'type':'button','sub_type':'url','index':'0','parameters':[{'type':'text','text':'buke'}]})
        self.assertEqual(out[3],{'type':'button','sub_type':'copy_code','index':'1','parameters':[{'type':'coupon_code','coupon_code':'BETA10'}]})
        img=tpl.build_send([{'type':'HEADER','format':'IMAGE'},{'type':'BODY','text':'Hi'}],{'header':{'link':'https://x.al/a.jpg'}},'Arta',ref)
        self.assertEqual(img,[{'type':'header','parameters':[{'type':'image','image':{'link':'https://x.al/a.jpg'}}]}])
        loc=tpl.build_send([{'type':'HEADER','format':'LOCATION'},{'type':'BODY','text':'Hi'}],{'header':{'latitude':'41.3275','longitude':'19.8187','name':'Beta'}},'A')
        self.assertEqual(loc[0]['parameters'][0]['location'],{'latitude':'41.3275','longitude':'19.8187','name':'Beta'})
    def test_send_catalog_and_product_list(self):
        cat=[{'type':'BODY','text':'Katalogu'},{'type':'BUTTONS','buttons':[{'type':'CATALOG','text':'View catalog'}]}]
        self.assertEqual(tpl.build_send(cat,{},'A'),[])
        self.assertEqual(tpl.build_send(cat,{'catalog':{'thumb':'SKU1'}},'A'),[{'type':'button','sub_type':'CATALOG','index':0,'parameters':[{'type':'action','action':{'thumbnail_product_retailer_id':'SKU1'}}]}])
        mpm=[{'type':'BODY','text':'Lista'},{'type':'BUTTONS','buttons':[{'type':'MPM','text':'View items'}]}]
        out=tpl.build_send(mpm,{'catalog':{'thumb':'S1','section':'Buns','items':'S1, S2\nS3, S1'}},'A')
        self.assertEqual(out[0]['parameters'][0]['action']['sections'],[{'title':'Buns','product_items':[{'product_retailer_id':'S1'},{'product_retailer_id':'S2'},{'product_retailer_id':'S3'}]}])
        for bad in ({},{'catalog':{'thumb':'S1'}},{'catalog':{'thumb':'S1','items':','.join(f'S{i}' for i in range(31))}}):
            with self.assertRaises(ValueError): tpl.build_send(mpm,bad,'A')
    def test_missing_values_are_reported(self):
        for comps,params in (([{'type':'BODY','text':'Hi {{1}} {{2}}'}],{}),([{'type':'BODY','text':'x'},{'type':'BUTTONS','buttons':[{'type':'COPY_CODE','example':'X'}]}],{}),
                             ([{'type':'HEADER','format':'LOCATION'},{'type':'BODY','text':'x'}],{'header':{'latitude':'999','longitude':'1'}})):
            with self.assertRaises(ValueError): tpl.build_send(comps,params,'A')

class TemplateServerTests(ConversationTests):
    def setUp(self):
        super().setUp();server.MEDIA=Path(self.temp.name)/'media';server.settings_save({'waba':'555','token':'t','app_id':'999'})
    def upload(self,data=JPEG,name='foto.jpg'): return self.post('/api/media',{'filename':name,'data':base64.b64encode(data).decode()})
    def test_files_are_checked_stored_and_shown(self):
        code,info=self.upload();self.assertEqual((code,info['kind'],info['mime']),(200,'IMAGE','image/jpeg'))
        self.assertEqual(self.upload(PDF,'katalog.pdf')[1]['kind'],'DOCUMENT')
        self.assertEqual(self.upload(b'hello world, not a picture')[0],400)
        code,body,_=self.request('/api/media/file?id='+info['id'],cookie=self.cookie);self.assertEqual((code,body),(200,JPEG))
        self.assertEqual(self.request('/api/media/file?id=../../x',cookie=self.cookie)[0],404)
        self.assertEqual(self.request('/api/media',{'filename':'a.jpg','data':''})[0],401)
    def test_submitting_a_template_sends_it_to_meta_for_review(self):
        info=self.upload()[1];sent=[];og,os_=server.graph,server.meta_sample_handle
        server.graph=lambda path,payload=None:(sent.append((path,payload)) or {'id':'1','status':'PENDING','category':'MARKETING'})
        server.meta_sample_handle=lambda mid:'4::handle'
        try:
            body={'name':'beta_foto','language':'sq','category':'MARKETING','type':'default','header':{'format':'IMAGE','media':info['id']},'body':'Përshëndetje! Shihni produktet tona.','buttons':[{'type':'QUICK_REPLY','text':'PO'}]}
            code,r=self.post('/api/template/create',body)
            self.assertEqual((code,r['status']),(200,'PENDING'));self.assertEqual(sent[0][0],'555/message_templates')
            self.assertEqual(sent[0][1]['components'][0]['example']['header_handle'],['4::handle'])
            sent.clear();code,r=self.post('/api/template/create',{**body,'name':'Bad Name'})
            self.assertEqual(code,400);self.assertIn('lowercase',r['error']);self.assertFalse(sent)
        finally:server.graph,server.meta_sample_handle=og,os_
    def test_template_rows_open_a_preview_with_every_part(self):
        js=self.request('/app.js')[1].decode(); css=self.request('/style.css')[1].decode()
        self.assertIn('data-preview="${i}"',js); self.assertIn('function showTemplate(i)',js); self.assertIn('function templatePreviewParts(t)',js)
        f=js[js.index('function showTemplate(i)'):js.index('function tplStatusCell')]
        for part in ('rejected_reason','bubbleHtml(templatePreviewParts(t))','t.category','t.language','t.status'): self.assertIn(part,f)
        self.assertIn("if(e.target.closest('[data-template]'))return",js); self.assertIn('data-template="${i}">Use template',js); self.assertIn('.tpl-preview',css)
    def test_templates_from_meta_describe_what_they_need(self):
        og=server.graph
        server.graph=lambda path,payload=None:{'data':[{'name':'foto','language':'sq','status':'APPROVED','category':'MARKETING','components':[{'type':'HEADER','format':'IMAGE'},{'type':'BODY','text':'Hi {{1}}'}]},
            {'name':'bad','language':'sq','status':'REJECTED','rejected_reason':'INVALID_FORMAT','components':[{'type':'BODY','text':'x'},{'type':'CAROUSEL','cards':[]}]}]}
        try:t=server.templates()
        finally:server.graph=og
        self.assertTrue(t[0]['supported']);self.assertEqual(t[0]['needs']['header'],'IMAGE');self.assertFalse(t[1]['supported']);self.assertEqual(t[1]['rejected_reason'],'INVALID_FORMAT')
    def test_campaign_with_a_picture_sends_the_media_and_each_persons_name(self):
        info=self.upload()[1];future=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Arta','+355691234567','Clients',1)")
        og,ot,om=server.graph,server.templates,server.meta_media_id
        server.templates=lambda:[{'name':'foto','language':'sq','status':'APPROVED','supported':True,'body':'Hi {{1}}','components':[{'type':'HEADER','format':'IMAGE'},{'type':'BODY','text':'Hi {{1}}'}]}]
        calls=[];server.graph=lambda path,payload=None:(calls.append(payload) or {'messages':[{'id':'wamid.1'}]})
        server.meta_media_id=lambda mid,kind:'META-'+mid[:4]
        try:
            body={'name':'C','repeat':'once','schedule':True,'template':'foto','language':'sq','tag':'Clients','next_run':future}
            self.assertEqual(self.post('/api/campaign',body)[0],400)                    # the picture is missing
            self.assertEqual(self.post('/api/campaign',{**body,'params':{'header':{'media':info['id']}}})[0],200)
            with server.connect() as c:c.execute("UPDATE campaigns SET next_run=?",((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),))
            server.tick();server.tick()
        finally:server.graph,server.templates,server.meta_media_id=og,ot,om
        comps=calls[0]['template']['components']
        self.assertEqual(comps[0]['parameters'][0]['image'],{'id':'META-'+info['id'][:4]});self.assertEqual(comps[1]['parameters'][0]['text'],'Arta')
    def test_a_missing_file_fails_that_message_without_stopping_the_queue(self):
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Arta','+355691234567','Clients',1)")
            c.execute("INSERT INTO campaigns(name,body,template,language,tag,repeat,next_run,status,params) VALUES('C','Hi','foto','sq','Clients','once',?,'scheduled',?)",
                ((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),json.dumps({'values':{'header':{'media':'0'*32}},'components':[{'type':'HEADER','format':'IMAGE'},{'type':'BODY','text':'Hi'}]})))
        og=server.graph;server.graph=lambda *a,**k:self.fail('nothing should be sent')
        try:server.tick();server.tick()
        finally:server.graph=og
        with server.connect() as c:d=c.execute('SELECT status,error FROM deliveries').fetchone()
        self.assertEqual(d['status'],'failed');self.assertIn('no longer available',d['error'])
    def test_test_message_uses_the_same_values(self):
        info=self.upload(PDF,'katalog.pdf')[1]
        with server.connect() as c:c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Arta','+355691234567','Clients',1)")
        og,ot,om=server.graph,server.templates,server.meta_media_id
        server.templates=lambda:[{'name':'kat','language':'sq','status':'APPROVED','supported':True,'body':'Katalogu','components':[{'type':'HEADER','format':'DOCUMENT'},{'type':'BODY','text':'Katalogu'}]}]
        calls=[];server.graph=lambda path,payload=None:(calls.append(payload) or {'messages':[{'id':'w'}]});server.meta_media_id=lambda mid,kind:'M1'
        try:code,r=self.post('/api/test/send',{'phone':'+355691234567','template':'kat','language':'sq','params':{'header':{'media':info['id'],'filename':'Katalog.pdf'}}})
        finally:server.graph,server.templates,server.meta_media_id=og,ot,om
        self.assertEqual((code,r['status']),(200,'accepted'))
        self.assertEqual(calls[0]['template']['components'][0]['parameters'][0]['document'],{'id':'M1','filename':'Katalog.pdf'})

class ThemeTests(ConversationTests):
    def test_theme_script_and_dark_styles_are_served(self):
        code,body,_=self.request('/theme.js');self.assertEqual(code,200);self.assertIn(b'verdant_theme',body)
        code,css,_=self.request('/style.css');self.assertIn(b'data-theme=dark',css)
        code,html,_=self.request('/');self.assertIn(b'/theme.js',html)

class PinkModeTests(ConversationTests):
    """Pink Mode is a third data-theme value; light and dark must never be affected by it."""
    def css_blocks(self,text):
        out=[];i=0;n=len(text)
        while i<n:
            while i<n and text[i] in ' \n\t\r': i+=1
            if i>=n: break
            if text.startswith('/*',i): i=text.index('*/',i)+2;continue
            j=text.index('{',i);sel=text[i:j].strip();depth=1;k=j+1
            while depth:
                depth+=(text[k]=='{')-(text[k]=='}');k+=1
            out.append((sel,text[j+1:k-1]));i=k
        return out
    def test_assets_are_served_with_the_right_types(self):
        for path,kind in [('/pink.js','javascript'),('/fonts/pink-regular.woff','font/woff'),('/fonts/pink-medium.woff','font/woff'),('/fonts/pink-bold.woff','font/woff')]:
            code,body,headers=self.request(path);self.assertEqual(code,200,path);self.assertIn(kind,headers['Content-Type']);self.assertGreater(len(body),1000)
        self.assertEqual(self.request('/fonts/../server.py')[0],404);self.assertEqual(self.request('/fonts/pink-italic.woff')[0],404)
        code,html,_=self.request('/');self.assertLess(html.index(b'/pink.js'),html.index(b'/app.js'))
    def test_paw_cursors_are_valid_small_pngs_and_only_used_in_pink(self):
        import struct
        for name in ['pink-paw','pink-paw-2x','pink-paw-hover','pink-paw-hover-2x']:
            code,body,headers=self.request('/cursors/'+name+'.png');self.assertEqual(code,200,name);self.assertEqual(headers['Content-Type'],'image/png')
            self.assertEqual(body[:8],b'\x89PNG\r\n\x1a\n');w,h=struct.unpack('>II',body[16:24]);self.assertTrue(0<w<=128 and 0<h<=128,(name,w,h))
        self.assertEqual(self.request('/cursors/../server.py')[0],404);self.assertEqual(self.request('/cursors/other.png')[0],404)
        css=self.request('/style.css')[1].decode();c=css.index('/* PINK-THEME-START */')
        self.assertNotIn('cursors/pink-paw',css[:c]);self.assertIn(':root[data-theme=pink]{cursor:url(/cursors/pink-paw.png) 5 5,auto',css[c:])
        self.assertIn('/cursors/pink-paw-hover-2x.png) 2x',css[c:]);self.assertIn('cursor:text',css[c:]);self.assertIn('cursor:not-allowed',css[c:])
    def test_theme_script_keeps_light_dark_and_adds_pink_flag(self):
        js=self.request('/theme.js')[1].decode()
        self.assertIn('verdant_theme',js);self.assertIn('verdant_pink',js);self.assertIn('data-base',js);self.assertIn("'pink'",js)
    def test_unlock_needs_seven_clicks_and_hints_from_the_fourth(self):
        js=self.request('/app.js')[1].decode()
        self.assertIn('themeTaps>=7',js);self.assertIn('themeTaps>=4',js);self.assertIn('more time',js);self.assertIn('Back to boring mode',js)
    def test_every_pink_rule_is_scoped_and_dark_block_is_untouched(self):
        css=self.request('/style.css')[1].decode()
        a=css.index('/* DARK-THEME-START */');b=css.index('/* DARK-THEME-END */');c=css.index('/* PINK-THEME-START */');d=css.index('/* PINK-THEME-END */')
        self.assertLess(b,c);self.assertLess(c,d);self.assertNotIn('data-theme=pink',css[:c]);self.assertNotIn('data-theme=pink',css[a:b])
        bad=[]
        def walk(blocks):
            for sel,body in blocks:
                if sel.startswith('@media'): walk(self.css_blocks(body));continue
                if sel.startswith('@font-face') or sel.startswith('@keyframes'): continue
                for one in sel.split(','):
                    one=one.strip()
                    if not (one.startswith(':root[data-theme=pink]') or one.startswith('.dfx')): bad.append(one)
        walk(self.css_blocks(css[c+len('/* PINK-THEME-START */'):d]));self.assertEqual(bad,[])
        self.assertGreater(css.count(':root[data-theme=pink]'),150)
    def test_slang_swaps_ui_words_but_never_customer_data(self):
        node=shutil.which('node')
        if not node: self.skipTest('node is not installed')
        import subprocess
        ui=["Dashboard","Opted in","Failed","Workspace /","Promotion · All contacts","Connected to +355 69 111 1111","1 approved template loaded from Meta.","Window open · closes in 3h 05m"]
        data=["Arta K","Përshëndetje","+355691234567","Hi","foto","Draft x","Nëntor","Përshëndetje Arta! 🌿 Kemi një ofertë"]
        code='const d=require("./public/pink.js");const o={};for(const k of '+json.dumps(ui+data)+')o[k]=d.tr(k);console.log(JSON.stringify(o))'
        r=subprocess.run([node,'-e',code],cwd=str(server.ROOT),capture_output=True,text=True,timeout=30);self.assertEqual(r.returncode,0,r.stderr)
        o=json.loads(r.stdout)
        for k in ui: self.assertTrue(o[k] and o[k]!=k,k)
        self.assertIn('+355 69 111 1111',o[ui[5]]);self.assertIn('3h 05m',o[ui[7]])
        for k in data: self.assertIsNone(o[k],k)

class BirthdayTests(HttpTests):
    """The 12 November surprise for Pink: static files only, nothing from the internet, and it stays asleep on other days."""
    def test_birthday_files_are_served_with_the_right_types(self):
        for path,kind in [('/birthday.js','javascript'),('/birthday.css','text/css')]:
            code,body,headers=self.request(path);self.assertEqual(code,200,path);self.assertIn(kind,headers['Content-Type']);self.assertGreater(len(body),3000)
    def test_birthday_script_loads_after_the_app_and_without_inline_code(self):
        code,html,_=self.request('/');self.assertLess(html.index(b'/app.js'),html.index(b'/birthday.js'))
        self.assertNotIn(b'<script>',html)
    def test_birthday_only_wakes_on_12_november_or_when_asked(self):
        js=self.request('/birthday.js')[1].decode()
        self.assertIn('getMonth() === 10 && NOW.getDate() === 12',js);self.assertIn('birthday(=|&|#|$)',js)
        self.assertIn('FORCE',js)
    def test_birthday_needs_nothing_from_the_internet_and_is_not_translated_by_pink_mode(self):
        js=self.request('/birthday.js')[1].decode();css=self.request('/birthday.css')[1].decode()
        for text in (js,css):
            for url in re.findall(r'https?://[^\s\'")]+',text): self.assertIn('w3.org',url,url)
        self.assertGreaterEqual(js.count("setAttribute('data-nopink'"),2)
        self.assertNotIn('@import',css);self.assertNotIn('eval(',js)
    def test_birthday_respects_reduced_motion_and_stays_under_modals(self):
        css=self.request('/birthday.css')[1].decode()
        self.assertIn('prefers-reduced-motion',css)
        m=re.search(r'\.bday-gift-wrap\{[^}]*z-index:(\d+)',css);self.assertTrue(m);self.assertLess(int(m.group(1)),30)

class TextSizeTests(HttpTests):
    """Settings → Text size: one switch on <html> scales every font size, remembered on the device, safe against junk values."""
    def test_every_font_size_in_the_stylesheet_follows_the_text_size_setting(self):
        css=self.request('/style.css')[1].decode()
        self.assertIn('--ts:1;',css)                                                 # default scale
        for key,scale in (('xs','.9'),('lg','1.15'),('xl','1.3'),('xxl','1.5')): self.assertIn(':root[data-text=%s]{--ts:%s}'%(key,scale),css)
        # the only fixed sizes left are the picker's own "Aa" samples and labels (.size-opt) and the full-screen Pink Mode switch animation (.dfx*)
        for sel,body in re.findall(r'([^{}]+)\{([^{}]*font-size:\d+(?:\.\d+)?px[^{}]*)\}',css): self.assertTrue('.size-opt' in sel or '.dfx' in sel,sel.strip()[:80])
        self.assertGreater(css.count('calc('),100);self.assertGreater(len(re.findall(r'font-size:calc\(\d+(?:\.\d+)?px\*var\(--ts\)\)',css)),120)
    def test_the_sidebar_and_page_rows_make_room_for_big_text(self):
        css=self.request('/style.css')[1].decode()
        self.assertIn('--sbw:calc(238px*',css);self.assertIn('grid-template-columns:var(--sbw) 1fr',css);self.assertIn('width:var(--sbw)',css)
        self.assertIn('flex-wrap:wrap',css[css.index('max-width:820px){\n:root:is'):])
    def test_the_saved_size_is_applied_before_the_page_paints_and_junk_is_ignored(self):
        js=self.request('/theme.js')[1].decode()
        self.assertIn("localStorage.getItem('verdant_textsize')",js);self.assertIn('/^(xs|lg|xl|xxl)$/.test(z)',js);self.assertIn("setAttribute('data-text',z)",js)
        html=self.request('/')[1]
        self.assertLess(html.index(b'/theme.js'),html.index(b'/style.css'))             # size is set before the stylesheet is applied: no flash of the wrong size
    def test_settings_page_has_an_accessible_size_picker(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('TEXT_SIZES','textSizePanel()','role="radiogroup"','role="radio"','aria-checked','data-text-size','data-text-reset','verdant_textsize','ArrowRight','aria-live="polite"','Back to default'): self.assertIn(needle,js,needle)
        for label in ('Small','Default','Large','Extra large','Huge'): self.assertIn("'%s'"%label,js)
        css=self.request('/style.css')[1].decode()
        for sel in ('.size-row','.size-opt','.size-sample',':root[data-theme=dark] .size-opt',':root[data-theme=pink] .size-opt'): self.assertIn(sel,css,sel)
    def test_pink_mode_has_words_for_the_new_panel(self):
        pink=self.request('/pink.js')[1].decode()
        for text in ('"Text size"','"Back to default"','"Extra large"','"Huge"'): self.assertIn(text,pink,text)

class CampaignWhenTests(HttpTests):
    """Campaigns table: the "Date & time" column always shows a real date (Verdant clears next_run once a campaign runs, so the UI reads the run time from the deliveries)."""
    def test_the_column_shows_a_date_for_every_state_and_never_the_old_misleading_label(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('function whenOf(','function lastRuns(','const whenCell=','<th>Date &amp; time</th>','class="when-cell"','class="camp-table"',"tag='Scheduled'","tag=ran?'Sent':'Created'","tag='Started'","tag='Stopped'","tag='Was due'","tag='Draft'",'Last sent'): self.assertIn(needle,js,needle)
        self.assertNotIn('<th>Schedule</th>',js);self.assertNotIn('${date(c.next_run)}<div class="sub">${esc(c.repeat)}</div>',js)   # old cell: "Not scheduled / once" on finished campaigns
        self.assertIn("{year:'numeric'}",js)                                                                                          # dates from another year say which year
    def test_the_run_time_comes_from_the_deliveries(self):
        js=self.request('/app.js')[1].decode();i=js.index('function lastRuns()')
        self.assertIn('d.run||d.created',js[i:i+300])
    def test_styles_and_pink_words_exist(self):
        css=self.request('/style.css')[1].decode()
        for sel in ('.when-tag','.when-cell .sub+.sub','.camp-table th'): self.assertIn(sel,css,sel)
        pink=self.request('/pink.js')[1].decode()
        for text in ('"Date & time"','"Started"','"Stopped"','"Was due"','"Last sent"'): self.assertIn(text,pink,text)

class ApiCase(BaseCase):
    """A running server and a signed-in browser session, and no tests of its own."""
    cookie='session=api-session'
    request=HttpTests.request
    def setUp(self):
        super().setUp();server.SESSIONS.clear();server.SESSIONS.add('api-session')
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        threading.Thread(target=self.http.serve_forever,daemon=True).start();self.base='http://127.0.0.1:'+str(self.http.server_port)
        server.settings_save({'app_secret':'test-secret','verified':'yes','phone_id':'123'})
    def tearDown(self):self.http.shutdown();self.http.server_close();super().tearDown()
    def get(self,path): return json.loads(self.request(path,cookie=self.cookie)[1])
    def post(self,path,payload):
        code,body,_=self.request(path,payload,self.cookie);return code,json.loads(body)

class ReportsNameColumnTests(HttpTests):
    """Reports → Message activity: each row names the contact (full name exactly as saved) next to the phone number, and the export has it too."""
    def test_the_message_list_names_the_person_with_their_phone_number_under_it_and_the_full_saved_name(self):
        js=self.request('/reports.js')[1].decode()                                         # the old inline table moved into the new Reports page
        i=js.index('function rpPaintMsgs()');body=js[i:i+2600]
        self.assertIn('<th>Person</th><th>Campaign</th><th>Status</th><th>Sent</th>',body)
        self.assertIn("<b>${esc(x.name||'(no name)')}</b><small>${esc(x.phone)}</small>",body)   # the name as saved, escaped, never split or shortened, phone number beneath
        self.assertNotIn('split(',body);self.assertNotIn('.slice(0,1)',body.replace("(x.name||'#')[0]",''))
        self.assertNotIn('function reports()',self.request('/app.js')[1].decode())
    def test_names_are_looked_up_by_contact_id_then_by_phone(self):
        js=self.request('/app.js')[1].decode();i=js.index('function contactIndex()');f=js[i:i+330]
        self.assertIn('id.get(d.contact)||ph.get(d.phone)',f);self.assertIn('c&&c.name?c.name:',f)
    def test_the_exported_report_starts_with_the_name(self):
        js=self.request('/app.js')[1].decode()
        self.assertIn("[['name','phone','campaign','status','created','error'],...state.deliveries.map(d=>[nf(d),d.phone,",js)
    def test_phones_get_a_compact_layout_with_the_status_still_visible(self):
        css=self.request('/style.css')[1].decode()
        for sel in ('.report-table .title-cell .rep-meta','.report-table .col-phone','.report-table .col-camp','.report-table .col-created'): self.assertIn(sel,css,sel)

class CampaignRunDataTests(ApiCase):
    """The data the Date & time column relies on: when a one-time campaign runs, next_run is cleared but every delivery keeps the run time."""
    def test_a_finished_one_time_campaign_keeps_its_run_time_on_the_deliveries(self):
        due=(datetime.now(timezone.utc)-timedelta(minutes=1)).replace(microsecond=0).isoformat()
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Arta','+355691234567','Clients',1)")
            c.execute("INSERT INTO campaigns(name,body,template,language,tag,repeat,next_run,status) VALUES('C','Hi','','sq','Clients','once',?,'scheduled')",(due,))
        og=server.graph;server.graph=lambda *a,**k:{'messages':[{'id':'wamid.1'}]}
        try:server.tick();server.tick()
        finally:server.graph=og
        state=self.get('/api/state')
        self.assertIsNone(state['campaigns'][0]['next_run'])                                                  # why the old column said "Not scheduled"
        self.assertTrue(state['deliveries']);self.assertTrue(all(d['run']==due for d in state['deliveries']))   # ...and where the real time is kept

class ContactAddTests(ApiCase):
    """Adding one person by hand: same phone rules as the import, never a duplicate, never re-opting someone who opted out."""
    def contacts(self): return {c['phone']:c for c in self.get('/api/state')['contacts']}
    def lists(self): return {l['name']:l for l in self.get('/api/state')['lists']}
    def add(self,**kw): return self.post('/api/contact/add',kw)
    def test_a_person_added_with_consent_is_opted_in_and_gets_campaigns(self):
        code,r=self.add(name='  Arta   Hoxha ',phone='069 123 4567',consent=True)
        self.assertEqual(code,200);self.assertEqual((r['created'],r['status'],r['name'],r['phone']),(True,'opted_in','Arta Hoxha','+355691234567'))
        c=self.contacts()['+355691234567'];self.assertEqual((c['name'],c['source'],c['status'],c['lists']),('Arta Hoxha','manual','opted_in',[]))
        with server.connect() as cn: self.assertEqual([x['phone'] for x in server.audience_contacts(cn,'All contacts')],['+355691234567'])
    def test_without_consent_the_person_is_pending_and_gets_nothing(self):
        for consent in (False,None,'yes',1):                                   # only a real true counts, like the import's tick box
            code,r=self.add(name='Besa',phone='+355 69 555 0001',consent=consent) if consent is not None else self.add(name='Besa',phone='+355 69 555 0001')
            self.assertEqual(code,200);self.assertEqual(r['status'],'pending')
            self.assertEqual(self.contacts()['+355695550001']['status'],'pending')
            with server.connect() as cn: self.assertEqual(server.audience_contacts(cn,'All contacts'),[]);cn.execute('DELETE FROM contacts')
    def test_the_phone_number_is_checked_and_the_name_cleaned(self):
        for bad in ('','12345','+44 20 7946 0958','abc'):
            code,r=self.add(phone=bad,consent=True);self.assertEqual(code,400,bad);self.assertIn('+355',r['error']) if bad else None
        self.assertEqual(self.post('/api/contact/add',{'consent':True})[0],400)
        self.assertEqual(self.contacts(),{})
        code,r=self.add(name='A\x00B\x07 '+'x'*300,phone='0691110000',consent=True);self.assertEqual(code,200)
        n=self.contacts()['+355691110000']['name'];self.assertTrue(n.startswith('AB x') and len(n)==120,n)
    def test_a_number_that_is_already_there_is_never_duplicated(self):
        self.add(name='Arta',phone='0691234567',consent=True)
        code,r=self.add(name='Someone else',phone='+355 69 123 4567',consent=True)
        self.assertEqual((code,r['created'],r['status']),(200,False,'opted_in'));self.assertEqual(len(self.contacts()),1)
        self.assertEqual(self.contacts()['+355691234567']['name'],'Arta')           # the name already there is kept
        self.add(phone='0692222222',consent=False)                                  # saved as pending without a name...
        code,r=self.add(name='Pink',phone='0692222222',consent=True)                # ...later confirmed: now opted in, and named
        self.assertEqual((r['created'],r['status'],r['name']),(False,'opted_in','Pink'));self.assertEqual(len(self.contacts()),2)
    def test_someone_who_opted_out_stays_opted_out(self):
        self.add(name='Leart',phone='0693333333',consent=True);cid=self.contacts()['+355693333333']['id']
        self.assertEqual(self.post('/api/contact/status',{'id':cid,'status':'opted_out'})[0],200)
        code,r=self.add(phone='0693333333',consent=True,list='Back again')
        self.assertEqual((code,r['created'],r['status']),(200,False,'opted_out'))
        self.assertEqual(self.contacts()['+355693333333']['status'],'opted_out')
        with server.connect() as cn: self.assertEqual(server.audience_contacts(cn,'All contacts'),[])
    def test_the_person_can_go_straight_into_a_list(self):
        code,r=self.add(name='Arta',phone='0691234567',consent=True,list='  Hotels ')
        self.assertEqual((code,r['list'],r['added_to_list']),(200,'Hotels',True));lid=self.lists()['Hotels']['id']
        self.assertEqual(self.contacts()['+355691234567']['lists'],[lid])
        code,r=self.add(name='Besa',phone='0692345678',consent=True,list='hotels')    # capitals and accents are ignored, so no second list
        self.assertEqual(len(self.lists()),1);self.assertEqual(self.lists()['Hotels']['people'],2)
        code,r=self.add(name='Pink',phone='0693456789',consent=False,list_id=lid);self.assertEqual((code,r['list']),(200,'Hotels'))
        self.assertEqual(self.lists()['Hotels']['people'],3);self.assertEqual(self.lists()['Hotels']['opted_in'],2)
        code,r=self.add(phone='0693456789',list_id=lid);self.assertEqual((r['created'],r['added_to_list']),(False,False))   # already in it
    def test_a_list_that_is_gone_stops_the_whole_add(self):
        code,r=self.add(name='Arta',phone='0691234567',consent=True,list_id=999);self.assertEqual(code,400);self.assertIn('no longer exists',r['error'])
        self.assertEqual(self.contacts(),{})
    def test_adding_a_contact_needs_a_login(self):
        self.assertEqual(self.request('/api/contact/add',{'phone':'0691234567','consent':True})[0],401)

class CampaignEditTests(ApiCase):
    """A scheduled campaign can be changed, paused or cancelled until it starts sending; a draft can be edited or deleted."""
    def setUp(self):
        super().setUp()
        with server.connect() as c:
            for i in range(3): c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed,created,source) VALUES(?,?,?,1,0,?,'import')",('P%d'%i,'+35569000000%d'%i,'Clients',server.now()))
        self.original=server.templates
        server.templates=lambda:[{'name':'t','language':'sq','status':'APPROVED','supported':True,'body':'Hi {{1}}'},{'name':'u','language':'sq','status':'APPROVED','supported':True,'body':'Hello {{1}}'}]
    def tearDown(self): server.templates=self.original;super().tearDown()
    def future(self,hours=1): return (datetime.now(timezone.utc)+timedelta(hours=hours)).isoformat()
    def form(self,**kw): return {'name':'Offer','kind':'Promotion','repeat':'once','schedule':True,'template':'t','language':'sq','tag':'All contacts','next_run':self.future(),**kw}
    def campaigns(self): return {c['name']:c for c in self.get('/api/state')['campaigns']}
    def make(self,**kw):
        self.assertEqual(self.post('/api/campaign',self.form(**kw))[0],200);return self.campaigns()[kw.get('name','Offer')]
    def set(self,cid,**cols):
        with server.connect() as c: c.execute('UPDATE campaigns SET '+','.join(k+'=?' for k in cols)+' WHERE id=?',(*cols.values(),cid))
    def test_a_scheduled_campaign_can_be_changed_before_it_sends(self):
        c=self.make();later=self.future(5)
        code,_=self.post('/api/campaign/update',self.form(id=c['id'],name='Offer v2',template='u',next_run=later,repeat='weekly'));self.assertEqual(code,200)
        n=self.campaigns();self.assertEqual(list(n),['Offer v2']);x=n['Offer v2']
        self.assertEqual((x['id'],x['status'],x['template'],x['body'],x['repeat'],x['created']),(c['id'],'scheduled','u','Hello {{1}}','weekly',c['created']))
        self.assertEqual(datetime.fromisoformat(x['next_run']),datetime.fromisoformat(later))
    def test_the_same_checks_apply_when_editing(self):
        c=self.make()
        for bad,msg in [({'name':'  '},'name'),({'next_run':(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()},'future'),({'tag':'list:999'},'no longer exists'),({'template':'nope'},'approved'),({'repeat':'hourly'},'valid schedule')]:
            code,r=self.post('/api/campaign/update',self.form(id=c['id'],**bad));self.assertEqual(code,400,bad);self.assertIn(msg,r['error'])
        self.assertEqual(self.campaigns()['Offer'],c)                                                 # nothing changed
        self.assertEqual(self.post('/api/campaign/update',self.form(id=9999))[0],400)
    def test_saving_a_scheduled_campaign_as_a_draft_pauses_it(self):
        c=self.make()
        code,_=self.post('/api/campaign/update',{**self.form(id=c['id'],name='Paused'),'schedule':False});self.assertEqual(code,200)
        x=self.campaigns()['Paused'];self.assertEqual((x['id'],x['status'],x['next_run']),(c['id'],'draft',None))
        with server.connect() as cn: self.assertEqual(cn.execute("SELECT COUNT(*) FROM campaigns WHERE status='scheduled'").fetchone()[0],0)
        self.assertEqual(self.post('/api/campaign/update',self.form(id=c['id'],name='Paused'))[0],200);self.assertEqual(self.campaigns()['Paused']['status'],'scheduled')   # and back again
    def test_a_campaign_that_has_started_cannot_be_edited(self):
        c=self.make()
        for status in ('active','completed','cancelled'):
            self.set(c['id'],status=status)
            code,r=self.post('/api/campaign/update',self.form(id=c['id'],name='Too late'));self.assertEqual(code,400,status);self.assertIn('can’t be edited',r['error'])
        self.assertEqual(self.campaigns()['Offer']['name'],'Offer')
    def test_a_recurring_campaign_is_locked_while_a_run_is_in_flight_but_editable_between_runs(self):
        c=self.make(repeat='weekly');cid=c['id']
        with server.connect() as cn:
            did=cn.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,1,'+355690000000','queued',?)",(cid,server.now(),server.now())).lastrowid
        code,r=self.post('/api/campaign/update',self.form(id=cid,name='Mid-run',repeat='weekly'));self.assertEqual(code,400);self.assertIn('sending right now',r['error'])
        with server.connect() as cn: cn.execute("UPDATE deliveries SET status='sending' WHERE id=?",(did,))
        self.assertEqual(self.post('/api/campaign/update',self.form(id=cid,name='Mid-run',repeat='weekly'))[0],400)
        with server.connect() as cn: cn.execute("UPDATE deliveries SET status='delivered' WHERE id=?",(did,))
        self.assertEqual(self.post('/api/campaign/update',self.form(id=cid,name='Next week',repeat='weekly'))[0],200)   # the first run is done; edits apply to the next one
        self.assertEqual(self.campaigns()['Next week']['status'],'scheduled')
    def test_cancelling_stops_a_campaign_and_its_queued_messages(self):
        c=self.make()
        with server.connect() as cn:
            cn.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,1,'+355690000000','queued',?)",(c['id'],server.now(),server.now()))
            cn.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,2,'+355690000001','delivered',?)",(c['id'],server.now(),server.now()))
        self.assertEqual(self.post('/api/campaign/cancel',{'id':c['id']})[0],200)
        self.assertEqual(self.campaigns()['Offer']['status'],'cancelled')
        with server.connect() as cn: self.assertEqual([r[0] for r in cn.execute('SELECT status FROM deliveries ORDER BY id')],['cancelled','delivered'])
    def test_a_finished_campaign_cannot_be_cancelled_or_turned_into_something_else(self):
        c=self.make();self.set(c['id'],status='completed')
        code,r=self.post('/api/campaign/cancel',{'id':c['id']});self.assertEqual(code,400);self.assertEqual(self.campaigns()['Offer']['status'],'completed')
        self.assertEqual(self.post('/api/campaign/cancel',{'id':9999})[0],400)
        self.set(c['id'],status='active');self.assertEqual(self.post('/api/campaign/cancel',{'id':c['id']})[0],200)                # stopping a run that is under way is allowed
    def test_drafts_can_be_edited_and_deleted_but_nothing_else_is_deletable(self):
        self.assertEqual(self.post('/api/campaign',{**self.form(name='Draft'),'schedule':False})[0],200);d=self.campaigns()['Draft']
        self.assertEqual((d['status'],d['next_run']),('draft',None))
        self.assertEqual(self.post('/api/campaign/update',{**self.form(id=d['id'],name='Draft 2'),'schedule':False})[0],200);self.assertEqual(list(self.campaigns()),['Draft 2'])
        self.assertEqual(self.post('/api/campaign/update',self.form(id=d['id'],name='Draft 2'))[0],200);self.assertEqual(self.campaigns()['Draft 2']['status'],'scheduled')
        code,r=self.post('/api/campaign/delete',{'id':d['id']});self.assertEqual(code,400);self.assertIn('Only drafts',r['error'])      # scheduled: cancel it instead
        self.post('/api/campaign/update',{**self.form(id=d['id'],name='Draft 2'),'schedule':False})
        self.assertEqual(self.post('/api/campaign/delete',{'id':d['id']})[0],200);self.assertEqual(self.campaigns(),{})
        self.assertEqual(self.post('/api/campaign/delete',{'id':d['id']})[0],400)
    def test_editing_cancelling_and_deleting_need_a_login(self):
        for path in ('update','cancel','delete'): self.assertEqual(self.request('/api/campaign/'+path,{'id':1})[0],401)

class MessagedTabTests(ApiCase):
    """Conversations → "Messaged by us": everyone a campaign reached (or we replied to), even people who never wrote back, with their lists and campaigns."""
    def seed(self):
        ids={}
        with server.connect() as c:
            for n,p in [('Arta','+355691110001'),('Besa','+355691110002'),('Dritan','+355691110003'),('Elda Failed','+355691110004')]:
                ids[n]=c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES(?,?,'Clients',1)",(n,p)).lastrowid
            for i,n in ((1,'Black Friday'),(2,'Spring offer')):
                c.execute("INSERT INTO campaigns(id,name,body,template,language,tag,repeat,status) VALUES(?,?,'Hi','','sq','Clients','once','completed')",(i,n))
            for camp,who,status,when in ((1,'Arta','read','2026-11-16T11:00:00+00:00'),(1,'Besa','delivered','2026-11-16T11:00:01+00:00'),(2,'Dritan','sent','2026-11-17T08:00:00+00:00'),(1,'Elda Failed','failed','2026-11-16T11:00:02+00:00')):
                ph=c.execute('SELECT phone FROM contacts WHERE id=?',(ids[who],)).fetchone()[0]
                c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,?,?,?,?)",(camp,when,ids[who],ph,status,when))
            c.execute("INSERT INTO lists(id,name) VALUES(1,'Restaurants'),(2,'Hotels')")
            c.execute("INSERT INTO list_members(list_id,contact_id) VALUES(1,?),(1,?),(2,?)",(ids['Arta'],ids['Besa'],ids['Dritan']))
            now=server.now()
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES('w1','+355691110001','Arta','in','text','Faleminderit',  'received',?,0)",(now,))
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES('w2','+355699990009','Zed Stranger','in','text','Hello','received',?,0)",(now,))
        return ids
    def rows(self): return {r['phone']:r for r in self.get('/api/conversations')['conversations']}
    def test_people_a_campaign_reached_are_listed_even_if_they_never_replied(self):
        self.seed();b=self.rows()['+355691110002']
        self.assertEqual((b['name'],b['chat'],b['sent'],b['window'],b['unread']),('Besa',False,True,False,0))
        self.assertEqual((b['preview'],b['last_direction'],b['sent_status'],b['last']),('Campaign: Black Friday','campaign','delivered','2026-11-16T11:00:01+00:00'))
    def test_someone_who_replied_to_a_campaign_is_both_a_chat_and_messaged(self):
        self.seed();a=self.rows()['+355691110001']
        self.assertEqual((a['chat'],a['sent'],a['campaigns'],a['sent_status'],a['unread']),(True,True,[1],'read',1))
        self.assertEqual(a['preview'],'Faleminderit')            # the chat itself is unchanged; the campaign line is separate
        self.assertEqual(a['sent_preview'],'Campaign: Black Friday')
    def test_people_who_only_wrote_to_us_are_not_messaged(self):
        self.seed();z=self.rows()['+355699990009']
        self.assertEqual((z['chat'],z['sent'],z['campaigns'],z['lists']),(True,False,[],[]))
    def test_a_free_text_reply_of_ours_counts_as_messaging_them(self):
        self.seed()
        with server.connect() as c: c.execute("INSERT INTO messages(phone,direction,kind,body,status,created,seen) VALUES('+355699990009','out','text','Ok','delivered',?,1)",(server.now(),))
        self.assertTrue(self.rows()['+355699990009']['sent'])
    def test_failed_sends_do_not_count_as_messaged(self):
        self.seed();self.assertNotIn('+355691110004',self.rows())
        with server.connect() as c: c.execute("INSERT INTO messages(phone,direction,kind,body,status,created,seen) VALUES('+355699990009','out','text','Ok','failed',?,1)",(server.now(),))
        self.assertFalse(self.rows()['+355699990009']['sent'])
    def test_each_person_carries_their_lists_and_campaigns(self):
        self.seed();r=self.rows()
        self.assertEqual((r['+355691110001']['lists'],r['+355691110003']['lists']),([1],[2]))
        self.assertEqual(r['+355691110003']['campaigns'],[2]);self.assertEqual(r['+355691110003']['sent_preview'],'Campaign: Spring offer')
    def test_older_chats_beyond_the_newest_300_stay_if_we_messaged_them(self):
        self.seed()
        with server.connect() as c:
            c.executemany("INSERT INTO messages(phone,direction,kind,body,status,created,seen) VALUES(?,'in','text','hi','received',?,1)",[('+3556911%05d'%i,'2026-11-10T10:%02d:%02d+00:00'%(i//60%60,i%60)) for i in range(400)])
            c.execute("INSERT INTO messages(phone,direction,kind,body,status,created,seen) VALUES('+355691110002','in','text','old','received','2026-01-01T00:00:00+00:00',1)")
        r=self.rows();self.assertIn('+355691110002',r);self.assertTrue(r['+355691110002']['chat'] and r['+355691110002']['sent'])
        self.assertEqual(sum(1 for x in r.values() if x['chat'] and not x['sent']),299)   # the newest 300 chats keep Zed and Arta; Besa rides along as the 301st
        self.assertEqual(len(r),302)                                                     # plus Dritan, who never wrote back
    def test_the_quick_unread_check_skips_the_list(self):
        self.seed();r=self.get('/api/conversations?light=1')
        self.assertEqual(r['conversations'],[]);self.assertEqual(r['unread'],2);self.assertIn('senders',r)
        self.assertGreater(len(self.get('/api/conversations')['conversations']),0)
    def test_the_thread_of_someone_who_never_replied_shows_the_campaign_and_a_closed_window(self):
        self.seed();t=self.get('/api/thread?phone=%2B355691110002')
        self.assertEqual([(m['direction'],m['kind'],m['status']) for m in t['messages']],[('out','template','delivered')])
        self.assertFalse(t['window']['open'])
    def test_page_has_the_tabs_filter_search_and_remembers_the_tab(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('data-conv-tab','\'All chats\'','\'Messaged by us\'','Everyone we messaged (','<optgroup label="Lists">','<optgroup label="Campaigns">','id="conv-search"','id="conv-filter"',"verdant_convtab","api('conversations?light=1')"):
            self.assertIn(needle,js,needle)
        self.assertIn("convFilter='all';convQuery='';chat=null",js)      # switching sender starts clean
    def test_styles_and_pink_words_for_the_new_controls(self):
        css=self.request('/style.css')[1].decode()
        for sel in ('.conv-side','.conv-tools','.conv-count','.conv-st','.conv-filter[hidden]'): self.assertIn(sel,css,sel)
        self.assertIn(':root[data-theme=dark] .conv-count',css);self.assertIn(':root[data-theme=pink] .conv-count',css)
        pink=self.request('/pink.js')[1].decode()
        for w in ('"All chats"','"Messaged by us"'): self.assertIn(w,pink,w)

class UsageTests(ConversationTests):
    def setUp(self):
        super().setUp();server.settings_save({'waba':'555','token':'t'});server._usage_cache.clear()
    def day(self,d): return int(datetime(2026,11,d,12,tzinfo=timezone.utc).timestamp())
    def sample(self):
        return {'pricing_analytics':{'data':[{'data_points':[
            {'start':self.day(2),'end':self.day(3),'pricing_category':'MARKETING','pricing_type':'REGULAR','volume':10,'cost':0.5},
            {'start':self.day(2),'end':self.day(3),'pricing_category':'SERVICE','pricing_type':'FREE_CUSTOMER_SERVICE','volume':40,'cost':0},
            {'start':self.day(3),'end':self.day(4),'pricing_category':'MARKETING','pricing_type':'REGULAR','volume':5,'cost':0.25},
            {'start':self.day(3),'end':self.day(4),'pricing_category':'UTILITY','pricing_type':'REGULAR','volume':2,'cost':0.02}]}]}}
    def test_usage_uses_meta_figures_and_sums_costs(self):
        calls=[];original=server.graph;server.graph=lambda path,payload=None:(calls.append(path) or self.sample())
        try:r=self.get('/api/usage')
        finally:server.graph=original
        self.assertEqual(r['source'],'meta');self.assertEqual((r['marketing']['volume'],round(r['marketing']['cost'],2)),(15,0.75))
        self.assertEqual((r['service_used'],r['service_left']),(40,960));self.assertAlmostEqual(r['total_cost'],0.77)
        self.assertEqual([d['paid'] for d in r['daily']],[10,7]);self.assertTrue(calls[0].startswith('555?fields=pricing_analytics.start('))
    def test_usage_falls_back_to_own_log_when_meta_fails(self):
        with server.connect() as c:
            c.execute("INSERT INTO campaigns(id,name,body,template) VALUES(1,'T','x','welcome')");c.execute("INSERT INTO campaigns(id,name,body,template) VALUES(2,'F','x','')")
            for i,(camp,st) in enumerate([(1,'delivered'),(1,'read'),(1,'accepted'),(1,'failed'),(2,'delivered'),(2,'sent')]):
                c.execute("INSERT INTO contacts(id,name,phone,consent) VALUES(?,?,?,1)",(i+1,'n',f'+3556900000{i}'));c.execute("INSERT INTO deliveries(campaign,contact,phone,status,created) VALUES(?,?,?,?,?)",(camp,i+1,f'+3556900000{i}',st,server.now()))
        self.inbound()
        def boom(*a,**k): raise ValueError('(#200) Missing permission')
        original=server.graph;server.graph=boom
        try:r=self.get('/api/usage')
        finally:server.graph=original
        self.assertEqual((r['source'],r['meta_error']),('local','(#200) Missing permission'))
        self.assertEqual((r['local']['templates_delivered'],r['local']['templates_in_transit'],r['local']['free_text_sent'],r['local']['incoming']),(2,1,2,1))
        self.assertEqual((r['service_used'],r['service_left']),(2,998))
    def test_usage_requires_login_and_is_per_sender(self):
        self.assertEqual(self.request('/api/usage')[0],401)

import reports, reports_export, minipdf

class ReportsSeed:
    """Shared sample data for the Reports tests."""
    TZ=server.TZ
    def seed(self):
        """Two campaigns, 8 messages on one day: 3 read (one replied, one clicked), 2 delivered, 1 sent, 1 failed (not on WhatsApp), 1 failed (held back)."""
        day=(datetime.now(timezone.utc)-timedelta(days=2)).replace(hour=10,minute=0,second=0,microsecond=0)
        t=lambda m:(day+timedelta(minutes=m)).isoformat()
        with server.connect() as c:
            c.execute("INSERT INTO lists(id,name) VALUES(1,'Hotels')")
            for i in range(8): c.execute("INSERT INTO contacts(id,name,phone,tag,consent) VALUES(?,?,?,?,1)",(i+1,f'Person {i+1}',f'+3556911100{i:02d}','Hotels'))
            for cid,nm in ((1,'Spring'),(2,'Autumn')): c.execute("INSERT INTO campaigns(id,name,body,template,language,tag,repeat,status,track) VALUES(?,?,'Hi','','sq','Hotels','once','completed',1)",(cid,nm))
            plan=[(1,1,'read'),(1,2,'read'),(1,3,'read'),(1,4,'delivered'),(2,5,'delivered'),(2,6,'sent'),(2,7,'failed'),(2,8,'failed')]
            errs={7:'[{"code":131026,"title":"Message undeliverable"}]',8:'[{"code":131049,"title":"healthy ecosystem"}]'}
            for n,(camp,who,st) in enumerate(plan):
                c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created,error,message_id,delivered_at,read_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(camp,t(0),who,f'+3556911100{who-1:02d}',st,t(n),errs.get(who),f'w{who}',t(n+1) if st in('delivered','read') else None,t(n+2) if st=='read' else None))
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES('r1','+355691110000','Person 1','in','text','Yes please','received',?,0)",(t(60),))
            for who,delivery in ((1,1),):
                c.execute("INSERT INTO links(id,code,delivery,campaign,contact,phone,url,label,created) VALUES(1,'abcdef1',1,1,1,'+355691110000','https://example.com/menu','Menu',?)",(t(0),))
                c.execute("INSERT INTO link_clicks(link,at,bot,agent) VALUES(1,?,0,'Mozilla/5.0 (iPhone)'),(1,?,0,'Mozilla/5.0'),(1,?,1,'WhatsApp/2.23')",(t(30),t(40),t(31)))
    def per(self,days='30'):
        with server.connect() as c: first=c.execute('SELECT MIN(created) FROM deliveries').fetchone()[0]
        return reports.period({'days':days},self.TZ,first)
    FLT={'tests':False,'campaign':None,'list':None}

class ReportsEngineTests(ReportsSeed,ApiCase):
    """Reports → the numbers: periods, per-campaign figures, failure reasons, links and the message list."""
    def test_periods_are_whole_days_with_an_equally_long_window_before(self):
        now=datetime(2026,11,19,15,0,tzinfo=self.TZ)
        p=reports.period({'days':'7'},self.TZ,None,now=now)
        self.assertEqual((p['from'],p['to'],p['days']),('2026-11-13','2026-11-19',7));self.assertEqual((p['prev']['from'],p['prev']['to']),('2026-11-06','2026-11-12'))
        for key,n in (('14',14),('30',30),('60',60),('90',90)): self.assertEqual(reports.period({'days':key},self.TZ,None,now=now)['days'],n)
        self.assertEqual(reports.period({'days':'today'},self.TZ,None,now=now)['days'],1)
        self.assertEqual(reports.period({'days':'bogus'},self.TZ,None,now=now)['days'],30)                      # an unknown choice never breaks the page
        c=reports.period({'from':'2026-11-10','to':'2026-11-01'},self.TZ,None,now=now)                         # dates the wrong way round are put right
        self.assertEqual((c['key'],c['from'],c['to'],c['days']),('custom','2026-11-01','2026-11-10',10))
        a=reports.period({'days':'all'},self.TZ,'2026-09-01T08:00:00+00:00',now=now);self.assertEqual((a['from'],a['prev']),('2026-09-01',None))
        self.assertEqual(reports.period({'days':'365'},self.TZ,None,now=now)['granularity'],'week')
        with self.assertRaises(ValueError): reports.period({'from':'not-a-date'},self.TZ,None,now=now)
        with self.assertRaises(ValueError): reports.period({'from':'1990-01-01','to':'2026-01-01'},self.TZ,None,now=now)
    def test_overview_numbers_add_up_and_split_read_delivered_sent_failed(self):
        self.seed()
        with server.connect() as c: rep=reports.build(c,self.per(),self.FLT,self.TZ)
        k=rep['kpis']['cur']
        self.assertEqual((k['attempted'],k['read'],k['failed']),(8,3,2));self.assertEqual(k['delivered'],5)   # "delivered" means reached the phone, so read ones are included
        self.assertEqual(k['replied'],1);self.assertEqual((k['clicks'],k['clickers']),(2,1))                              # the program visit is not a person
        self.assertEqual(rep['links']['bot_hits'],1);self.assertTrue(rep['has_data'])
        day=[d for d in rep['daily'] if d['attempted']];self.assertEqual(len(day),1);self.assertEqual(day[0]['attempted'],8)
        self.assertEqual({f['code'] for f in rep['failures']},{131026,131049});self.assertTrue(all(f['title'] and f['count']==1 for f in rep['failures']))
        self.assertEqual({c['name'] for c in rep['campaigns']},{'Spring','Autumn'});self.assertTrue(rep['insights'])
    def seed_retry(self):
        """Campaign 'Big' fails for 5 numbers, 'Big (retry)' fails for the same 5 (one written another way); then 'Big (retry 2)' reaches one of them. 1 more number was fine."""
        day=(datetime.now(timezone.utc)-timedelta(days=2)).replace(hour=10,minute=0,second=0,microsecond=0)
        t=lambda m:(day+timedelta(minutes=m)).isoformat()
        err='[{"code":131026,"title":"Message undeliverable"}]'
        with server.connect() as c:
            for cid,nm in ((1,'Big'),(2,'Big (retry)'),(3,'Big (retry 2)')): c.execute("INSERT INTO campaigns(id,name,body,template,language,tag,repeat,status,track) VALUES(?,?,'Hi','','sq','','once','completed',0)",(cid,nm))
            def add(camp,phone,st,m,run=None): c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created,error,message_id) VALUES(?,?,0,?,?,?,?,?)",(camp,run or t(m),phone,st,t(m),err if st=='failed' else None,f'w{camp}{phone}{m}'))
            for i in range(5): add(1,f'+3556922200{i:02d}','failed',i)
            add(1,'+355692229999','delivered',6)
            for i in range(5): add(2,f'+3556922200{i:02d}','failed',100+i)
            c.execute("UPDATE deliveries SET phone='0692220003' WHERE campaign=2 AND phone='+355692220003'")          # the same number typed the other way
            add(3,'+355692220001','delivered',200)
    def test_a_number_that_fails_again_in_a_retry_is_counted_once(self):
        self.seed_retry()
        with server.connect() as c: rep=reports.build(c,self.per(),self.FLT,self.TZ)
        k=rep['kpis']['cur']
        self.assertEqual(k['failed_messages'],10)                        # 10 failed attempts ...
        self.assertEqual(k['failed'],4)                                  # ... but 5 different numbers, and one of them was reached later
        self.assertEqual(k['failed_campaigns'],2)
        self.assertEqual(k['fail_rate'],round(4/6,4))                    # 6 different numbers were tried
        self.assertEqual(sum(d['failed'] for d in rep['daily']),4)
        self.assertEqual(sum(f['count'] for f in rep['failures']),4);self.assertEqual(rep['failures'][0]['campaigns'],2)
        by={x['name']:x for x in rep['campaigns']}
        self.assertEqual((by['Big']['failed'],by['Big (retry)']['failed']),(5,5))                         # each campaign still shows its own failures
        self.assertTrue(any('4 numbers' in i['text'] for i in rep['insights']))
    def test_one_campaign_picked_shows_its_own_failed_numbers(self):
        self.seed_retry()
        with server.connect() as c: rep=reports.build(c,self.per(),{**self.FLT,'campaign':2},self.TZ)
        self.assertEqual((rep['kpis']['cur']['failed'],rep['kpis']['cur']['failed_messages']),(5,5))
    def test_the_failed_numbers_sheet_lists_each_number_once(self):
        self.seed_retry()
        with server.connect() as c: rows=reports.all_rows_for_export(c,self.per(),self.FLT)
        got=reports.unique_failed_rows(rows)
        self.assertEqual(sorted(reports.norm_phone(r['phone']) for r in got),['355692220000','355692220002','355692220003','355692220004'])
        self.assertEqual(len(reports.unique_failed_rows(rows,True)),5)
        self.assertEqual({reports.norm_phone(p) for p in ('0692220003','+355 69 222 0003','00355692220003','355692220003','692220003')},{'355692220003'})
    def test_an_empty_period_has_no_data_and_does_not_divide_by_zero(self):
        with server.connect() as c: rep=reports.build(c,self.per('7'),self.FLT,self.TZ)
        self.assertFalse(rep['has_data']);self.assertEqual(rep['kpis']['cur']['attempted'],0);self.assertIn(rep['kpis']['cur'].get('read_rate',0),(0,None))
    def test_filters_by_campaign_and_period_and_hides_test_sends(self):
        self.seed()
        with server.connect() as c:
            c.execute("INSERT INTO campaigns(id,name,kind,body,template,language,repeat,status) VALUES(99,'Test: hello','Test','Hi','hello','sq','once','completed')")
            c.execute("INSERT INTO deliveries(campaign,run,phone,status,created) VALUES(99,?, '+355690000000','accepted',?)",(server.now(),server.now()))
            both=reports.build(c,self.per(),self.FLT,self.TZ)['kpis']['cur']['attempted']
            one=reports.build(c,self.per(),{**self.FLT,'campaign':1},self.TZ)['kpis']['cur']['attempted']
            tests=reports.build(c,self.per(),{**self.FLT,'tests':True},self.TZ)['kpis']['cur']['attempted']
            old=reports.build(c,reports.period({'from':'2020-01-01','to':'2020-01-31'},self.TZ,None),self.FLT,self.TZ)['kpis']['cur']['attempted']
        self.assertEqual((both,one,tests,old),(8,4,9,0))
    def test_one_campaign_report_has_its_own_numbers_links_and_people(self):
        self.seed()
        with server.connect() as c: r=reports.campaign_report(c,1,self.TZ)
        k=r['kpis'];self.assertEqual((k['attempted'],k['read'],k['replied'],k['clicks']),(4,3,1,2))
        self.assertEqual(len(r['links']),1);self.assertEqual((r['links'][0]['label'],r['links'][0]['clickers'],r['links'][0]['clicks']),('Menu',1,2))
        self.assertTrue(r['responders']);self.assertEqual(r['campaign']['name'],'Spring')
        with server.connect() as c:
            with self.assertRaises(ValueError): reports.campaign_report(c,999,self.TZ)
    def test_message_list_pages_filters_by_status_and_searches(self):
        self.seed()
        with server.connect() as c:
            p=reports.messages_page(c,self.per(),self.FLT,1,5,'','all',None);self.assertEqual((p['total'],len(p['rows']),p['pages']),(8,5,2))
            self.assertEqual(reports.messages_page(c,self.per(),self.FLT,2,5,'','all',None)['rows'].__len__(),3)
            self.assertEqual(reports.messages_page(c,self.per(),self.FLT,1,25,'','failed',None)['total'],2)
            self.assertEqual(reports.messages_page(c,self.per(),self.FLT,1,25,'','read',None)['total'],3)
            self.assertEqual(reports.messages_page(c,self.per(),self.FLT,1,25,'Person 3','all',None)['total'],1)
            self.assertEqual(reports.messages_page(c,self.per(),self.FLT,1,25,'Autumn','all',None)['total'],4)
            self.assertEqual(reports.messages_page(c,self.per(),self.FLT,1,25,"x'; DROP TABLE deliveries;--",'all',None)['total'],0)   # search text is never SQL
            self.assertEqual(c.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],8)
            self.assertEqual(len(reports.all_rows_for_export(c,self.per(),self.FLT)),8)
    def test_failure_reasons_are_translated_and_unknowns_stay_readable(self):
        self.assertEqual(reports.failure_info('[{"code":131026,"title":"Message undeliverable"}]')[0],131026)
        code,title,advice=reports.failure_info('(#131049) This message was not delivered to maintain healthy ecosystem engagement.');self.assertEqual(code,131049);self.assertTrue(title and advice)
        self.assertEqual(reports.failure_info('')[1],'No reason given');self.assertEqual(reports.failure_info(None)[1],'No reason given')
        c,t,a=reports.failure_info('Something odd happened');self.assertIsNone(c);self.assertEqual(t,'Something odd happened')
    def test_programs_are_told_apart_from_people(self):
        for ua in ('','WhatsApp/2.23.20','facebookexternalhit/1.1','Googlebot/2.1','Mozilla/5.0 (compatible; bingbot)','curl/8.0'): self.assertTrue(reports.looks_like_bot(ua),ua)
        for ua in ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari','Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile'): self.assertFalse(reports.looks_like_bot(ua),ua)

class ReportsEndpointTests(ReportsSeed,ApiCase):
    """The HTTP side: sign-in, bad input, exports, and the counted-link redirect."""
    def test_every_report_endpoint_needs_a_signed_in_session(self):
        for path in ('/api/report','/api/report/campaign?id=1','/api/report/messages','/api/report/export?format=xlsx&kind=data'):
            self.assertEqual(self.request(path)[0],401,path)
    def test_report_endpoint_returns_the_numbers_and_rejects_bad_dates(self):
        self.seed();r=self.get('/api/report?days=30');self.assertEqual(r['kpis']['cur']['attempted'],8)
        self.assertEqual(self.get('/api/report?days=30&campaign=2')['kpis']['cur']['attempted'],4)
        self.assertEqual(self.request('/api/report?from=garbage',cookie=self.cookie)[0],400)
        self.assertEqual(self.request('/api/report/campaign?id=999',cookie=self.cookie)[0],400)
        m=self.get('/api/report/messages?days=30&page=2&size=5&status=all');self.assertEqual((m['page'],len(m['rows'])),(2,3))
        self.assertEqual(self.get('/api/report/messages?days=30&page=-4&size=99999')['page'],1)                    # silly paging is clamped
    def test_the_four_exports_are_real_files(self):
        self.seed()
        from openpyxl import load_workbook
        for fmt,kind in (('xlsx','visual'),('xlsx','data'),('pdf','visual'),('pdf','data')):
            code,body,h=self.request(f'/api/report/export?days=30&format={fmt}&kind={kind}',cookie=self.cookie)
            self.assertEqual(code,200,(fmt,kind));self.assertIn('attachment',h['Content-Disposition']);self.assertIn(kind,h['Content-Disposition'])
            if fmt=='xlsx':
                wb=load_workbook(io.BytesIO(body));names=wb.sheetnames;self.assertTrue({'Summary','Overview'}&set(names),names)
                self.assertIn('Messages',names) if kind=='data' else None
                text=' '.join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
                self.assertIn('Person 1',text) if kind=='data' else None
                self.assertEqual(h['Content-Type'],'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            else:
                self.assertTrue(body.startswith(b'%PDF-'));self.assertIn(b'%%EOF',body[-32:]);self.assertEqual(h['Content-Type'],'application/pdf')
        self.assertEqual(self.request('/api/report/export?format=docx&kind=data',cookie=self.cookie)[0],400)
        self.assertEqual(self.request('/api/report/export?format=pdf&kind=nonsense',cookie=self.cookie)[0],400)
    def test_a_campaign_export_works_and_cannot_be_used_for_injection(self):
        self.seed();code,body,_=self.request('/api/report/export?days=30&campaign=1&format=xlsx&kind=visual',cookie=self.cookie);self.assertEqual(code,200)
        with server.connect() as c: c.execute("UPDATE contacts SET name='=HYPERLINK(\"http://evil\",\"x\")' WHERE id=1")
        code,body,_=self.request('/api/report/export?days=30&format=xlsx&kind=data',cookie=self.cookie);self.assertEqual(code,200)
        from openpyxl import load_workbook
        wb=load_workbook(io.BytesIO(body))
        for ws in wb:
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value,str) and 'evil' in cell.value: self.assertNotEqual(cell.data_type,'f',cell.value)   # a name is stored as text, never as a formula
    def test_the_pdf_writer_copes_with_long_text_and_foreign_letters(self):
        pdf=minipdf.Pdf('T','Verdant');pg=pdf.page();pg.text(40,40,'Çfarë ndodh? Éé — “quotes” 日本 ' * 8,size=10)
        pg.paragraph(40,80,'word '*400,9,200);data=pdf.render();self.assertTrue(data.startswith(b'%PDF-'))
    def test_counted_link_redirects_counts_people_and_not_programs_and_ignores_double_taps(self):
        self.seed();agent={'User-Agent':'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari'}
        class Stop(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**k): return None
        op=urllib.request.build_opener(Stop)
        def hit(code,ua):
            req=urllib.request.Request(self.base+'/l/'+code,headers=ua)
            try: r=op.open(req)
            except urllib.error.HTTPError as e: r=e
            return r.code,r.headers.get('Location')
        with server.connect() as c: before=c.execute('SELECT COUNT(*) FROM link_clicks').fetchone()[0]
        code,loc=hit('abcdef1',agent);self.assertEqual((code,loc),(302,'https://example.com/menu'))
        hit('abcdef1',agent)                                                                                      # a second tap straight away is the same person
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM link_clicks').fetchone()[0],before+1)
        hit('abcdef1',{'User-Agent':'facebookexternalhit/1.1'})
        with server.connect() as c: row=c.execute('SELECT bot FROM link_clicks ORDER BY id DESC LIMIT 1').fetchone();self.assertEqual(row[0],1)
        for bad in ('nope123','../etc/passwd','a','x'*40,'abc%20def'):
            self.assertEqual(hit(bad,agent)[0],404,bad)
        try: op.open(self.base+'/l/abcdef1')
        except urllib.error.HTTPError as e: self.assertNotIn('Set-Cookie',e.headers.keys());self.assertEqual(e.headers['Referrer-Policy'],'no-referrer')   # no cookie, and the destination is not told where the tap came from
    def test_counted_link_does_not_need_a_login_but_the_reports_do(self):
        self.seed();server.SESSIONS.clear()
        class Stop(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**k): return None
        try: r=urllib.request.build_opener(Stop).open(self.base+'/l/abcdef1')
        except urllib.error.HTTPError as e: r=e
        self.assertEqual(r.code,302);self.assertEqual(self.request('/api/report')[0],401)
    def test_a_link_never_redirects_to_something_that_is_not_a_web_address(self):
        self.seed()
        with server.connect() as c: c.execute("INSERT INTO links(code,url,created) VALUES('evil123','javascript:alert(1)',?)",(server.now(),))
        self.assertEqual(self.request('/l/evil123')[0],404)

class LinkTrackingTests(ApiCase):
    """Turning on link counting: addresses in messages and template buttons get their own short link, per person."""
    BASE='https://pc-5.example.example.net'
    def test_public_address_is_cleaned_and_must_be_https(self):
        self.assertEqual(server.clean_public_base('https://PC-5.Example.example.net/'),self.BASE)
        self.assertEqual(server.clean_public_base(''),'')
        for bad in ('http://pc.example.example.net','https://localhost','https://pc.example.example.net/path','javascript:alert(1)','https://u:p@pc.example.example.net','pc.example.example.net'):
            with self.assertRaises(ValueError,msg=bad): server.clean_public_base(bad)
    def test_settings_save_the_address_and_it_is_shared_by_both_senders(self):
        code,_=self.post('/api/settings',{'public_base':self.BASE+'/'});self.assertEqual(code,200);self.assertEqual(server.public_base(),self.BASE)
        self.assertEqual(self.post('/api/settings',{'public_base':'http://nope.example.com'})[0],400);self.assertEqual(server.public_base(),self.BASE)
        self.assertIn('public_base',server.SHARED_KEYS)
        self.assertEqual(self.get('/api/state')['settings'].get('public_base'),self.BASE)
    def test_free_text_addresses_become_counted_links_and_punctuation_stays(self):
        t=server.LinkTracker(self.BASE);out=tpl.track_text('Menu: https://example.com/menu, or see (https://example.org/a/b).',t.config)
        self.assertEqual(len(t.items),2);self.assertEqual(out.count(self.BASE+'/l/'),2);self.assertIn(',',out);self.assertTrue(out.endswith(').'))
        self.assertNotIn('example.com',out)
        again=tpl.track_text(out,t.config);self.assertEqual(again,out);self.assertEqual(len(t.items),2)             # an already counted link is left alone
        self.assertEqual(len({code for code,_,_ in t.items}),2)
    def test_a_dry_tracker_checks_addresses_but_saves_nothing(self):
        t=server.LinkTracker(self.BASE,dry=True);self.assertEqual(tpl.track_text('https://example.com/x',t.config),self.BASE+'/l/dry-run');self.assertEqual(t.items,[])
        with self.assertRaises(ValueError): server.LinkTracker(self.BASE).make('ftp://nope')
    def test_a_template_button_built_on_the_counted_address_gets_a_code_per_person(self):
        comps=[{'type':'BODY','text':'Hi'},{'type':'BUTTONS','buttons':[{'type':'URL','text':'Open','url':self.BASE+'/l/{{1}}','example':[self.BASE+'/l/abc']}]}]
        info=tpl.describe(comps);b=info['needs']['url_buttons'][0];self.assertTrue(b['url'].startswith(self.BASE+'/l/'))
        t=server.LinkTracker(self.BASE)
        out=tpl.build_send(comps,{'urls':{'0':'https://example.com/black-friday'}},'Arta',track=t.config)
        btn=[o for o in out if o.get('type')=='button'][0];code=btn['parameters'][0]['text'];self.assertEqual(len(t.items),1);self.assertEqual(t.items[0][0],code)
        self.assertEqual(t.items[0][1],'https://example.com/black-friday')
        t2=server.LinkTracker(self.BASE);out2=tpl.build_send(comps,{'urls':{'0':'https://example.com/black-friday'}},'Besa',track=t2.config)
        self.assertNotEqual(t2.items[0][0],code)                                                               # every person gets their own code
    def test_a_campaign_with_counting_sends_short_links_and_saves_them_per_person(self):
        server.settings_save({'public_base':self.BASE})
        due=(datetime.now(timezone.utc)-timedelta(minutes=1)).replace(microsecond=0).isoformat();sent=[]
        with server.connect() as c:
            for i in range(2):
                c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES(?,?,'Clients',1)",(f'P{i}',f'+35569111110{i}'))
                c.execute("INSERT INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES(?,?,?,'in','text','Hello','received',?,1)",(f'in{i}',f'+35569111110{i}',f'P{i}',server.now()))   # free text needs an open 24-hour window
            c.execute("INSERT INTO campaigns(name,body,template,language,tag,repeat,next_run,status,track) VALUES('C','Offer: https://example.com/deal','','sq','Clients','once',?,'scheduled',1)",(due,))
        og=server.graph
        def fake(path,payload=None): sent.append(payload);return {'messages':[{'id':f'wamid.{len(sent)}'}]}
        server.graph=fake
        try: server.tick();server.tick()
        finally: server.graph=og
        self.assertEqual(len(sent),2)
        bodies=[json.dumps(p) for p in sent];self.assertTrue(all(self.BASE+'/l/' in b and 'example.com' not in b for b in bodies))
        with server.connect() as c:
            rows=c.execute('SELECT code,url,phone FROM links ORDER BY id').fetchall()
        self.assertEqual(len(rows),2);self.assertEqual(len({r['code'] for r in rows}),2);self.assertTrue(all(r['url']=='https://example.com/deal' for r in rows))
    def test_counting_without_a_public_address_is_refused_with_a_plain_message(self):
        code,body=self.post('/api/campaign',{'name':'X','repeat':'once','body':'Hi','track':True})
        self.assertEqual(code,400);self.assertIn('public web address',body['error'])
    def test_the_counting_flag_is_saved_and_survives_an_edit(self):
        server.settings_save({'public_base':self.BASE})
        code,r=self.post('/api/campaign',{'name':'X','repeat':'once','body':'Hi https://example.com','track':True});self.assertEqual(code,200)
        with server.connect() as c: self.assertEqual(c.execute('SELECT track FROM campaigns').fetchone()[0],1)
        self.assertEqual(self.get('/api/state')['campaigns'][0]['track'],1)

class DeliveryTimesTests(HttpTests):
    """The webhook now remembers when WhatsApp said delivered / read, for the "time to read" figures."""
    def test_delivered_and_read_times_are_kept_once(self):
        server.settings_save({'app_secret':'test-secret'})
        with server.connect() as c: c.execute("INSERT INTO deliveries(message_id,status) VALUES('m1','accepted')")
        def send(status,ts):
            p={'entry':[{'changes':[{'value':{'statuses':[{'id':'m1','status':status,'timestamp':str(ts)}]}}]}]}
            sig='sha256='+hmac.new(b'test-secret',json.dumps(p).encode(),hashlib.sha256).hexdigest()
            self.assertEqual(self.request('/webhook',p,headers={'X-Hub-Signature-256':sig})[0],200)
        send('delivered',1790000000);send('read',1790000600);send('read',1790009999)
        with server.connect() as c: r=c.execute('SELECT status,delivered_at,read_at FROM deliveries').fetchone()
        self.assertEqual(r['status'],'read');self.assertTrue(r['delivered_at'] and r['read_at']);self.assertLess(r['delivered_at'],r['read_at'])
        self.assertTrue(r['read_at'].startswith(datetime.fromtimestamp(1790000600,timezone.utc).isoformat()[:16]))   # the first "read" wins, later ones don't move it

class ReportsPageTests(HttpTests):
    """The page itself: the new script is served, the old inline report is gone, and the layout classes the screens rely on exist."""
    def test_reports_script_is_served_and_loaded_by_the_page(self):
        code,body,h=self.request('/reports.js');self.assertEqual(code,200);self.assertIn('javascript',h['Content-Type'])
        self.assertIn('<script src="/reports.js" defer></script>',self.request('/')[1].decode())
        js=body.decode()
        for f in ('function rpMount','function rpOverview','function rpLine','function rpHeat','function rpExport','function rpLinks'): self.assertIn(f,js)
        app=self.request('/app.js')[1].decode();self.assertNotIn('function reports()',app);self.assertIn('rpMount()',app)
    def test_the_script_has_every_period_the_user_asked_for_and_a_custom_range(self):
        js=self.request('/reports.js')[1].decode()
        for label in ('7 days','14 days','30 days','60 days','90 days','Custom','Today','All time'): self.assertIn(label,js,label)
        for t in ('Overview','Campaigns','Messages','Links','Audience'): self.assertIn(t,js,t)
        for f in ('xlsx','pdf','visual','data'): self.assertIn(f,js,f)
    def test_the_reports_styles_exist_in_every_theme_and_do_not_use_a_layout_class_name_twice(self):
        css=self.request('/style.css')[1].decode()
        for sel in ('.rp-kpi','.rp-cell','.rp-seg','.rp-legend-list','.rp-table'): self.assertIn(sel,css,sel)
        self.assertIn(':root[data-theme=dark] .rp-',css);self.assertIn(':root[data-theme=pink] .rp-',css)
        self.assertIn('--rp-read',css);self.assertNotIn('.rp-cell.empty',css)                                          # ".empty" is a page-wide class with big padding
        self.assertIn('Content-Security-Policy',''.join(self.request('/')[2].keys()))
    def test_the_script_never_builds_html_from_unescaped_names(self):
        js=self.request('/reports.js')[1].decode()
        for bad in ('${x.name}','${p.name}','${c.name}','${d.name}','${x.phone}','${p.phone}'): self.assertNotIn(bad,js,bad)


import buttonclicks
class FakeMeta:
    """Stands in for Meta's Graph API: records every call, answers template lists and analytics, and can refuse."""
    def __init__(self,day,enabled=False,fail_analytics=None,templates=None,refuse=(),members=None):
        self.calls=[];self.enabled=enabled;self.fail=fail_analytics;self.day=day;self.refuse=set(refuse);self.members=members or {}
        self.templates=templates if templates is not None else [('21','promo_a','MARKETING'),('22','promo_b','UTILITY'),('23','free_form','AUTHENTICATION')]
    def points(self):
        start=int(datetime.fromisoformat(self.day).replace(tzinfo=timezone.utc).timestamp())
        return [{'template_id':'21','start':start,'end':start+86400,'sent':4,'delivered':4,'read':3,
                 'clicked':[{'type':'url_button','button_content':'Visit','count':10},{'type':'unique_url_button','button_content':'Visit','count':8},{'type':'quick_reply_button','button_content':'Stop','count':2}]},
                {'template_id':'22','start':start,'end':start+86400,'sent':4,'delivered':3,'read':1,'clicked':[{'type':'url_button','button_content':'Menu','count':3}]}]
    def __call__(self,path,payload=None):
        self.calls.append((path,payload));node=path.split('?')[0].split('/')[0]
        if path.split('?')[0].endswith('/phone_numbers'):                                   # which phone numbers an account lists
            if node in self.members: return {'data':[{'id':i} for i in self.members[node]]}
            raise ValueError('(#100) Unsupported get request')
        if node in self.refuse and ('is_enabled_for_insights' in path or '/template_analytics' in path): raise ValueError('(#10) This operation can not be performed on SMB business type')
        if path.endswith('?is_enabled_for_insights=true'): self.enabled=True;return {'id':'999'}
        if '?fields=is_enabled_for_insights' in path: return {'is_enabled_for_insights':self.enabled}
        if '/message_templates' in path: return {'data':[{'id':i,'name':n,'category':c} for i,n,c in self.templates]}
        if '/template_analytics' in path:
            if self.fail: raise ValueError(self.fail)
            if not self.enabled: raise ValueError('(#100) Template analytics is not enabled for this account')
            return {'data':[{'granularity':'DAILY','product_type':'cloud_api','data_points':self.points()}]}
        raise ValueError('unexpected '+path)
    def asked(self,text): return [p for p,_ in self.calls if text in p]

class MetaClicksTests(ReportsSeed,ApiCase):
    """Link clicks counted by Meta (template button analytics): nothing runs through this computer, so customers never depend on it."""
    def setUp(self):
        super().setUp();server._insights_probed.clear();self._graph=server.graph;self._hints=server.INSIGHTS_NODE_HINTS;server.INSIGHTS_NODE_HINTS={}
        server.settings_save({'waba':'999','token':'t','verified':'yes','phone_id':'555'})
    def tearDown(self): server.graph=self._graph;server.INSIGHTS_NODE_HINTS=self._hints;super().tearDown()
    def day(self): return (datetime.now(timezone.utc)-timedelta(days=2)).date().isoformat()
    def seed_meta(self,same_template=False,on=True):
        self.seed()
        with server.connect() as c:
            c.execute('DELETE FROM link_clicks');c.execute('DELETE FROM links')                      # only Meta counts clicks here
            c.execute("UPDATE campaigns SET template='promo_a',track=0 WHERE id=1");c.execute("UPDATE campaigns SET template=?,track=0 WHERE id=2",('promo_a' if same_template else 'promo_b',))
        self.fake=FakeMeta(self.day(),enabled=on);server.graph=self.fake
        if on: server.settings_save({'insights_on':'yes','insights_since':self.day()});self.assertEqual(server.insights_sync(10),2)
    def report(self,flt=None):
        with server.connect() as c: return reports.build(c,self.per(),flt or self.FLT,self.TZ)
    # ---- reading Meta's answer ----
    def test_parse_reads_both_answer_shapes_and_ignores_what_it_does_not_understand(self):
        start=int(datetime(2026,11,10,tzinfo=timezone.utc).timestamp())
        point={'template_id':5,'start':start,'sent':'7','delivered':-3,'read':None,'clicked':[{'type':'URL_BUTTON','button_content':'A'*90,'count':'4'},{'type':'phone_number_button','count':9},{'type':'quick_reply_button','count':'x'}]}
        for answer in ({'data':[{'data_points':[point]}]},{'template_analytics':{'data':[{'data_points':[point]}]}}):
            out=buttonclicks.parse(answer);self.assertEqual(len(out),1);p=out[0]
            self.assertEqual((p['template_id'],p['day'],p['sent'],p['delivered'],p['read']),('5','2026-11-10',7,0,0))
            self.assertEqual(len(p['buttons']),2);self.assertTrue(all(len(k)<=60 for k in p['buttons']));self.assertEqual((p['buttons']['A'*60]['url'],p['buttons']['A'*60]['unique']),(4,4))      # only the total was given: the unique count is filled in
        self.assertEqual(buttonclicks.parse({}),[]);self.assertEqual(buttonclicks.parse(None),[])
        self.assertEqual(buttonclicks.parse({'data':[{'data_points':[{'template_id':5,'start':'nope'},{'start':start}]}]}),[])     # no date or no template: skipped
    def test_saving_never_lowers_a_day_because_meta_forgets_clicks_after_a_week(self):
        names={'5':'promo_a'};day=int(datetime(2026,11,10,tzinfo=timezone.utc).timestamp())
        def pt(url,uniq,delivered): return {'template_id':'5','day':'2026-11-10','sent':9,'delivered':delivered,'read':2,'buttons':{'Visit':{'url':url,'unique':uniq,'taps':0}}}
        with server.connect() as c:
            buttonclicks.save(c,[pt(10,8,9)],names);buttonclicks.save(c,[pt(0,0,0)],names)                                       # a week later Meta reports zeros
            r=c.execute('SELECT * FROM meta_clicks').fetchall();self.assertEqual(len(r),1);self.assertEqual((r[0]['url'],r[0]['unique_url'],r[0]['delivered'],r[0]['name']),(10,8,9,'promo_a'))
            buttonclicks.save(c,[pt(12,8,9)],names);self.assertEqual(c.execute('SELECT url FROM meta_clicks').fetchone()[0],12)     # a higher number is accepted
    # ---- which campaign gets the clicks ----
    def test_a_templates_clicks_go_to_the_campaign_that_sent_it_and_are_not_marked_shared(self):
        self.seed_meta();rep=self.report()
        by={c['name']:c for c in rep['campaigns']}
        self.assertEqual((by['Spring']['clicks'],by['Spring']['clickers']),(10,8));self.assertFalse(by['Spring'].get('clicks_shared'))
        self.assertEqual((by['Autumn']['clicks'],by['Autumn']['clickers']),(3,3))
    def test_when_two_campaigns_used_the_same_template_the_clicks_are_split_by_messages_sent_and_flagged(self):
        self.seed_meta(same_template=True);rep=self.report();by={c['name']:c for c in rep['campaigns']}
        self.assertEqual((by['Spring']['clicks'],by['Autumn']['clicks']),(5,5));self.assertTrue(by['Spring']['clicks_shared'] and by['Autumn']['clicks_shared'])
        self.assertEqual(sum(c['clicks'] for c in rep['campaigns']),10)                                                      # the split adds up to what promo_a got
        self.assertEqual(rep['kpis']['cur']['clicks'],13)                                                                    # the total also has promo_b, which no campaign here used
    def test_clicks_more_than_a_week_after_sending_are_not_given_to_an_old_campaign(self):
        self.seed_meta()
        with server.connect() as c:
            old=(datetime.fromisoformat(self.day())+timedelta(days=9)).date().isoformat()
            c.execute("INSERT INTO meta_clicks(template_id,day,name,url,unique_url,taps,buttons) VALUES('21',?,'promo_a',50,40,0,'{}')",(old,))
            a=buttonclicks.attribute(c,buttonclicks._load(c,'2000-01-01','2100-01-01'))
        self.assertTrue(all(old not in days for days in a.values()))
    # ---- the report ----
    def test_with_nothing_counted_the_report_says_so_instead_of_showing_zero(self):
        self.seed();
        with server.connect() as c: c.execute('DELETE FROM link_clicks');c.execute('DELETE FROM links')
        rep=self.report();self.assertEqual(rep['clicks_source'],'none');self.assertFalse(rep['links']['meta']['on'])
    def test_older_self_counted_links_still_show_when_meta_is_off(self):
        self.seed();rep=self.report();self.assertEqual(rep['clicks_source'],'own');self.assertEqual(rep['kpis']['cur']['clicks'],2)
    def test_meta_numbers_replace_the_clicks_in_every_total_and_the_chart(self):
        self.seed_meta();rep=self.report();k=rep['kpis']['cur']
        self.assertEqual(rep['clicks_source'],'meta');self.assertEqual((k['clicks'],k['clickers']),(13,11))
        self.assertEqual(sum(d['clicks'] for d in rep['daily']),13)
        m=rep['links']['meta'];self.assertTrue(m['on']);self.assertEqual(m['totals']['clicks'],13);self.assertEqual(m['totals']['taps'],2)
        self.assertEqual({t['name'] for t in m['templates']},{'promo_a','promo_b'});self.assertEqual({(b['label'],b['kind']) for b in m['buttons']},{('Visit','link'),('Stop','reply'),('Menu','link')})
        self.assertTrue(all(l['clicks'] is None for l in rep['lists']));self.assertTrue(all(e['clicks'] is None for e in rep['engaged']))   # Meta never says who tapped
    def test_a_campaign_filter_only_counts_that_campaigns_template(self):
        self.seed_meta();rep=self.report({'tests':False,'campaign':2,'list':None})
        self.assertEqual(rep['kpis']['cur']['clicks'],3);self.assertEqual(rep['links']['meta']['scope'],'campaign');self.assertEqual({t['name'] for t in rep['links']['meta']['templates']},{'promo_b'})
        lst=self.report({'tests':False,'campaign':None,'list':1});self.assertEqual(lst['links']['meta']['scope'],'list');self.assertTrue(lst['links']['meta']['note'])
    def test_a_campaign_page_shows_its_own_buttons_and_flags_an_estimate(self):
        self.seed_meta(same_template=True)
        with server.connect() as c: one=reports.campaign_report(c,1,self.TZ)
        self.assertEqual(one['clicks_source'],'meta');self.assertEqual(one['kpis']['clicks'],5);self.assertTrue(one['meta']['shared'])
        self.assertEqual({b['label']:b['clicks'] for b in one['meta']['buttons']}.get('Visit'),5)
    # ---- turning it on and keeping it up to date ----
    def test_endpoints_need_a_signed_in_session(self):
        self.assertEqual(self.request('/api/report/clicks')[0],401);self.assertEqual(self.request('/api/report/clicks/enable',{})[0],401)
    def test_opening_links_asks_meta_whether_counting_is_on_and_does_not_switch_it_on_by_itself(self):
        self.seed();fake=FakeMeta(self.day());server.graph=fake
        st=self.get('/api/report/clicks');self.assertTrue(st['configured']);self.assertFalse(st['on']);self.assertFalse(fake.asked('is_enabled_for_insights=true'))
        self.assertEqual(server.get_settings().get('insights_on','no'),'no')
    def test_counting_that_is_already_on_at_meta_is_picked_up_and_synced(self):
        self.seed();server.graph=FakeMeta(self.day(),enabled=True)
        st=self.get('/api/report/clicks');self.assertTrue(st['on']);self.assertTrue(st['synced']);self.assertEqual(st['error'],'')
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM meta_clicks').fetchone()[0],2)
    def test_turning_it_on_calls_meta_once_stores_todays_date_and_fetches_the_first_numbers(self):
        self.seed();fake=FakeMeta(self.day());server.graph=fake
        code,st=self.post('/api/report/clicks/enable',{});self.assertEqual(code,200);self.assertTrue(st['on']);self.assertEqual(len(fake.asked('is_enabled_for_insights=true')),1)
        self.assertEqual(server.get_settings()['insights_since'],datetime.now(server.TZ).date().isoformat())
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM meta_clicks').fetchone()[0],2)
    def test_only_marketing_and_utility_templates_are_asked_about(self):
        self.seed();fake=FakeMeta(self.day(),enabled=True);server.graph=fake;server.settings_save({'insights_on':'yes'});server.insights_sync(5)
        asked=' '.join(fake.asked('template_analytics'));self.assertIn('21',asked);self.assertIn('22',asked);self.assertNotIn('23',asked.replace('2026','').split('template_ids=')[-1])
    def test_enable_needs_a_connected_whatsapp_account(self):
        server.settings_save({'verified':'no'});server.graph=FakeMeta(self.day())
        code,r=self.post('/api/report/clicks/enable',{});self.assertEqual(code,400);self.assertIn('Connect WhatsApp',r['error']);self.assertEqual(server.get_settings().get('insights_on','no'),'no')
    def test_when_meta_refuses_the_reason_is_kept_and_shown_and_nothing_crashes(self):
        self.seed();server.graph=FakeMeta(self.day(),enabled=True,fail_analytics='(#3) Template analytics is not available for accounts in your region')
        server.settings_save({'insights_on':'yes'});st=self.get('/api/report/clicks');self.assertTrue(st['on']);self.assertIn('not available',st['error'])
        self.assertEqual(self.get('/api/report?days=30')['clicks_source'],'meta')                                          # the report still loads
        server.graph=FakeMeta(self.day(),enabled=True);server.insights_sync(5);self.assertEqual(server.get_settings()['insights_error'],'')   # and the message clears once Meta answers
    def test_syncing_does_nothing_and_asks_nothing_while_counting_is_off(self):
        fake=FakeMeta(self.day());server.graph=fake;self.assertEqual(server.insights_sync(5),0);self.assertEqual(fake.calls,[])
    def test_the_status_is_checked_at_most_every_ten_minutes(self):
        self.seed();fake=FakeMeta(self.day());server.graph=fake
        self.get('/api/report/clicks');n=len(fake.calls);self.get('/api/report/clicks');self.assertEqual(len(fake.calls),n)
    # ---- exports and screens ----
    def test_exports_include_what_meta_counted(self):
        self.seed_meta();from openpyxl import load_workbook
        code,body,_=self.request('/api/report/export?days=30&format=xlsx&kind=visual',cookie=self.cookie);self.assertEqual(code,200)
        wb=load_workbook(io.BytesIO(body));text=' '.join(str(c.value) for row in wb['Links'].iter_rows() for c in row if c.value is not None)
        for w in ('counted by Meta','Visit','Menu','Stop','promo_a','Quick reply'): self.assertIn(w,text,w)
        camps=[c.value for c in wb['Campaigns'][4]];self.assertIn('Link clicks',camps)
        code,body,_=self.request('/api/report/export?days=30&campaign=2&format=xlsx&kind=data',cookie=self.cookie);self.assertEqual(code,200)
        names=load_workbook(io.BytesIO(body)).sheetnames;self.assertIn('Campaign detail',names)
        for kind in ('visual','data'):
            code,body,_=self.request(f'/api/report/export?days=30&format=pdf&kind={kind}',cookie=self.cookie);self.assertEqual(code,200);self.assertTrue(body.startswith(b'%PDF-'))
    def test_exports_say_not_counted_when_nothing_is_counting_and_never_print_a_zero(self):
        self.seed()
        with server.connect() as c: c.execute('DELETE FROM link_clicks');c.execute('DELETE FROM links')
        from openpyxl import load_workbook
        code,body,_=self.request('/api/report/export?days=30&format=xlsx&kind=visual',cookie=self.cookie);wb=load_workbook(io.BytesIO(body))
        self.assertNotIn('Link clicks',[c.value for c in wb['Over time'][4]]);self.assertNotIn('Link clicks',[c.value for c in wb['Campaigns'][4]])
        text=' '.join(str(c.value) for row in wb['Overview'].iter_rows() for c in row if c.value is not None);self.assertIn('Not counted yet',text)
        self.assertEqual(self.request('/api/report/export?days=30&format=pdf&kind=visual',cookie=self.cookie)[0],200)
    def test_the_screens_no_longer_offer_this_computers_own_link_counting(self):
        app=self.request('/app.js')[1].decode()
        for gone in ('trackOption','data-trackurl','public_base','Count link clicks'): self.assertNotIn(gone,app,gone)
        js=self.request('/reports.js')[1].decode()
        # Reports now connects GA4. No control should enable the old irreversible switch.
        for f in ('function rpClicks','function rpGa4Connect','report/ga4/connect','report/ga4/disconnect'):
            self.assertIn(f,js,f)
        self.assertNotIn('report/clicks/enable',js)
    # ---- the analytics switch lives on the WhatsApp Account, not the Messaging Account Verdant has saved ----
    def test_the_switch_goes_to_the_whatsapp_account_that_lists_the_number_and_that_account_is_remembered(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'555':['9001','9002']};fake=FakeMeta(self.day(),refuse={'999'},members={'9001':['555']});server.graph=fake
        code,st=self.post('/api/report/clicks/enable',{});self.assertEqual(code,200);self.assertTrue(st['on'])
        self.assertEqual(fake.asked('is_enabled_for_insights=true'),['9001?is_enabled_for_insights=true']);self.assertEqual(server.get_settings()['insights_waba'],'9001')
        asked=fake.asked('template_analytics');self.assertTrue(asked and all(a.startswith('9001/') for a in asked))
        before=len(fake.asked('/phone_numbers'));server.insights_sync(3);self.assertEqual(len(fake.asked('/phone_numbers')),before)         # found once, not looked up again
    def test_a_candidate_account_that_does_not_list_the_number_is_skipped(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'555':['9001','9002']};fake=FakeMeta(self.day(),members={'9001':['777'],'9002':['555']});server.graph=fake
        self.assertEqual(server.insights_node(),'9002')
    def test_without_a_matching_account_the_saved_id_is_used_as_before(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'888':['9001']};fake=FakeMeta(self.day());server.graph=fake
        code,st=self.post('/api/report/clicks/enable',{});self.assertEqual(code,200);self.assertEqual(fake.asked('is_enabled_for_insights=true'),['999?is_enabled_for_insights=true'])
    def test_a_refusal_says_which_account_it_was_sent_to_and_changes_nothing(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'555':['9001']};server.graph=FakeMeta(self.day(),refuse={'9001'},members={'9001':['555']})
        code,r=self.post('/api/report/clicks/enable',{});self.assertEqual(code,400);self.assertIn('SMB business type',r['error']);self.assertIn('account ending 9001',r['error'])
        self.assertEqual(server.get_settings().get('insights_on','no'),'no')
    def test_numbers_are_still_fetched_from_the_saved_account_if_the_whatsapp_account_refuses_them(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'555':['9001']};fake=FakeMeta(self.day(),enabled=True,refuse={'9001'},members={'9001':['555']});server.graph=fake
        server.settings_save({'insights_on':'yes'});self.assertEqual(server.insights_sync(5),2)
        asked=fake.asked('template_analytics');self.assertTrue(asked[0].startswith('9001/') and any(a.startswith('999/') for a in asked))
    def test_counting_that_is_already_on_is_found_on_either_account(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'555':['9001']};server.graph=FakeMeta(self.day(),enabled=True,refuse={'9001'},members={'9001':['555']})
        self.assertTrue(self.get('/api/report/clicks')['on'])
    def test_a_refusal_also_says_why_the_other_accounts_could_not_be_used(self):
        self.seed();server.INSIGHTS_NODE_HINTS={'555':['9001','9002']};fake=FakeMeta(self.day(),refuse={'999'},members={'9002':['777','778']});server.graph=fake
        code,r=self.post('/api/report/clicks/enable',{});self.assertEqual(code,400)
        self.assertIn('account ending 999',r['error']);self.assertIn('account …9001 could not be read: (#100) Unsupported get request',r['error']);self.assertIn('account …9002 does not list this number (2 numbers)',r['error'])
        self.assertEqual(fake.asked('is_enabled_for_insights=true'),['999?is_enabled_for_insights=true'])            # never switched on for an account that was not confirmed to hold this number


class RepliesTests(ReportsSeed,ApiCase):
    """Replies: the Reports list of everyone who wrote back, and the "Replies" tab in Conversations."""
    def second_reply(self):
        """Person 5 (campaign Autumn, delivered) also writes back, 20 minutes after it arrived."""
        with server.connect() as c:
            d=c.execute("SELECT delivered_at FROM deliveries WHERE contact=5").fetchone()[0]
            at=(datetime.fromisoformat(d)+timedelta(minutes=20)).isoformat()
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES('r2','+355691110004','Person 5','in','text','Sa kushton?','received',?,0)",(at,))
        return at
    def test_the_list_needs_a_signed_in_session(self):
        self.assertEqual(self.request('/api/report/replies')[0],401)
    def test_it_names_who_replied_which_campaign_and_what_they_wrote(self):
        self.seed();r=self.get('/api/report/replies?days=30')
        self.assertEqual((r['total'],r['people']),(1,1));x=r['rows'][0]
        self.assertEqual((x['name'],x['phone'],x['campaign_name'],x['text'],x['contact_status']),('Person 1','+355691110000','Spring','Yes please','opted_in'))
        self.assertEqual((x['campaign'],x['status']),(1,'read'));self.assertIsInstance(x['after_minutes'],int);self.assertTrue(x['replied_at'] and x['sent_at'])
    def test_the_list_always_agrees_with_the_replied_number_on_the_overview(self):
        self.seed();self.second_reply()
        r=self.get('/api/report/replies?days=30');k=self.get('/api/report?days=30')['kpis']['cur']['replied']
        self.assertEqual((r['total'],k),(2,2));self.assertEqual([x['name'] for x in r['rows']],['Person 1','Person 5'])      # newest reply first (Person 1 wrote an hour in, Person 5 twenty minutes after delivery)
    def test_a_message_written_before_ours_arrived_is_not_a_reply(self):
        self.seed()
        with server.connect() as c:
            d=c.execute("SELECT delivered_at FROM deliveries WHERE contact=5").fetchone()[0]
            c.execute("INSERT INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES('r3','+355691110004','Person 5','in','text','Earlier',  'received',?,0)",((datetime.fromisoformat(d)-timedelta(hours=2)).isoformat(),))
        self.assertEqual(self.get('/api/report/replies?days=30')['total'],1)
    def test_the_campaign_filter_the_search_and_paging(self):
        self.seed();self.second_reply()
        self.assertEqual([x['name'] for x in self.get('/api/report/replies?days=30&campaign=2')['rows']],['Person 5'])
        self.assertEqual(self.get('/api/report/replies?days=30&campaign=1')['total'],1)
        for q,n in (('yes',1),('KUSHTON',1),('person',2),('nobody',0),('0004',1)): self.assertEqual(self.get('/api/report/replies?days=30&q='+q)['total'],n,q)
        p=self.get('/api/report/replies?days=30&size=5&page=99');self.assertEqual((p['page'],p['pages']),(1,1))
    def test_the_excel_export_has_a_replies_sheet(self):
        self.seed();self.second_reply()
        from openpyxl import load_workbook
        code,body,_=self.request('/api/report/export?days=30&format=xlsx&kind=data',cookie=self.cookie);self.assertEqual(code,200)
        ws=load_workbook(io.BytesIO(body))['Replies'];rows=[[c.value for c in r] for r in ws.iter_rows(min_row=4)]
        self.assertEqual(rows[0][:3],['Name','Phone number','Campaign']);self.assertEqual({r[0] for r in rows[1:]},{'Person 1','Person 5'})
        self.assertIn('Yes please',[r[6] for r in rows[1:]])
    def test_conversations_say_who_replied_to_which_campaign(self):
        self.seed();self.second_reply()
        rows={r['phone']:r for r in self.get('/api/conversations')['conversations']}
        a=rows['+355691110000']['replies'];self.assertEqual([(x['campaign'],x['text']) for x in a],[(1,'Yes please')])
        self.assertEqual([(x['campaign'],x['text']) for x in rows['+355691110004']['replies']],[(2,'Sa kushton?')])
        self.assertEqual(rows['+355691110001']['replies'] if '+355691110001' in rows else [],[])                                    # someone who never wrote back
    def test_the_screens_offer_the_tab_the_campaign_filter_and_the_clickable_card(self):
        app=self.request('/app.js')[1].decode();js=self.request('/reports.js')[1].decode()
        self.assertIn("['replies','Replies',n.replies]",app);self.assertIn('All replies (',app);self.assertIn("convTab==='replies'",app)
        self.assertIn("['replies','Replies']",js);self.assertIn('data-rp-open="replies"',js);self.assertIn('function rpReplies(',js);self.assertIn('data-rp-chat',js)


class DuplicateImportTests(ApiCase):
    """Importing contacts: duplicates are listed (not silently dropped) and can be updated instead of skipped."""
    CSV='name,phone,consent,group\nArta,0691234567,yes,VIP\nArta B,+355691234567,yes,Hotels\nBesa,0692222222,yes,\nCleo,0693333333,yes,\n'
    def setUp(self):
        super().setUp()
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Besa Old','+355692222222','Clients',1)")
            c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed) VALUES('Cleo Gone','+355693333333','Clients',1,1)")
    def contact(self,phone):
        with server.connect() as c:
            r=c.execute('SELECT id,name,consent,unsubscribed FROM contacts WHERE phone=?',(phone,)).fetchone()
            lists=[x[0] for x in c.execute('SELECT l.name FROM list_members m JOIN lists l ON l.id=m.list_id WHERE m.contact_id=? ORDER BY l.name',(r['id'],))] if r else []
        return r,lists
    def preview(self,text=None):
        p=self.payload(text or self.CSV);p['consent']=True;return p
    def test_the_preview_lists_every_duplicate_with_the_reason_and_who_it_matches(self):
        code,r=self.post('/api/import/preview',self.preview());self.assertEqual(code,200)
        self.assertEqual((r['duplicates'],len(r['duplicate_rows'])),(3,3));d={x['row']:x for x in r['duplicate_rows']}
        self.assertEqual((d[3]['reason'],d[3]['first_row'],d[3]['name'],d[3]['lists'],d[3]['can_update']),('file',2,'Arta B',['Hotels'],True))
        self.assertEqual((d[4]['reason'],d[4]['saved_name'],d[4]['status'],d[4]['can_update']),('contact','Besa Old','opted_in',True))
        self.assertEqual((d[5]['status'],d[5]['can_update']),('opted_out',False))                                   # an opted-out person can be seen but never changed
        self.assertEqual([c['name'] for c in r['contacts']],['Arta'])
    def test_nothing_changes_unless_a_duplicate_is_ticked(self):
        code,r=self.post('/api/import',self.preview());self.assertEqual((code,r['imported'],r['updated'],r['skipped']),(200,1,0,3))
        self.assertEqual(self.contact('+355691234567')[0]['name'],'Arta');self.assertEqual(self.contact('+355692222222')[0]['name'],'Besa Old')
        self.assertNotIn('duplicate_rows',r)
    def test_a_ticked_duplicate_updates_the_name_and_adds_the_lists(self):
        p=self.preview();p['update']=[3,4];p['list']='May import'
        code,r=self.post('/api/import',p);self.assertEqual((code,r['imported'],r['updated'],r['skipped']),(200,1,2,1))
        a,al=self.contact('+355691234567');self.assertEqual(a['name'],'Arta B');self.assertEqual(al,['Hotels','May import','VIP'])      # the in-file repeat: its name and list join the new contact
        b,bl=self.contact('+355692222222');self.assertEqual(b['name'],'Besa');self.assertEqual(bl,['May import'])                   # an existing contact takes the name in the ticked row and the chosen list
    def test_a_ticked_row_without_a_name_keeps_the_saved_name(self):
        p=self.preview('name,phone,consent\n,0692222222,yes\n');p['update']=[2];code,r=self.post('/api/import',p)
        self.assertEqual((code,r['imported'],r['updated'],r['skipped']),(200,0,0,1));self.assertEqual(self.contact('+355692222222')[0]['name'],'Besa Old')
    def test_an_opted_out_person_is_never_changed_even_if_ticked(self):
        p=self.preview();p['update']=[5];p['list']='May import'
        code,r=self.post('/api/import',p);self.assertEqual((code,r['updated']),(200,0))
        c,cl=self.contact('+355693333333');self.assertEqual((c['name'],c['unsubscribed'],cl),('Cleo Gone',1,[]))
    def test_junk_in_the_update_list_is_ignored(self):
        p=self.preview();p['update']=['x',None,-1,999,'3'];code,r=self.post('/api/import',p);self.assertEqual(code,200);self.assertEqual(r['updated'],1)
    def test_the_import_page_shows_the_duplicates_with_tick_boxes(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('function importDupes()','data-dup-row','Duplicates found','importUpdate','update:[...importUpdate]',"data-action=\"dupes\""): self.assertIn(needle,js,needle)

class ImportHistoryTests(ApiCase):
    """Every import is saved as a snapshot you can reopen: what was added, which numbers were duplicates, what happened to them."""
    CSV='name,phone,consent,group\nArta,0691234567,yes,VIP\nArta B,+355691234567,yes,Hotels\nBesa,0692222222,yes,\nCleo,0693333333,yes,\nBad,12,yes,\n'
    def setUp(self):
        super().setUp()
        with server.connect() as c:
            c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Besa Old','+355692222222','Clients',1)")
            c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed) VALUES('Cleo Gone','+355693333333','Clients',1,1)")
    def run_import(self,text=None,**extra):
        p=self.payload(text or self.CSV);p['consent']=True;p.update(extra);return self.post('/api/import',p)
    def test_a_preview_saves_nothing_and_an_import_saves_one_snapshot(self):
        p=self.payload(self.CSV);p['consent']=True;self.assertEqual(self.post('/api/import/preview',p)[0],200)
        self.assertEqual(self.get('/api/imports')['runs'],[])
        code,r=self.run_import(update=[3],list='May');self.assertEqual(code,200);self.assertIn('run',r)
        runs=self.get('/api/imports')['runs'];self.assertEqual(len(runs),1);h=runs[0]
        self.assertEqual((h['id'],h['total'],h['imported'],h['updated'],h['skipped'],h['duplicates'],h['issues'],h['list_name']),(r['run'],5,1,1,2,3,1,'May'))
        self.assertTrue(h['filename']);self.assertTrue(h['at']);self.assertIn('May',h['lists'])
    def test_reopening_an_import_shows_the_duplicates_with_what_happened_to_each(self):
        r=self.run_import(update=[3,4,5])[1];d=self.get('/api/import-run?id=%d'%r['run'])
        self.assertEqual((d['filename'],d['total'],d['duplicates']),(self.payload(self.CSV)['filename'],5,3))
        rows={(x['kind'],x['row']):x for x in d['rows']}
        self.assertEqual(sorted(k for k in rows),[('duplicate',3),('duplicate',4),('duplicate',5),('imported',2),('issue',6)])
        self.assertEqual((rows[('imported',2)]['phone'],rows[('imported',2)]['reason'],rows[('imported',2)]['lists']),('+355691234567','new',['VIP']))
        a=rows[('duplicate',3)];self.assertEqual((a['reason'],a['detail']['first_row'],a['detail']['outcome'],a['name']),('file',2,'updated','Arta B'))
        b=rows[('duplicate',4)];self.assertEqual((b['reason'],b['detail']['saved_name'],b['detail']['status'],b['detail']['outcome']),('contact','Besa Old','opted_in','updated'))
        self.assertEqual(rows[('duplicate',5)]['detail']['outcome'],'skipped')                                      # opted out: ticked but never changed
        self.assertEqual(rows[('issue',6)]['reason'],'Invalid Albanian phone number')
    def test_unticked_duplicates_are_recorded_as_skipped_and_a_ticked_one_with_nothing_new_as_unchanged(self):
        r=self.run_import('name,phone,consent\n,0692222222,yes\n,0692222222,yes\n',update=[2])[1];rows={x['row']:x for x in self.get('/api/import-run?id=%d'%r['run'])['rows']}
        self.assertEqual((rows[2]['detail']['outcome'],rows[3]['detail']['outcome']),('unchanged','skipped'))
    def test_a_person_who_was_already_waiting_is_marked_so(self):
        with server.connect() as c: c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES('Waiting','+355694444444','Inbound',0)")
        r=self.run_import('name,phone,consent\nWaiting,0694444444,yes\nNew,0695555555,yes\n')[1];rows={x['phone']:x for x in self.get('/api/import-run?id=%d'%r['run'])['rows']}
        self.assertEqual((rows['+355694444444']['reason'],rows['+355695555555']['reason']),('was_waiting','new'))
    def test_newest_first_only_the_latest_are_kept_and_the_snapshot_survives_deleting_people(self):
        old=server.IMPORT_KEEP;server.IMPORT_KEEP=2
        try:
            ids=[self.run_import('name,phone,consent\nP%d,06960000%02d,yes\n'%(i,i))[1]['run'] for i in range(3)]
        finally: server.IMPORT_KEEP=old
        self.assertEqual([x['id'] for x in self.get('/api/imports')['runs']],[ids[2],ids[1]]);self.assertEqual(self.request('/api/import-run?id=%d'%ids[0],cookie=self.cookie)[0],400)
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(DISTINCT run) FROM import_rows').fetchone()[0],2)
        lid=self.post('/api/list/create',{'name':'Gone'})[1]['id']
        with server.connect() as c: cid=c.execute("SELECT id FROM contacts WHERE phone='+355696000002'").fetchone()['id']
        self.post('/api/list/add',{'id':lid,'contact_ids':[cid]});self.assertEqual(self.post('/api/list/delete',{'id':lid,'people':'delete'})[0],200)
        self.assertEqual(self.get('/api/import-run?id=%d'%ids[2])['rows'][0]['phone'],'+355696000002')               # still there after the person is gone
    def test_the_history_needs_a_real_run_and_a_signed_in_user(self):
        self.assertEqual(self.request('/api/import-run?id=999',cookie=self.cookie)[0],400);self.assertEqual(self.request('/api/import-run?id=abc',cookie=self.cookie)[0],400)
        self.assertEqual(self.request('/api/import-run?id=1')[0],401);self.assertEqual(self.request('/api/imports')[0],401)
    def test_the_history_screens_are_wired_up(self):
        js=self.request('/app.js')[1].decode()
        for needle in ('importHistory','import-run?id','data-open-run','data-run-tab','run-csv','Import history','Needed attention'): self.assertIn(needle,js,needle)


class SendingLimitTests(ApiCase):
    """Meta's cap on new conversations per 24 hours: slots left, who holds them, who got blocked, and how well each campaign got through."""
    PHONES=['+3556910000%02d'%i for i in range(8)]
    def setUp(self):
        super().setUp();self._graph=server.graph;self.calls=[]
        def fake(path,payload=None):self.calls.append(path);return {'messaging_limit_tier':'TIER_250','quality_rating':'GREEN'}
        server.graph=fake
        t=lambda m:(datetime.now(timezone.utc)-timedelta(minutes=m)).isoformat()
        with server.connect() as c:
            for i,p in enumerate(self.PHONES):c.execute("INSERT INTO contacts(name,phone,tag,consent) VALUES(?,?,?,1)",('Person %d'%i,p,'Clients'))
            c.execute("INSERT INTO campaigns(id,name,body,template,language,tag,repeat,status,created) VALUES(1,'Plates','Hi','plates','sq','Clients','once','completed',?)",(t(60),))
            for i,p in enumerate(self.PHONES):
                ok=i<5;c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,error,created) VALUES(1,'r',?,?,?,?,?)",(i+1,p,'delivered' if ok else 'failed','' if ok else '(#131048) Spam rate limit hit',t(60-i)))
    def tearDown(self):server.graph=self._graph;super().tearDown()
    def set_cap(self,n):server.settings_save({'limit_cap':str(n)})
    def test_the_chip_counts_unique_people_and_turns_red_at_the_cap(self):
        self.set_cap(5);r=self.get('/api/limit');self.assertEqual((r['cap'],r['used'],r['left'],r['level'],r['source']),(5,5,0,'red','manual'))
        self.set_cap(6);r=self.get('/api/limit');self.assertEqual((r['left'],r['level']),(1,'amber'))
        self.set_cap(50);r=self.get('/api/limit');self.assertEqual((r['left'],r['level']),(45,'green'))
    def test_without_a_manual_number_the_cap_comes_from_meta(self):
        r=self.get('/api/limit');self.assertEqual((r['cap'],r['source'],r['tier'],r['quality']),(250,'meta','TIER_250','GREEN'));self.assertIn('123?fields=messaging_limit_tier,quality_rating',self.calls[0])
        self.get('/api/limit');self.assertEqual(len(self.calls),1)                  # cached for half an hour
    def test_a_meta_failure_is_shown_but_does_not_break_the_chip(self):
        def boom(*a,**k):raise ValueError('token expired')
        server.graph=boom;r=self.get('/api/limit');self.assertEqual((r['cap'],r['source']),(250,'default'));self.assertIn('token expired',r['error'])
    def test_the_detail_names_who_holds_each_slot_and_when_it_frees_up(self):
        self.set_cap(5);d=self.get('/api/limit/detail');self.assertEqual(len(d['slots']),5)
        s=d['slots'][0];self.assertEqual((s['name'],s['campaign_name']),('Person 0','Plates'));self.assertGreater(s['frees_at'],s['at']);self.assertTrue(d['next_free'])
        self.assertEqual(d['blocked'],3)
    def test_blocked_people_are_collected_with_their_campaign(self):
        b=self.get('/api/blocked');self.assertEqual(b['total'],3);p=b['people'][0]
        self.assertEqual(sorted(x['phone'] for x in b['people']),self.PHONES[5:]);self.assertEqual(p['campaigns'][0]['name'],'Plates');self.assertTrue(p['name'].startswith('Person'))
    def test_someone_reached_by_a_later_campaign_is_no_longer_blocked(self):
        with server.connect() as c:
            c.execute("INSERT INTO campaigns(id,name,body,template,language,tag,repeat,status,created) VALUES(2,'Again','Hi','plates','sq','Clients','once','completed',?)",(datetime.now(timezone.utc).isoformat(),))
            c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,error,created) VALUES(2,'r',6,?, 'delivered','',?)",(self.PHONES[5],datetime.now(timezone.utc).isoformat()))
        b=self.get('/api/blocked');self.assertEqual((b['total'],b['reached_later']),(2,1))
    def test_opted_out_people_never_show_up_in_the_blocked_list(self):
        with server.connect() as c:c.execute("UPDATE contacts SET unsubscribed=1 WHERE phone=?",(self.PHONES[7],))
        b=self.get('/api/blocked');self.assertEqual(b['total'],2);self.assertEqual(b['opted_out'],1)
    def test_the_blocked_people_can_become_a_list(self):
        ids=[p['contact_id'] for p in self.get('/api/blocked')['people']];code,r=self.post('/api/list/create',{'name':'Blocked 26 Nov','contact_ids':ids})
        self.assertEqual((code,r['added']),(200,3))
    def test_excel_export_has_the_people_and_can_be_limited_to_a_choice(self):
        import openpyxl
        ids=[p['contact_id'] for p in self.get('/api/blocked')['people']]
        code,r=self.post('/api/blocked/xlsx',{'ids':ids[:2]});self.assertEqual(code,200);self.assertTrue(r['filename'].endswith('.xlsx'))
        wb=openpyxl.load_workbook(io.BytesIO(base64.b64decode(r['data'])));rows=list(wb.active.iter_rows(values_only=True));self.assertEqual(len(rows),3);self.assertIn('Plates',' '.join(str(x) for x in rows[1]))
        self.assertEqual(self.post('/api/blocked/xlsx',{'ids':[99999]})[0],400)
    def test_the_limit_can_be_set_by_hand_and_cleared(self):
        self.assertEqual(self.post('/api/limit/set',{'cap':'abc'})[0],400);self.assertEqual(self.post('/api/limit/set',{'cap':'0'})[0],400)
        code,r=self.post('/api/limit/set',{'cap':'1000'});self.assertEqual((code,r['cap'],r['source']),(200,1000,'manual'))
        code,r=self.post('/api/limit/set',{'cap':''});self.assertEqual((r['cap'],r['source']),(250,'meta'))
    def test_state_carries_the_limit_and_a_score_per_campaign(self):
        self.set_cap(5);st=self.get('/api/state');self.assertEqual(st['limit']['level'],'red');sc=st['scores']['1']
        self.assertEqual((sc['mode'],sc['score'],sc['level'],sc['ok'],sc['attempted'],sc['failed']),('actual',62,'amber',5,8,{'limit':3}))
        self.assertEqual(sc['blocked'],3)
    def test_a_campaign_that_got_through_scores_green(self):
        with server.connect() as c:c.execute("UPDATE deliveries SET status='delivered',error='' WHERE campaign=1")
        sc=self.get('/api/state')['scores']['1'];self.assertEqual((sc['score'],sc['level']),(100,'green'));self.assertNotIn('blocked',sc)
    def test_the_assets_are_wired_up(self):
        code,html,_=self.request('/');self.assertLess(html.index(b'/app.js'),html.index(b'/limit.js'))
        code,js,h=self.request('/limit.js');self.assertEqual(code,200);self.assertIn('javascript',h['Content-Type']);js=js.decode()
        for name in ('function limitChip','function limitOpen','function blockedPage','function scoreCell','blocked/xlsx','list/create'):self.assertIn(name,js,name)
        app=self.request('/app.js')[1].decode()
        for hook in ('limitChip()','scoreCell(c.id)','<th class="col-score">Deliverability</th>','blocked:()=>','limitAction(a,ev)','data-nav="blocked"'):self.assertIn(hook,app,hook)
        css=self.request('/style.css')[1].decode()
        for sel in ('.lim-chip','.lim-face','.sc-tip','.lim-modal','.lim-track','.lim-x'):self.assertIn(sel,css,sel)
        for f in ('function limOutside','lim-x','Next slot in'):self.assertIn(f,js,f)
        self.assertLess(app.index("limitChip()"),app.index('<div class="top-right">'))   # the meter sits beside the breadcrumb, not in the right-hand group


class LinkVisitScopeTests(ApiCase):
    def test_the_total_only_counts_pages_a_campaign_links_to(self):
        """The website also gets visits to other catalogues and its home page; those are not link visits of these messages."""
        import ga4
        with server.connect() as c:
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('ga4_on','yes'),('ga4_property','1')")
            c.execute("INSERT INTO campaigns(id,name,kind,body,template,language,tag,repeat,next_run,status,created) VALUES(1,'A','Promotion','See https://x.example/festat?t=a','','sq','All contacts','once','','completed','2026-12-01T10:00:00+00:00')")
            for page,s,u in (('/festat?t=a',10,8),('/promo',50,40),('/',7,7)):
                c.execute("INSERT INTO ga4_visits(day,page,source,medium,campaign,sessions,users) VALUES('2026-12-02',?,'(direct)','(none)','(direct)',?,?)",(page,s,u))
            rep={'kpis':{'cur':{'delivered':100},'prev':None},'daily':[],'prev_daily':[],'campaigns':[],'lists':[],'engaged':[],'links':{}}
            ga4.overlay(rep,c,{'from':'2026-12-01','to':'2026-12-31'},{},lambda d,g:d,'day',None)
        g=rep['links']['ga4']
        self.assertEqual((g['totals']['visits'],g['totals']['people']),(10,8))
        self.assertEqual([p['page'] for p in g['pages']],['/festat?t=a'])


class ClickableCardsAndCampaignPageTests(HttpTests):
    def test_every_overview_card_opens_its_detail_view(self):
        js=self.request('/reports.js')[1].decode()
        for k in ('attempted','delivered','read','replied','clicks','failed'):self.assertIn(k+":['",js[js.index('const RP_GO='):js.index('function rpKpis')],k)
        self.assertIn('data-rp-go=',js);self.assertIn("'arrived'",js)
        import reports
        self.assertEqual(reports.STATUS_GROUPS['arrived'],('delivered','read'))
    def test_campaigns_open_in_the_app_with_a_button_to_the_full_report(self):
        js=self.request('/app.js')[1].decode()
        for f in ('function openCampaign(','function campaignDetail(','function openCampaignReport(','data-open-camp','View full report','Who it went to','What was sent'):self.assertIn(f,js,f)
        self.assertNotIn('data-detail',js)
    def test_contact_lists_are_capped_with_show_more(self):
        js=self.request('/app.js')[1].decode()
        self.assertIn('const CONTACT_STEP=100',js);self.assertIn('data-contact-more',js);self.assertIn('vis.map(c=>',js)
    def test_dropdowns_are_custom_everywhere(self):
        code,html,_=self.request('/');self.assertIn(b'/dropdown.js',html)
        code,js,h=self.request('/dropdown.js');self.assertEqual(code,200);self.assertIn('javascript',h['Content-Type'])
        css=self.request('/style.css')[1].decode()
        for sel in ('select.dd-native','.dd-btn','.dd-menu','.modal-tpl'):self.assertIn(sel,css,sel)
        self.assertIn('cls:\'modal-tpl\'',self.request('/app.js')[1].decode())

class MissedScheduleTests(CampaignEditTests):
    """A scheduled campaign is only sent within a short window of its time. If the computer was off, it is marked missed and nothing is sent late."""
    def sent(self):
        calls=[];orig=server.graph
        server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.x'}]})
        try:
            for _ in range(8): server.tick()
        finally: server.graph=orig
        return calls
    def ago(self,**kw): return (datetime.now(timezone.utc)-timedelta(**kw)).isoformat()
    def row(self,cid):
        with server.connect() as c: return dict(c.execute('SELECT * FROM campaigns WHERE id=?',(cid,)).fetchone())
    def test_yesterdays_campaign_is_not_sent_when_the_app_starts_today(self):
        c=self.make();self.set(c['id'],next_run=self.ago(hours=20))
        self.assertEqual(self.sent(),[])
        self.assertEqual(self.row(c['id'])['status'],'missed')
        with server.connect() as k: self.assertEqual(k.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],0)
    def test_a_campaign_a_few_minutes_late_still_goes_out(self):
        c=self.make();self.set(c['id'],next_run=self.ago(minutes=5))
        self.assertEqual(len(self.sent()),3);self.assertEqual(self.row(c['id'])['status'],'completed')
    def test_the_window_edges(self):
        self.assertFalse(server.is_missed(self.ago(minutes=14)));self.assertTrue(server.is_missed(self.ago(minutes=16)))
    def test_a_missed_repeating_campaign_skips_to_its_next_time(self):
        c=self.make(repeat='daily');self.set(c['id'],next_run=self.ago(hours=30))
        self.assertEqual(self.sent(),[]);r=self.row(c['id'])
        self.assertEqual(r['status'],'scheduled');self.assertGreater(r['next_run'],server.now())
    def test_a_missed_campaign_can_be_rescheduled_copied_or_dismissed(self):
        c=self.make();self.set(c['id'],next_run=self.ago(hours=20));self.sent()
        self.assertEqual(self.campaigns()['Offer']['status'],'missed')
        code,_=self.post('/api/campaign/update',self.form(id=c['id'],name='Offer'));self.assertEqual(code,200)
        self.assertEqual(self.campaigns()['Offer']['status'],'scheduled')
        self.set(c['id'],status='missed');code,_=self.post('/api/campaign/cancel',{'id':c['id']});self.assertEqual(code,200)
        self.assertEqual(self.campaigns()['Offer']['status'],'cancelled')

class CampaignScreenTests(HttpTests):
    """The campaign page shows the whole message; the template preview is balanced and closes on an outside click."""
    def test_what_was_sent_shows_header_footer_and_buttons_with_links(self):
        js=self.request('/app.js')[1].decode()
        self.assertIn('function sentMessage(c)',js);self.assertIn('${sentMessage(c)}',js)
        for part in ("get('HEADER')","get('FOOTER')","get('BUTTONS')",'b.url','b.phone_number','cd-btns'): self.assertIn(part,js,part)
        self.assertIn('Reschedule',js);self.assertIn("'missed'",js)
    def test_template_preview_closes_on_outside_click_and_has_no_empty_strip(self):
        js=self.request('/app.js')[1].decode();css=self.request('/style.css')[1].decode()
        self.assertIn("if(opts.dismiss)el.addEventListener('mousedown',e=>{if(e.target===el)close()})",js)
        self.assertIn("cls:'modal-tpl',dismiss:true",js);self.assertIn("if(e.key==='Escape')close()",js)
        self.assertIn('.modal.modal-tpl{max-width:460px',css);self.assertIn('.modal-tpl .tpl-preview{display:flex;justify-content:center}',css)
    def test_the_message_renderer_fills_a_saved_template(self):
        node=shutil.which('node')
        if not node: self.skipTest('node is not installed')
        import subprocess
        js=(Path(server.__file__).parent/'public'/'app.js').read_text(encoding='utf-8')
        a=js.index('function sentMessage(c)');b=js.index('function campaignDetail()')
        comps=[{'type':'HEADER','format':'TEXT','text':'Hello {{1}}'},{'type':'BODY','text':'Hi {{1}}, sale!'},{'type':'FOOTER','text':'Reply STOP'},{'type':'BUTTONS','buttons':[{'type':'URL','text':'Shop','url':'https://shop.example/x'},{'type':'PHONE_NUMBER','text':'Call','phone_number':'+355691234567'}]}]
        c={'template':'t','language':'sq','body':'Hi {{1}}, sale!','params':json.dumps({'values':{'body':['Arta'],'header':{'text':'Arta'}},'components':comps})}
        prog='const esc=s=>String(s??"");let remoteTemplates=[];'+js[a:b]+';console.log(sentMessage('+json.dumps(c)+'))'
        out=subprocess.run([node,'-e',prog],capture_output=True,text=True,timeout=30).stdout
        for want in ('Hello Arta','Hi Arta, sale!','Reply STOP','Shop','https://shop.example/x','Call','+355691234567'): self.assertIn(want,out,want)

class InterruptedSendTests(MissedScheduleTests):
    """A send that was cut off because the computer was off is stopped, never continued by itself, and a retry only reaches people not yet sent."""
    def start(self,n=3):
        """A campaign that has queued everyone; returns its id after one person was sent."""
        c=self.make();self.set(c['id'],next_run=self.ago(minutes=1))
        calls=[];orig=server.graph
        server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.%d'%len(calls)}]})
        try:
            server.tick()                                     # queues everyone, sends one
        finally: server.graph=orig
        self.assertEqual(len(calls),1);return c['id']
    def off(self,minutes=600):
        with server.connect() as c: c.execute('UPDATE alive SET at=?',((datetime.now(timezone.utc)-timedelta(minutes=minutes)).isoformat(),))
    def counts(self,cid):
        with server.connect() as c: return {r[0]:r[1] for r in c.execute('SELECT status,COUNT(*) FROM deliveries WHERE campaign=? GROUP BY status',(cid,))}
    def run_ticks(self):
        calls=[];orig=server.graph
        server.graph=lambda path,payload:(calls.append(payload) or {'messages':[{'id':'wamid.r%d'%len(calls)}]})
        try:
            for _ in range(8): server.tick()
        finally: server.graph=orig
        return calls
    def test_a_send_cut_off_by_the_pc_being_off_is_stopped_not_continued(self):
        cid=self.start();self.off()
        self.assertEqual(self.run_ticks(),[])                                   # nothing goes out when the PC comes back
        self.assertEqual(self.row(cid)['status'],'interrupted')
        k=self.counts(cid);self.assertEqual((k.get('accepted'),k.get('cancelled'),k.get('queued')),(1,2,None))
        self.assertEqual(self.run_ticks(),[])                                   # and it stays stopped
    def test_a_short_pause_does_not_interrupt(self):
        cid=self.start();self.off(1)
        self.assertEqual(len(self.run_ticks()),2);self.assertEqual(self.row(cid)['status'],'completed')
    def test_retry_sends_only_to_people_not_yet_sent(self):
        cid=self.start();self.off();self.run_ticks()
        with server.connect() as c:
            sent=[r[0] for r in c.execute("SELECT phone FROM deliveries WHERE campaign=? AND status='accepted'",(cid,))]
            c.execute("UPDATE deliveries SET status='failed',error='boom' WHERE campaign=? AND status='cancelled' AND id=(SELECT MIN(id) FROM deliveries WHERE campaign=? AND status='cancelled')",(cid,cid))
        code,r=self.post('/api/campaign/retry',{'id':cid});self.assertEqual((code,r['retrying']),(200,2))
        calls=self.run_ticks();targets={'+'+p['to'] for p in calls}
        self.assertEqual(len(calls),2);self.assertFalse(targets&set(sent))      # nobody who already got it is messaged again
        self.assertEqual(self.row(cid)['status'],'completed')
        with server.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM deliveries WHERE campaign=?',(cid,)).fetchone()[0],3)
    def test_retry_refuses_other_campaigns_and_empty_retries(self):
        c=self.make();self.assertEqual(self.post('/api/campaign/retry',{'id':c['id']})[0],400)
        cid=self.start();self.off();self.run_ticks()
        with server.connect() as k: k.execute("UPDATE deliveries SET status='delivered' WHERE campaign=?",(cid,))
        code,r=self.post('/api/campaign/retry',{'id':cid});self.assertEqual(code,400);self.assertIn('nothing to retry',r['error'])
    def test_an_interrupted_campaign_can_be_dismissed(self):
        cid=self.start();self.off();self.run_ticks()
        self.assertEqual(self.post('/api/campaign/cancel',{'id':cid})[0],200);self.assertEqual(self.row(cid)['status'],'cancelled')
    def test_screens_offer_retry_and_balanced_cards(self):
        js=self.request('/app.js')[1].decode() if hasattr(self,'base') else ''
        for part in ('function retryCampaign','data-retry-campaign','interruptedNotice','campaign/retry'): self.assertIn(part,js,part)
        self.assertIn('align-items:start',self.request('/style.css')[1].decode().split('.cd-grid{')[1].split('}')[0])



class IntlPhoneTests(ApiCase):
    """Settings → Phone numbers: other countries are an opt-in. Off (the default) nothing changes."""
    def on(self,country='AL'): return self.post('/api/settings',{'intl_numbers':'yes','default_country':country})
    def test_off_by_default_only_albanian_numbers_work_exactly_as_before(self):
        for raw,want in (('069 123 4567','+355691234567'),('69 123 4567','+355691234567'),('00355691234567','+355691234567'),('355691234567','+355691234567')):
            self.assertEqual(server.normalize_phone(raw),want)
        for bad in ('+39 312 345 6789','+44 7700 900123','12345'):
            with self.assertRaisesRegex(ValueError,'Albanian'): server.normalize_phone(bad)
        self.assertEqual(self.post('/api/contact/add',{'phone':'+393123456789'})[0],400)
    def test_on_accepts_international_numbers_and_keeps_the_albanian_shortcuts(self):
        self.assertEqual(self.on()[0],200)
        for raw,want in (('+39 312 345 6789','+393123456789'),('0039 312 345 6789','+393123456789'),('+44 7700 900123','+447700900123'),('069 123 4567','+355691234567'),('69 123 4567','+355691234567')):
            self.assertEqual(server.normalize_phone(raw),want)
        code,r=self.post('/api/contact/add',{'name':'Luca','phone':'+39 312 345 6789','consent':True})
        self.assertEqual((code,r['phone']),(200,'+393123456789'))
    def test_on_still_rejects_bad_numbers(self):
        self.on()
        for bad in ('+39 12','+1234567890123456','+0 123 456 7890','abc','','+355 12 345','+39 312 abc 6789'):
            with self.assertRaises(ValueError,msg=bad): server.normalize_phone(bad)
    def test_the_default_country_reads_local_numbers(self):
        for iso,raw,want in (('GB','07700 900123','+447700900123'),('IT','312 345 6789','+393123456789'),('IT','3921234567','+393921234567'),('DE','0151 2345 6789','+4915123456789'),
                             ('US','(212) 555-1234','+12125551234'),('HU','06 30 123 4567','+36301234567'),('IT','+393123456789','+393123456789')):
            self.on(iso);self.assertEqual(server.normalize_phone(raw),want,(iso,raw))
        self.on('GB');self.assertEqual(server.normalize_phone('+355 69 123 4567'),'+355691234567')   # an Albanian number stays Albanian
    def test_settings_reject_unknown_countries_and_survive_in_state(self):
        self.assertEqual(self.post('/api/settings',{'default_country':'ZZ'})[0],400)
        self.assertEqual(self.post('/api/settings',{'intl_numbers':'maybe'})[0],400)
        self.on('IT');st=self.get('/api/state')
        self.assertEqual((st['settings']['intl_numbers'],st['settings']['default_country']),('yes','IT'))
        self.assertIn(['IT','Italy','39'],st['countries'])
    def test_the_import_follows_the_setting(self):
        def run():
            wb=Workbook();ws=wb.active;ws.append(['phone','name']);ws.append(['+39 312 345 6789','Luca']);ws.append(['069 123 4567','Arta']);ws.append(['nope','Bad'])
            buf=io.BytesIO();wb.save(buf);return server.parse_import({'filename':'a.xlsx','data':base64.b64encode(buf.getvalue()).decode()})
        off=json.dumps(run(),default=str);self.assertIn('Invalid Albanian phone number',off);self.assertEqual(off.count('Invalid'),2)
        self.on();on=json.dumps(run(),default=str);self.assertEqual(on.count('Invalid'),1);self.assertIn('Invalid phone number',on);self.assertNotIn('Albanian',on)
    def test_incoming_chats_never_use_the_default_country(self):
        self.on('GB');self.assertEqual(server.chat_phone('393123456789'),'+393123456789');self.assertEqual(server.chat_phone('355691234567'),'+355691234567')
    def test_the_settings_page_has_a_phone_numbers_section(self):
        js=self.request('/app.js')[1].decode()
        for part in ('settingsTab','phone-form','default_country','intl_numbers','tz-form','tzName'): self.assertIn(part,js,part)


class GlobalWorkspaceTests(ApiCase):
    def test_calling_codes_are_checked_against_the_real_list(self):
        self.post('/api/settings',{'intl_numbers':'yes','default_country':'AL'})
        for ok in ('+12125551234','+79123456789','+8613800138000','+212612345678','+971501234567','+61412345678','+5511987654321'): self.assertEqual(server.normalize_phone(ok),ok)
        for bad in ('+999123456789','+1212555123','+7912345678','+99999999999','+2591234567890'):
            with self.assertRaises(ValueError,msg=bad): server.normalize_phone(bad)
    def test_the_time_zone_is_a_setting_the_server_follows(self):
        old=server.TZ
        try:
            self.assertEqual(self.post('/api/settings',{'timezone':'Mars/Base'})[0],400)
            self.assertEqual(self.post('/api/settings',{'timezone':'Asia/Dubai'})[0],200)
            self.assertEqual(self.get('/api/state')['settings']['timezone'],'Asia/Dubai');self.assertEqual(str(server.TZ),'Asia/Dubai')
        finally: server.set_timezone(old.key)


class MobileLayerTests(ApiCase):
    def test_the_phone_layer_is_served_and_pickers_become_sheets(self):
        css=self.request('/mobile.css')[1].decode();js=self.request('/mobile.js')[1].decode();dd=self.request('/dropdown.js')[1].decode()
        for part in ('.dd-sheet','.mobile-dock','.camp-table tr','.contacts-main tbody tr','.mobile-records'): self.assertIn(part,css,part)
        self.assertIn('m-kb',js);self.assertIn('dd-sheet',dd)
        self.assertIn('/mobile.css',self.request('/')[1].decode())


class BrandLogoTests(ApiCase):
    def test_the_real_verdant_logo_is_served_and_used(self):
        status,body=self.request('/verdant.svg')[:2]
        self.assertEqual(status,200);self.assertIn(b'<svg',body)
        self.assertIn('data:image/svg+xml',self.request('/mobile.css')[1].decode())
        self.assertIn('Verdant',self.request('/')[1].decode())
