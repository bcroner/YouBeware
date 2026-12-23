"""NOMGR's `vocabumalary` enum, value for value (NOMGR.hpp).

tests/test_nomgr.py reads the enum out of the linked NOMGR source and fails if
these ever drift apart.
"""

from django.db import models


class BusinessForm(models.IntegerChoices):
    individual = 1, "Individual"
    sole_prop_ssn = 2, "Sole proprietor (SSN)"
    sole_prop_tin = 3, "Sole proprietor (TIN)"
    sole_prop_ein = 4, "Sole proprietor (EIN)"
    partnership = 5, "Partnership"
    c_corp = 6, "C corporation"
    s_corp = 7, "S corporation"
    single_owner_llc = 8, "Single-owner LLC"
    multi_owner_llc = 9, "Multi-owner LLC"
    llp = 11, "LLP"
    nonprofit = 15, "Nonprofit"


GOLD = 20
OTHER_SERVICE = 28  # journalism: a story or a subscription

NATURAL_PERSON_FORMS = {
    BusinessForm.individual,
    BusinessForm.sole_prop_ssn,
    BusinessForm.sole_prop_tin,
    BusinessForm.sole_prop_ein,
}

# NOMGR has an interval_type field but gives its values no meaning yet.
# YouBeware uses 0 for "does not repeat" and 1 for "days".
INTERVAL_NONE = 0
INTERVAL_DAYS = 1
