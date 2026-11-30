"""The console's own mechanics, without the client's process: the tests
written before the rules entries "Escalation, EDD and service levels" and
"Proof of address" check auto-verify, the rejection of a fake and the hit
outcomes as the console does them when no entry asks for more (a fake
rejected by itself, a confirmed hit closing the case, no proof of address,
no clocks). They switch those two entries off for their module:

    from tests import process_off
    setUpModule, tearDownModule = process_off.module()

tests/test_client_process.py checks the process itself, with the entries.
"""
from unittest import mock

from fincrime import decision_rules, escalation, poa

KEYS = set(escalation.KEYS) | set(poa.KEYS)


def module():
    real = decision_rules.rules_entry
    patch = mock.patch.object(decision_rules, "rules_entry",
                              lambda case, keys: None if set(keys) & KEYS else real(case, keys))
    return patch.start, patch.stop
