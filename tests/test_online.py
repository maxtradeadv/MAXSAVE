import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError
from maxsave import online, online_wallet
from maxsave.online import check_cloud, URL
from maxsave.network import DISCOVERY_GENESIS_ID

class OnlineTests(unittest.TestCase):
    def test_wallet_launcher_opens_without_coin_or_native_engine(self):
        error = HTTPError(online_wallet.node.URL + "status", 500, "Internal Server Error", {}, None)
        with TemporaryDirectory() as directory:
            with patch.object(online_wallet.node, "api", side_effect=error) as api, \
                    patch.object(online_wallet, "ensure_native", side_effect=TimeoutError) as ensure_native, \
                    patch.object(online_wallet, "serve") as serve:
                result = online.main(["--open", "--data-dir", directory])

            self.assertEqual(result, 0)
            api.assert_not_called()
            ensure_native.assert_not_called()
            serve.assert_called_once_with(Path(directory), 0)

    @patch("maxsave.online.urllib.request.urlopen")
    def test_cloud_request_identifies_client(self, urlopen):
        response=MagicMock()
        response.read.return_value=json.dumps({"database_ok":True,"genesis":DISCOVERY_GENESIS_ID.hex(),"relay_enabled":True,"token_required":False}).encode()
        urlopen.return_value.__enter__.return_value=response
        self.assertTrue(check_cloud()["database_ok"])
        request=urlopen.call_args[0][0]
        self.assertEqual(request.full_url,URL)
        self.assertEqual(request.get_header("User-agent"),"MAXSAVE-Node/1.0")
