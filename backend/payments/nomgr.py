"""Ask NOMGR whether a payment may clear. See nomgr_bridge/bridge.cpp for the protocol."""

import logging
import subprocess
from dataclasses import dataclass

from django.conf import settings

log = logging.getLogger(__name__)


class NomgrUnavailable(Exception):
    """NOMGR gave no answer. No payment may go through without one."""


@dataclass(frozen=True)
class Verdict:
    clear: bool
    stage: str = ""
    shortfall: int = 0

    @property
    def message(self):
        return {
            "": "",
            "structural": "One of you has blocked payments with the other.",
            "vault": "The vault cannot cover this payment. Please tell the site's operators.",
            "account": f"Your account is short by {self.shortfall:,} mg of gold.",
        }[self.stage]


def check(offer_id, milligrams, vault_mg, account_mg, payer, payees):
    parties = [payer, *payees]
    lines = [f"offer {offer_id} {milligrams}", f"vault {vault_mg}", f"account {account_mg}"]
    lines += [f"participant {p.nomgr_id} {int(p.natural_person)}" for p in parties]
    lines.append(f"offering {payer.nomgr_id}")
    lines += [f"require {p.nomgr_id}" for p in payees]
    for p in parties:
        # A boycott only matters between the people in this trade.
        lines += [
            f"ban {p.nomgr_id} {banned}"
            for banned in p.bans.filter(pk__in=[q.pk for q in parties]).values_list("nomgr_id", flat=True)
        ]
    lines.append("end\n")

    try:
        done = subprocess.run(
            [settings.NOMGR_BRIDGE], input="\n".join(lines), capture_output=True, text=True, timeout=10, check=True
        )
        words = done.stdout.split()
        if words == ["clear"]:
            return Verdict(True)
        if words == ["refused", "structural"]:
            return Verdict(False, "structural")
        if len(words) == 3 and words[0] == "refused" and words[1] in ("vault", "account"):
            return Verdict(False, words[1], int(words[2]))
        raise ValueError(f"unexpected answer {done.stdout!r}")
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        log.error("NOMGR check failed: %s", error)
        raise NomgrUnavailable("Payments are paused: NOMGR is not answering. You have not been charged.") from error
