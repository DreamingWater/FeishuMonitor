import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import monitor as m

class Monitor(unittest.TestCase):
    a = dt.datetime(2026,12,14,6,tzinfo=m.TZ)
    b = a+dt.timedelta(hours=3)
    msg = dict(message_id='om_a',create_time=a.isoformat(),sender={'id':'ou_a'},
               msg_type='post',content='<script>做多 4000 ![Image](img_123)')

    def row(self,images=True,**changes):
        return m.extract(dict(self.msg,**changes),'oc_a',{'ou_a'},self.a,self.b,images)

    def test_scope(self):
        self.assertIsNone(self.row(sender={'id':'ou_b'}))
        self.assertIsNone(self.row(chat_id='oc_b'))
        self.assertIsNone(self.row(deleted=True))
        self.assertIsNone(self.row(create_time=self.b.isoformat()))
        self.assertTrue(self.row(create_time=(self.b-dt.timedelta(milliseconds=1)).isoformat()))
        self.assertIsNone(self.row(False,msg_type='image'))
        self.assertEqual(self.row(False)[-1],'[]')

    def test_pages(self):
        page = dict(ok=True,data=dict(has_more=True,page_token='x',messages=[self.msg]))
        with patch.object(m,'call',return_value=page):
            with self.assertRaises(ValueError):
                list(m.pages('oc_a',False))

    def test_view(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m,'OUT',Path(d)), patch.object(m,'picture',return_value='images/a.jpg') as pic:
            m.report([self.row()],{'ou_a':'管理员'},'测试',keywords=['做多'])
            pic.assert_called_once_with('om_a','img_123')
            doc = (Path(d)/'history.html').read_text(encoding='utf-8-sig')
            self.assertIn('&lt;script&gt;',doc)
            self.assertIn('<mark>做多</mark>',doc)
            self.assertIn('images/a.jpg',doc)

    def test_three_days(self):
        spans=list(m.windows(dict(last_complete_days=3,daily_window=['06:00','09:00']),self.a+dt.timedelta(days=3),False,None))
        self.assertEqual(len(spans),3)
        self.assertEqual(spans[0],(self.a,self.b))

    def test_ids_only(self):
        cfg=dict(sender_open_ids=['ou_a'])
        self.assertEqual(m.targets(cfg),{'ou_a':'ou_a'})
        with self.assertRaises(ValueError):
            m.targets(dict(sender_open_ids=['ou_a','ou_a'],sender_names=['A','B']))

    def test_permissions(self):
        user=dict(status='ready',verified=True,scope=' '.join(m.REQUIRED))
        cfg=dict(sender_open_ids=['ou_a'],link_notifications=True)
        with patch.object(m,'call',return_value={'identities':{'user':user}}):
            m.authorize(cfg)
            with self.assertRaisesRegex(ValueError,'user_setting'):
                m.authorize(cfg,'watch')
            with self.assertRaisesRegex(ValueError,'members'):
                m.authorize({})

    def test_image_marker(self):
        self.assertEqual(self.row(msg_type='image',content='[Image: img_xyz]')[-1],'["img_xyz"]')

    @unittest.skipUnless(m.os.name=='nt','Windows only')
    def test_recovery(self):
        import notify_guard as g
        with tempfile.TemporaryDirectory() as d, patch.object(g,'PENDING',Path(d)/'flag'), \
             patch.object(g,'log'), patch.object(g,'request') as request, patch.object(g,'CHAT','oc_new'):
            g.PENDING.write_text('oc_old')
            request.side_effect=[{},dict(items=[dict(chat_id='oc_old',is_muted=False)])]
            g.restore()
            self.assertFalse(g.PENDING.exists())
            self.assertEqual(request.call_args_list[0].args[1],dict(chat_settings=[dict(chat_id='oc_old',is_muted=False)]))
