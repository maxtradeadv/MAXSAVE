"""Run a three-peer loopback testnet scenario with a checkpoint restart."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .checkpoint import load_checkpoint, save_checkpoint
from .miner import mine_on_tip
from .peer import LocalPeer
from .wallet import Wallet


def _mine(peer, wallet, tier=0, transactions=()):
    if mine_on_tip(peer, wallet.address, tier, transactions) is None:
        raise RuntimeError("local nonce window exhausted")


def _relay(source, target):
    with target.listen() as port:
        source.send_active_branch(port)


def run(checkpoint_path):
    alice, bob, recipient = Wallet.generate(), Wallet.generate(), Wallet.generate()
    winner, isolated, observer = LocalPeer(), LocalPeer(), LocalPeer()

    _mine(winner, alice)
    _relay(winner, isolated)
    _relay(winner, observer)
    _mine(isolated, bob, tier=4)
    losing_reward = next(iter(isolated.tip.state.coins))
    _mine(winner, alice, tier=1)

    # Equal work keeps the isolated node on its existing fork.
    old_tip = isolated.tip
    _relay(winner, isolated)
    if isolated.tip != old_tip:
        raise RuntimeError("equal-work fork unexpectedly replaced the tip")

    _mine(winner, alice)
    spend = alice.transfer(winner.tip, recipient.address, 1)
    _mine(winner, alice, transactions=[spend])
    _relay(winner, isolated)
    if isolated.tip != winner.tip or losing_reward in isolated.tip.state.coins:
        raise RuntimeError("rejoining peer did not roll back the losing branch")

    save_checkpoint(isolated, checkpoint_path)
    isolated = load_checkpoint(checkpoint_path)
    if isolated.tip != winner.tip:
        raise RuntimeError("checkpoint replay changed the active state")

    _relay(isolated, observer)
    if observer.tip != winner.tip:
        raise RuntimeError("observer did not catch up from the restarted peer")
    balance = recipient.balance(observer.tip).spendable_next_block
    if balance != 1:
        raise RuntimeError("unexpected recipient balance")
    return observer.tip.height, balance


def main():
    with TemporaryDirectory(prefix="maxsave-testnet-") as directory:
        height, balance = run(Path(directory) / "active-chain.dat")
    print(f"Three peers converged at height {height} after reorg and restart; "
          f"recipient has {balance} test atom.")


if __name__ == "__main__":
    main()
