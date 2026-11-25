import json
import unittest
from unittest.mock import patch, MagicMock
from maxsave.online import check_cloud, URL
from maxsave.network import DISCOVERY_GENESIS_ID

class OnlineTests(unittest.TestCase):
    @patch("maxsave.online.urllib.request.urlopen")
    def test_cloud_request_identifies_client(self, urlopen):
        response=MagicMock()
        response.read.return_value=json.dumps({"database_ok":True,"genesis":DISCOVERY_GENESIS_ID.hex(),"relay_enabled":True,"token_required":False}).encode()
        urlopen.return_value.__enter__.return_value=response
        self.assertTrue(check_cloud()["database_ok"])
        request=urlopen.call_args[0][0]
        self.assertEqual(request.full_url,URL)
        self.assertEqual(request.get_header("User-agent"),"MAXSAVE-Node/1.0")
