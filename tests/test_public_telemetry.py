import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

path = Path(__file__).resolve().parents[1] / "research/mobile-miner/public-telemetry.py"
spec = importlib.util.spec_from_file_location("public_telemetry", path)
protocol = importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)

class PublicTelemetryTests(unittest.TestCase):
    def test_identity_persists_without_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "telemetry.key"
            first = protocol.identity(path)
            second = protocol.identity(path)
            self.assertEqual(first.public_key().public_bytes_raw(), second.public_key().public_bytes_raw())
            self.assertTrue(protocol.verify(protocol.sign(first, 450000, 1000), 1000))

    def test_tampering_wrong_network_and_expiration(self):
        key = protocol.Ed25519PrivateKey.generate()
        message = protocol.sign(key, 450000, 1000)
        self.assertFalse(protocol.verify(message, 1301))
        message["report"]["rate_milli_hs"] = 999999
        self.assertFalse(protocol.verify(message, 1000))
        message = protocol.sign(key, 450000, 1000)
        message["report"]["genesis"] = "a"*64
        self.assertFalse(protocol.verify(message, 1000))

    def test_replay_rate_limit_capacity_and_expiry(self):
        key = protocol.Ed25519PrivateKey.generate()
        second = protocol.Ed25519PrivateKey.generate()
        store = protocol.ResearchStore(capacity=1)
        def send(k,t):
            return store.ingest(json.dumps(protocol.sign(k,450000,t)).encode(),t)
        self.assertTrue(send(key,1000))
        self.assertFalse(send(key,1000))
        self.assertFalse(send(key,1059))
        self.assertTrue(send(key,1060))
        self.assertFalse(send(second,1060))
        self.assertFalse(store.ingest(b"x"*2049,1060))
        self.assertTrue(send(second,1960))
        self.assertEqual(len(store.rows),1)

    def test_no_wallet_authority_or_invalid_rates(self):
        key = protocol.Ed25519PrivateKey.generate()
        for value in (-1, True, 1.5, 10**15+1):
            self.assertFalse(protocol.verify(protocol.sign(key,value,1000),1000))
        message=protocol.sign(key,450000,1000)
        message["report"]["ledger_authority"]=True
        self.assertFalse(protocol.verify(message,1000))

    def test_stateless_admission_and_envelope_binding(self):
        gate=protocol.AdmissionGate(b"a"*32,bits=8)
        key=protocol.Ed25519PrivateKey.generate()
        raw=json.dumps(protocol.sign(key,450000,1000)).encode()
        challenge=gate.challenge(raw,1000)
        nonce=protocol.solve_challenge(challenge,65536)
        self.assertIsNotNone(nonce)
        self.assertTrue(gate.accepts(raw,challenge,nonce,1000))
        self.assertFalse(gate.accepts(raw+b" ",challenge,nonce,1000))
        self.assertFalse(gate.accepts(raw,challenge,nonce,1140))
        self.assertFalse(gate.accepts(raw,dict(challenge,bits=1),nonce,1000))
        self.assertFalse(protocol.AdmissionGate(b"b"*32,bits=8).accepts(raw,challenge,nonce,1000))
        store=protocol.AdmissionStore(gate,capacity=1)
        self.assertTrue(store.ingest_admitted(raw,challenge,nonce,1000))
        self.assertFalse(store.ingest_admitted(raw,challenge,nonce,1000))
        self.assertFalse(store.ingest_admitted(raw,challenge,-1,1000))
        self.assertFalse(store.ingest_admitted(b"x"*2049,challenge,nonce,1000))

    def test_admission_budget_bounds(self):
        with self.assertRaises(ValueError):
            protocol.AdmissionGate(b"x",bits=8)
        with self.assertRaises(ValueError):
            protocol.AdmissionGate(b"x"*32,bits=25)
        gate=protocol.AdmissionGate(b"x"*32,bits=8)
        with self.assertRaises(ValueError):
            protocol.solve_challenge(gate.challenge(b"test",1000),0)
        with self.assertRaises(ValueError):
            protocol.solve_challenge(gate.challenge(b"test",1000),2**24+1)
