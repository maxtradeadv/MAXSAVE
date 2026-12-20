"""Optional local DNS-SD discovery. Never take an API path or IP from TXT."""
import re
from threading import Lock
from time import sleep

SERVICE = "_maxsave._tcp.local."
HOST = re.compile(r"maxsave(?:-[a-z0-9]{1,32})?\.local")


def endpoint(info):
    name = (info.server or "").lower().rstrip(".")
    if info.port != 8443 or not HOST.fullmatch(name):
        return None
    return "https://%s:8443/api/v2/" % name


def browse(*, interfaces=None):
    from zeroconf import ServiceBrowser, Zeroconf, IPVersion
    names = {}
    lock = Lock()

    class Collector:
        def add_service(self, client, kind, name):
            with lock:
                if kind == SERVICE and len(names) < 8:
                    names[name] = None

        update_service = add_service

        def remove_service(self, client, kind, name):
            with lock:
                names.pop(name, None)

    result = []
    kwargs = {"interfaces": interfaces} if interfaces else {}
    zc = Zeroconf(ip_version=IPVersion.V4Only, **kwargs)
    try:
        browser = ServiceBrowser(zc, SERVICE, Collector())
        try:
            sleep(1.5)
            with lock:
                snapshot = tuple(names)
            for name in snapshot:
                info = zc.get_service_info(SERVICE, name, timeout=350)
                url = endpoint(info) if info else None
                if url and url not in result:
                    result.append(url)
                if len(result) >= 2:
                    break
        finally:
            browser.cancel()
    finally:
        zc.close()
    return result
