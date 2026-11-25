# G04 — global discovery laboratory

This first gate uses three independent Discovery stores and TCP loopback,
a bounded HTTP seed manifest and automatic relay setup. It tests initial
catch-up, alternating miners, convergence after the bootstrap stops, and
invalid seed endpoints. No VPN is involved. It is not a real WAN test.

Run: python -B -m unittest discover -s tests -p 'test_global_lab.py' -v

The manifest is static and contains local ports only. No public endpoint,
NAT traversal, authentication, dynamic peer gossip, public resource limits,
or transaction mempool is provided. The existing genesis, wallet, reward,
and production branch are untouched. Before WAN tests, implement and
review a bounded authenticated transport and deploy independent nodes.
