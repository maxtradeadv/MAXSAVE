import sqlite3
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from demo import DOMAIN, Wallet, Coin, Entry, LedgerState, Path, TemporaryDirectory, encode_payload, sha256
from sdk import Exchange, ResearchHeader, project


class Accounting(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'book.sqlite3'
        self.hot, self.user, self.external = [Wallet.generate() for _ in range(3)]
        self.dest = self.external.address
        self.ts = int(time.time())
        self.book = self.reopen()
        self.coins = {'a'*64+':reward':Coin(self.hot.address,100,1),
                      'b'*64+':reward':Coin(self.dest,100,1)}
        self.pay = self.external.transfer(self.entry(),self.user.address,70,genesis_id=DOMAIN)
        self.out = self.hot.transfer(self.entry(),self.dest,40,genesis_id=DOMAIN)
        self.sync([[self.pay],[]])

    def entry(self,block=DOMAIN,height=1,work=1):
        return Entry(block,DOMAIN,height,self.ts,1,work,LedgerState(200,self.coins,self.dest))

    def reopen(self):
        return Exchange(self.path,{self.user.address:'Alice'},self.hot.address,
                        depth=2,max_age=600,genesis=DOMAIN)

    def node(self,txs,work):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table lab_blocks(block_id,raw,payload)')
        keys = []
        for items in txs:
            payload = encode_payload(self.dest,0,items)
            h = ResearchHeader(keys[-1] if keys else DOMAIN,sha256(payload).digest(),1,self.ts,0)
            db.execute('insert into lab_blocks values(?,?,?)',(h.block_id,h.encode(),payload))
            keys.append(h.block_id)
        entry = self.entry(keys[-1],len(keys),work)
        chain = SimpleNamespace(anchor_id=DOMAIN,tip=keys[-1],entries={keys[-1]:entry},active_path=lambda:keys)
        return SimpleNamespace(chain=chain,db=db)

    def sync(self,txs,work=2):
        self.primary = self.node(txs,work)
        self.parent = self.primary.chain.entries[self.primary.chain.tip]
        return self.book.sync(self.primary,self.node(txs,work))

    def test_duplicate_and_conflict(self):
        self.book = self.reopen()
        self.sync([[self.pay],[]])
        self.assertEqual(self.book.report('Alice')['available'],70)
        self.assertTrue(self.book.reserve('id','Alice',self.dest,40))
        self.assertFalse(self.book.reserve('id','Alice',self.dest,40))
        for rid,n in [('id',41),('new',31),('bad',True)]:
            with self.assertRaises(ValueError):
                self.book.reserve(rid,'Alice',self.dest,n)

    def test_chain_hold(self):
        self.assertEqual(self.sync([[],[],[]],3),'deposit reorg')
        self.assertEqual(self.book.report('Alice')['available'],0)
        with self.assertRaises(ValueError):
            self.book.reserve('id','Alice',self.dest,1)

    def test_pending(self):
        self.book = Exchange(self.path.with_suffix('.other'),{self.user.address:'Alice'},
                             self.hot.address,depth=2,max_age=600,genesis=DOMAIN)
        self.sync([[self.pay]],1)
        self.assertEqual(self.book.report('Alice')['available'],0)
        self.sync([[self.pay],[]])
        self.assertEqual(self.book.report('Alice')['available'],70)

    def test_disagreement(self):
        with self.assertRaises(ValueError):
            self.book.sync(self.primary,self.node([[],[]],2))
        self.assertTrue(self.book.report('Alice')['hold'])

    def test_stale(self):
        with patch('sdk.time.time',return_value=self.ts+601):
            with self.assertRaises(ValueError):
                self.book.reserve('req','Alice',self.dest,1)

    def test_tamper(self):
        self.primary.db.execute("update lab_blocks set payload=x'00'")
        with self.assertRaisesRegex(ValueError,'commitment'):
            self.book.sync(self.primary,self.node([[self.pay],[]],2))

    def test_internal(self):
        tx = self.hot.transfer(self.entry(),self.user.address,20,genesis_id=DOMAIN)
        data = encode_payload(self.dest,0,[tx])
        self.assertFalse(project([(b'a'*32,encode_payload(self.hot.address,0,[])),
                                  (bytes.fromhex('a'*64),encode_payload(self.dest,0,[])),
                                  (b'b'*32,data)],self.book.owners,DOMAIN)[0])

    def test_withdrawal(self):
        self.book.reserve('w','Alice',self.dest,40)
        wrong = self.hot.transfer(self.entry(),self.dest,39,genesis_id=DOMAIN)
        with self.assertRaises(ValueError):
            self.book.approve('w',self.parent,wrong)
        txid = self.book.approve('w',self.parent,self.out)
        peer = Mock(genesis=DOMAIN.hex())
        peer.publish_package.side_effect = [TimeoutError(),1]
        with self.assertRaises(TimeoutError):
            self.book.submit('w',peer)
        self.book = self.reopen()
        self.assertEqual(self.book.submit('w',peer),txid)
        self.assertEqual(peer.publish_package.call_args_list[0],peer.publish_package.call_args_list[1])
        with self.assertRaises(ValueError):
            self.book.submit('w',peer)
        self.sync([[self.pay],[],[self.out],[]],4)
        report = self.book.report('Alice')
        self.assertEqual(report['available'],30)
        self.assertEqual(report['payouts'][0][-1],'settled')
        self.assertEqual(self.sync([[self.pay],[],[],[],[]],5),'withdrawal reorg')

    def test_reserves(self):
        self.book.reserve('w','Alice',self.dest,40)
        self.assertEqual(self.book.coverage(self.parent),dict(custody=100,liabilities=70,surplus=30))
        self.coins.clear()
        with self.assertRaisesRegex(ValueError,'reserves'):
            self.sync([[self.pay],[]])
        self.assertEqual(self.book.report('Alice')['available'],0)

    def test_wrong_network_and_signature(self):
        self.book.reserve('w','Alice',self.dest,40)
        with self.assertRaises(ValueError):
            self.book.approve('w',self.parent,self.out[:2]+['00'*64])
        self.book.approve('w',self.parent,self.out)
        peer = Mock(genesis='00'*32)
        with self.assertRaisesRegex(ValueError,'network'):
            self.book.submit('w',peer)
        peer.publish_package.assert_not_called()

    def test_two_journals(self):
        from contextlib import ExitStack
        from exchange import ResearchJournal, INITIAL_TARGET, POW_LIMIT
        with ExitStack() as stack:
            journals = []
            data = encode_payload(self.dest,0,[])
            header = ResearchHeader(DOMAIN,sha256(data).digest(),INITIAL_TARGET,self.ts,0)
            for n in range(2):
                journal = stack.enter_context(ResearchJournal(
                    self.path.with_name(str(n)+'.sqlite'),DOMAIN,self.ts-60,INITIAL_TARGET,
                    lambda key,raw:bytes(32),pow_limit=POW_LIMIT,disk_index=True))
                journal.accept(header.encode(),data,local_time=self.ts)
                journals.append(journal)
            kit = Exchange(self.path.with_suffix('.new'),{self.user.address:'Alice'},
                           self.hot.address,depth=2,max_age=600,genesis=DOMAIN)
            self.assertEqual(kit.sync(*journals),'synced')
            self.assertEqual(kit.report('Alice')['tip'],header.block_id.hex())

    def test_same_journal_different_handles(self):
        path = self.path.with_suffix('.journal')
        other = self.node([[self.pay],[]],2)
        for node in (self.primary,other):
            node.db = sqlite3.connect(path)
            self.addCleanup(node.db.close)
        with self.assertRaisesRegex(ValueError,'independent'):
            self.book.sync(self.primary,other)
        self.assertTrue(self.book.report('Alice')['hold'])

    def test_changed_policy(self):
        with self.assertRaises(TypeError):
            self.book.owners[self.dest] = 'Alice'
        self.book.depth = 1
        with self.assertRaisesRegex(ValueError,'policy'):
            self.book.report('Alice')

    def test_corrupt_payment_is_not_sent(self):
        self.book.reserve('w','Alice',self.dest,40)
        self.book.approve('w',self.parent,self.out)
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE payouts SET txid='wrong'")
        peer = Mock(genesis=DOMAIN.hex())
        with self.assertRaisesRegex(ValueError,'identity'):
            self.book.submit('w',peer)
        peer.publish_package.assert_not_called()

    def test_reorg_keeps_last_consistent_book(self):
        self.book.reserve('w','Alice',self.dest,40)
        self.book.approve('w',self.parent,self.out)
        self.sync([[self.pay],[],[self.out],[]],4)
        before = self.book.report('Alice')
        extra = ['c'*64+':0',[[self.user.address,1]],'fixture']
        self.assertEqual(self.sync([[self.pay],[],[extra],[],[]],5),'withdrawal reorg')
        after = self.reopen().report('Alice')
        for name in ('tip','deposits','payouts'):
            self.assertEqual(before[name],after[name])
        self.assertEqual(after['available'],0)


class HTTPIntegration(unittest.TestCase):
    def setUp(self):
        from http_api import Client, serve
        import secrets
        self.lab = Accounting()
        self.addCleanup(self.lab.doCleanups)
        self.lab.setUp()
        token = secrets.token_hex(32)
        listener = serve(self.lab.book, "Alice", token)
        self.port = listener.__enter__()
        self.addCleanup(listener.__exit__, None, None, None)
        self.client = Client(self.port, token)
        self.req = dict(request_id="api-1", destination=self.lab.dest, atoms=40)

    def test_scoped_reads_and_no_remote_credit(self):
        from http_api import Client
        self.assertEqual(Client(self.port, "wrong").request("/balance")[0], 401)
        self.assertEqual(self.client.request("/deposit", {"atoms": 10})[0], 405)
        self.assertEqual(self.client.request("/balance?customer=Bob")[0], 404)
        status, row = self.client.request("/deposit")
        self.assertEqual((status, row["addresses"]), (200, [self.lab.user.address]))
        self.assertTrue(row["deposits"][0]["credited"])
        self.assertEqual(self.client.request("/balance")[1]["available_atoms"], 70)

    def test_http_reservation_and_settlement(self):
        call = self.client.request
        self.assertEqual(call("/withdraw", self.req)[0], 201)
        self.assertEqual(call("/withdraw", self.req), (200, dict(request_id="api-1", created=False)))
        self.assertEqual(call("/withdraw", dict(self.req, atoms=39))[0], 409)
        self.assertEqual(call("/withdraw", dict(self.req, request_id="other"))[0], 409)
        self.assertEqual(call("/balance")[1]["available_atoms"], 30)
        self.assertEqual(call("/withdraw")[1]["withdrawals"][0]["stage"], "reserved")
        lab = self.lab
        txid = lab.book.approve("api-1", lab.parent, lab.out)
        peer = Mock(genesis=DOMAIN.hex())
        peer.publish_package.return_value = 1
        lab.book.submit("api-1", peer)
        self.assertEqual(call("/withdraw")[1]["withdrawals"][0]["stage"], "sent")
        lab.sync([[lab.pay], [], [lab.out], []], 4)
        self.assertEqual(call("/withdraw")[1]["withdrawals"],
                         [dict(request_id="api-1", atoms=40, txid=txid, stage="settled")])
        self.assertEqual(call("/balance")[1]["available_atoms"], 30)

    def test_invalid_requests_and_hold(self):
        for changes in (dict(atoms=True), dict(atoms=-1), dict(customer="Bob"),
                        dict(destination="invalid"), dict(request_id="")):
            self.assertEqual(self.client.request("/withdraw", dict(self.req, **changes))[0], 400)
        with self.assertRaises(ValueError):
            self.lab.book.sync(self.lab.primary, self.lab.node([[], []], 2))
        self.assertTrue(self.client.request("/balance")[1]["hold"])
        self.assertEqual(self.client.request("/withdraw", self.req)[0], 503)
        self.assertEqual(self.client.request("/withdraw")[1]["withdrawals"], [])
