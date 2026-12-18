"""Pinned HTTPS client for configured public telemetry relays; no bearer token."""
import http.client
import importlib.util
import ipaddress
import json
import socket
import ssl
from pathlib import Path
from urllib.parse import urlsplit, urlencode

spec=importlib.util.spec_from_file_location("public_telemetry",Path(__file__).with_name("public-telemetry.py"))
protocol=importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)

def public_addresses(host,port,resolver=socket.getaddrinfo):
    """Reject mixed public/private DNS answers; pin numeric sockaddr for TLS."""
    answers=resolver(host,port,type=socket.SOCK_STREAM,proto=socket.IPPROTO_TCP)
    if not answers or len(answers)>32:
        raise ValueError("invalid DNS response")
    addresses=[]
    for family,kind,proto,_,addr in answers:
        if family not in (socket.AF_INET,socket.AF_INET6) or kind!=socket.SOCK_STREAM or proto!=socket.IPPROTO_TCP:
            raise ValueError("unexpected address family")
        ip=ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or getattr(ip,"ipv4_mapped",None) is not None:
            raise ValueError("nonpublic relay address")
        if addr[1]!=port or (family==socket.AF_INET6 and addr[3]!=0):
            raise ValueError("invalid socket address")
        entry=(family,kind,proto,addr)
        if entry not in addresses:
            addresses.append(entry)
    return addresses

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,port,addresses,timeout=10):
        super().__init__(host,port,timeout=timeout,context=ssl.create_default_context())
        self.addresses=addresses
    def connect(self):
        # No proxy, redirect or second hostname lookup. Preserve original TLS SNI
        # and certificate hostname verification; never retry TLS failure as HTTP.
        last=None
        for family,kind,proto,addr in self.addresses[:2]:
            sock=socket.socket(family,kind,proto)
            try:
                sock.settimeout(self.timeout)
                sock.connect(addr)
                self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
                return
            except OSError as error:
                sock.close()
                if isinstance(error,ssl.SSLError):
                    raise
                last=error
        raise last or OSError("no public address")

class PublicHTTPS:
    """Configured bootstrap only. Timeouts are per socket operation, not DNS
    or a guaranteed end-to-end deadline. Never call from the mining hot path.
    """
    def __init__(self,seeds,resolver=socket.getaddrinfo):
        self.seeds=frozenset(protocol.relay_seeds(seeds))
        self.resolver=resolver

    def _request(self,origin,path,data=None,limit=2048):
        if origin not in self.seeds:
            raise ValueError("unconfigured relay")
        if data is not None and (not isinstance(data,bytes) or len(data)>4096):
            raise ValueError("invalid body")
        u=urlsplit(origin)
        port=u.port or 443
        addresses=public_addresses(u.hostname,port,self.resolver)
        conn=PinnedHTTPS(u.hostname,port,addresses)
        try:
            conn.request("GET" if data is None else "POST",path,body=data,
                         headers={"Accept":"application/json","Content-Type":"application/json",
                                  "Accept-Encoding":"identity","Connection":"close",
                                  "User-Agent":"MAXSAVE-Telemetry-Research/1"})
            with conn.getresponse() as response:
                if response.status!=200:
                    raise OSError("relay HTTP "+str(response.status))
                if response.getheader("Content-Type","").split(";")[0].strip().lower()!="application/json":
                    raise ValueError("unexpected response type")
                if response.getheader("Content-Encoding","identity").lower()!="identity":
                    raise ValueError("compressed response rejected")
                size=response.getheader("Content-Length")
                if size is not None and (not size.isascii() or not size.isdigit() or len(size)>9 or int(size)>limit):
                    raise ValueError("oversized response")
                raw=response.read(limit+1)
                if len(raw)>limit or (size is not None and len(raw)!=int(size)):
                    raise ValueError("invalid response size")
                return raw
        finally:
            conn.close()

    def descriptor(self,origin):
        # Only retry this idempotent read. Never replay signed submissions.
        try:
            return self._request(origin,"/telemetry/v1/descriptor")
        except (socket.timeout, socket.gaierror):
            return self._request(origin,"/telemetry/v1/descriptor")
    def challenge(self,origin,raw):
        if not isinstance(raw,bytes) or len(raw)>2048:
            raise ValueError("invalid envelope")
        return json.loads(self._request(origin,"/telemetry/v1/challenge",raw))
    def submit(self,origin,raw,challenge,nonce):
        if not isinstance(raw,bytes) or len(raw)>2048 or type(nonce) is not int or not 0<=nonce<2**53:
            raise ValueError("invalid submission")
        data=json.dumps(dict(raw=raw.decode("ascii"),challenge=challenge,nonce=nonce),separators=(",",":")).encode("ascii")
        return json.loads(self._request(origin,"/telemetry/v1/submit",data))=={"accepted":True}
    def page(self,origin,after="",limit=100):
        if not isinstance(after,str) or (after and not protocol.HEX.fullmatch(after)) or type(limit) is not int or not 1<=limit<=256:
            raise ValueError("invalid page")
        return json.loads(self._request(origin,"/telemetry/v1/reports?"+urlencode({"after":after,"limit":limit}),limit=262144))
