import upgrade from "../../../maxsave/online-wallet-upgrade.mjs";
import {createWalletUpgradePolicy} from "./ledger-policy.mjs";

export const onlineWalletPolicy = upgrade.activation_height === null
  ? null
  : createWalletUpgradePolicy(upgrade.genesis, upgrade.activation_height);
