"""Bound anonymous lookups across Identity replicas before querying the tenant."""
from functools import lru_cache
from uuid import UUID

from redis import Redis

from identity_access.config.settings import DiscoverySettings

_LIMIT = """
local count = redis.call('INCR',KEYS[1])
if count == 1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end
return count
"""


class Limited(Exception):
    pass


@lru_cache(maxsize=1)
def cache(config: DiscoverySettings) -> Redis:
    return Redis(host=config.redis_host, port=config.redis_port, password=config.redis_password,
                 ssl=config.redis_tls, max_connections=24, socket_connect_timeout=2, socket_timeout=2)


def limit_lookups(config: DiscoverySettings, tenant: UUID, browser: UUID) -> None:
    db = cache(config)
    prefix = f"discovery:{tenant}"
    # The tenant ceiling still applies when callers discard their browser cookie.
    for key, limit in ((prefix, config.lookups_per_minute), (f"{prefix}:{browser}", 10)):
        if db.eval(_LIMIT, 1, key, 60) > limit:
            raise Limited
