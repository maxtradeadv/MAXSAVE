"""Offline synthetic network wait benchmark. Run from repo root with PYTHONPATH=tests:engine-v2:."""
from test_low_traffic import TrafficTests, CloudMinerRelay, LowTrafficRelay, PeerClient
from scripts.peer_pipeline import CloudPipeline
from unittest.mock import patch
import time
t=TrafficTests()
t.setUp()
orig=PeerClient.request
def delayed(*args,**kwargs):
    time.sleep(.025)
    return orig(*args,**kwargs)
try:
    with patch.object(PeerClient,'request',delayed):
        for cls in [CloudMinerRelay, LowTrafficRelay, CloudPipeline]:
            client=t.client(cls)
            t.calls.clear()
            waited=0
            for i in range(12):
                if i and cls==CloudPipeline:
                    client.next_status=0
                    if not i%2:client.next_packages=0
                    client.prefetch()
                time.sleep(.08)
                start=time.perf_counter()
                assert client.sync(t.db,t.now)
                if not i%2: client.packages()
                waited+=time.perf_counter()-start
            if cls==CloudPipeline:client.close()
            print(cls.__name__, len(t.calls),round(waited,3))
finally:t.doCleanups()
