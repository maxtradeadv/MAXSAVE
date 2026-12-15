# MAXSAVE community relays

Desktop starts with Coin and the iMac backup. It prepares community endpoints in
the background from the GitHub directory and its Mobile mirror. A warmed client
can also use recently verified addresses when both directories are unreachable.
A brand-new client needs at least one reachable directory or an explicit peer
URL. The directory is an address list, and every node validates blocks locally.
An explicit `--peer`, `--peer-seeds` or local `peer-seeds-v2.json` retains the
operator's chosen connections.

## Run a community relay

Install Tailscale and connect it to an account with Funnel enabled. Verify or
install the usual MAXSAVE engine from the checkout first.

```bash
.venv/bin/python -c 'from maxsave.online_wallet import ensure_native; ensure_native()'
.venv/bin/python engine-v2/peer_daemon.py --native ./maxsave-rx-light --data-dir ./community-relay-data --port 18445 --publish-funnel
```

On Windows use `.\.venv\Scripts\python.exe` and `.\maxsave-rx-light.exe` in
place of the Python and engine paths. The daemon opens its native API on
loopback. The foreground Funnel exposes only that API and closes when the
daemon stops. The default public port is 8443. Choose `--funnel-port 10000`
if that port already belongs to another Tailscale service.

Once synchronized, the daemon announces its public URL and exchanges peer
lists. Discovery checks public DNS addresses, TLS, network identity and
capabilities, with short-lived cached hints and bounded admission. These
checks cannot guarantee that a peer is current. Verified blockchain history
and fork choice remain the basis for the local ledger.

Peers on the same tailnet whose names resolve to private Tailscale addresses
can still be configured explicitly with `--peer`. The automatic directory
only uses addresses that resolve to publicly routable IPs.

## Enable exchange on the existing iMac

Keep the existing HTTPS route and archive directory. Add `--discover-peers`
to the existing daemon command while retaining its configured upstreams. Run
the updated bridge installer using the interpreter already set in its
LaunchAgent. The existing relay token remains in use. Publish the Mobile
Worker after the iMac serves `GET /api/v2/peers`.

### Verify Secure Instant Resume before switching releases

For the upgrade from the monitor revision `e620881` or main `2c2f053`, first test
on a consistent SQLite backup of the existing archive with its local
checkpoint key and the same signed native executable. Keep the key private.
Run this command from the new checkout, passing the old checkout, the test
archive and the existing engine as absolute paths.

```bash
python3 research/mobile-miner/migrate-monitor-checkpoint.py --community-upgrade \
  --old-root "$MAXSAVE_OLD_CHECKOUT" --data-dir "$MAXSAVE_TEST_ARCHIVE" --native "$MAXSAVE_NATIVE"
```

The dry run authenticates the checkpoint against the old source and checks
both audited source trees. Repeat with `--apply` on the test copy and verify
that the new daemon restores the checkpoint and serves the expected tip,
archive, monitor and peer endpoints. If the dry run fails on a source mismatch
or missing checkpoint, keep the current production service running and resolve
the mismatch before switching. Apply to the real archive only with its daemon
stopped. To return to the audited previous release, stop the new daemon and
authenticate the reverse migration with `--community-upgrade --rollback`
before applying it and starting the previous daemon.

Before rollout, verify the public /peers route and test between two separate
tailnets. Start a community node B, wait for its local chain to synchronize,
and verify that iMac lists B. Let desktop C learn B while iMac is reachable.
With Coin and iMac disabled only in staging, restart C and check that it
revalidates the cached address for B, then verify block and payment delivery.
To test a brand-new C during the same outage, add B to a reachable seed
directory before the test.

## Recovery and split DNS

After a successful launch, keep the relay terminal open. The supervisor checks
the foreground child and the route every ten seconds. If either disappears it
suspends announcements and retries with delays from 5 to 120 seconds. It will
not take another service's port or follow a changed Tailscale hostname. Stop
a manually launched Funnel on the selected port before running this daemon.

For automatically discovered machine.tailnet.ts.net hosts only, when the
system returns a Tailscale address and no public address, the client sends
the hostname to Google Public DNS over HTTPS for IPv4 addresses. This exposes
the hostname and client connection IP to that resolver. Only public results
are dialed, with TLS verification against the original hostname. Explicit
operator URLs still use system DNS. The fallback does not imply trust in
a peer's chain.
