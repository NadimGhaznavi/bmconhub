from typing import Final


class DBMConHub:
    VERSION: Final[str] = "0.1.1"
    CMDB_TYPE: Final[str] = "application"
    CMDB_SUBTYPE: Final[str] = "container-registry"
    CMDB_SUPPLIER: Final[str] = "Nadim-Daniel"
    CMDB_CODENAME: Final[str] = "Release-aware catalog validation"
    CMDB_COMPONENTS = ()
    CMDB_DATABASES = (("MariaDB", "bmconhub"),)
    # Declare every owned listener; runtime defaults must use these bindings.
    CMDB_NETWORK: Final[tuple[tuple[str, str, int], ...]] = (
        ("registry", "127.0.0.1", 52000), ("catalog", "0.0.0.0", 8080),
    )
    BASE_DIR: Final[str] = "/opt/prod/bmconhub"
