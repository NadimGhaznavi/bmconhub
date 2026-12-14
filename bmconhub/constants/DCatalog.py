from typing import Final


class DCatalog:
    REGISTRY: Final = "registry.lab.osoyalce.com"
    SOCKET: Final = "/run/bmconhub-catalog/registry.sock"
    DB_HOST: Final = "db.lab.osoyalce.com"
    DATABASE: Final = "bmconhub"
    TLS_CA: Final = "/etc/ipa/ca.crt"
    TIMEOUT: Final = 5
    PAGE_SIZE: Final = 100
    MAX_RESPONSE: Final = 8 * 1024 * 1024
