import os
from dataclasses import replace
from uuid import uuid4

import pytest

from identity_access.config.settings import discovery_settings
from identity_access.services.discovery import Limited, limit_lookups

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DISCOVERY_REDIS"), reason="Disposable Redis only")


def test_lookup_limits_are_scoped_to_browser_and_tenant():
    config = replace(discovery_settings(), lookups_per_minute=12)
    tenant, browser = uuid4(), uuid4()
    for _ in range(10):
        limit_lookups(config, tenant, browser)
    with pytest.raises(Limited):
        limit_lookups(config, tenant, browser)
    limit_lookups(config, tenant, uuid4())
    with pytest.raises(Limited):
        limit_lookups(config, tenant, uuid4())
    limit_lookups(config, uuid4(), browser)
