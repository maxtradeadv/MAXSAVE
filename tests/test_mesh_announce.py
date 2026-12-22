import json
from unittest import TestCase
from unittest.mock import patch

from scripts import announce_lan as lan
from scripts.relay_readiness import NETWORK


class LanAnnouncement(TestCase):
    def test_reject_unsuitable_interfaces_and_names(self):
        for host, address in (("other.local", "192.168.1.5"), ("maxsave.local", "127.0.0.1"),
                              ("maxsave.local", "8.8.8.8"), ("maxsave.local.", "10.1.2.3")):
            with self.assertRaises(ValueError):
                lan.verify(host, address)

    def test_checks_local_bind_tls_and_ready_network(self):
        host, address = "maxsave-home.local", "192.168.1.42"
        with patch.object(lan.socket, "socket") as local, patch.object(lan.socket, "create_connection") as dial, \
                patch.object(lan.ssl, "create_default_context") as ctx, patch.object(lan, "HTTPSConnection") as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            data = dict(genesis=NETWORK, database_ok=True, emission_version=4, branch_locator=True,
                        local_height=42, local_tip="1"*64)
            response.read.return_value = json.dumps(data).encode()
            lan.verify(host, address)
            local.return_value.__enter__.return_value.bind.assert_called_once_with((address, 0))
            dial.assert_called_once_with((address, 8443), timeout=5)
            self.assertEqual(ctx.return_value.wrap_socket.call_args.kwargs["server_hostname"], host)
            for overrides in (dict(database_ok=False), dict(genesis="0"*64), dict(local_height=0)):
                response.read.return_value = json.dumps(dict(data, **overrides)).encode()
                with self.assertRaises(ValueError):
                    lan.verify(host, address)
