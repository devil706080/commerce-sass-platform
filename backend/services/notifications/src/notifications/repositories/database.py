import json

import psycopg
from psycopg.rows import dict_row

from notifications.config.settings import credentials, database
from notifications.core.security import Tenant


def connect(tenant: Tenant, *, migrate=False):
    secret = json.loads((credentials() / tenant.secret_file).read_text())
    return psycopg.connect(
        **database(),
        dbname=tenant.database,
        user=tenant.role("mg" if migrate else "rt"),
        password=secret["migrator_password" if migrate else "runtime_password"],
        row_factory=dict_row,
    )
