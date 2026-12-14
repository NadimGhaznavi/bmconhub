"""Provision narrow MariaDB grants. Only the install action uses DBA authority."""
import hashlib
import os
import re
import subprocess
import tempfile

from bmconhub.interface.publisher_credentials import private_file


def command(args, *, data=None, label, timeout=60):
    # Some tools echo SQL, credentials or Secret payloads on failure. Never relay
    # their captured streams or include input in an exception.
    env = None
    if args[0] == "mariadb":
        env = os.environ.copy()
        env.pop("MYSQL_PWD", None)
    result = subprocess.run(args, input=data if data is not None else "", text=True,
                            capture_output=True, timeout=timeout, env=env)
    if result.returncode:
        code = re.search(r"\bERROR (\d+) \(([A-Z0-9]+)\)", result.stderr)
        detail = f", MariaDB {code[1]}/{code[2]}" if code else ""
        raise ValueError(f"{label} failed ({args[0]}, exit {result.returncode}{detail})")
    return result.stdout


def account(user, host, *, scoped=True):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}", user):
        raise ValueError("Invalid MariaDB account name")
    if not re.fullmatch(r"[A-Za-z0-9_.:%/-]{1,255}", host) or (scoped and host == "%"):
        raise ValueError("Specify a scoped MariaDB account host (Sally or pod egress)")
    return f"'{user}'@'{host}'"


READER_GRANTS = {"catalog_image": {"SELECT"}, "catalog_release": {"SELECT"}}
WRITER_GRANTS = {"catalog_release": {"SELECT", "INSERT"}}


def password_hash(password):
    inner = hashlib.sha1(password.encode("latin1")).digest()
    return "*" + hashlib.sha1(inner).hexdigest().upper()


class Database:
    def __init__(self, host, port, ca, dba_file, dba_user):
        self.transport = ["--protocol=tcp", "--host=" + host, f"--port={port}", "--connect-timeout=5",
                          "--ssl", "--ssl-ca=" + str(ca), "--ssl-verify-server-cert", "--batch", "--skip-column-names"]
        if dba_file:
            private_file(dba_file)
            self.admin = ["mariadb", "--defaults-file=" + str(dba_file.resolve())]
        else:
            command(["klist", "-s"], label="Kerberos ticket preflight")
            self.admin = ["mariadb", "--no-defaults", "--default-auth=auth_gssapi_client", "--user=" + dba_user]
            plugin = self.sql("SELECT plugin FROM mysql.user WHERE CONCAT(User,'@',Host)=CURRENT_USER()")
            if plugin.strip() != "gssapi":
                raise ValueError("The DBA login is not mapped to MariaDB GSSAPI; use --dba-file for native logins")

    def sql(self, sql):
        return command([*self.admin, *self.transport], data=sql, label="MariaDB provisioning query")

    def inspect(self, user, host, password, required):
        """Reject drift before changing resources. Return missing grants or None for a new login."""
        identity = account(user, host)
        row = self.sql(f"SELECT plugin,authentication_string,ssl_type FROM mysql.user "
                       f"WHERE User='{user}' AND Host='{host}';").strip()
        if not row:
            return None
        if not password:
            raise ValueError(f"{identity} exists without a retained credential; refusing to reset it")
        if row.split("\t") != ["mysql_native_password", password_hash(password), "ANY"]:
            raise ValueError(f"{identity}: retained credential, auth plugin or TLS policy differs; no reset performed")
        missing = {table: set(privs) for table, privs in required.items()}
        for grant in self.sql(f"SHOW GRANTS FOR {identity}").splitlines():
            prefix = grant.split(" TO ", 1)[0].replace("`", "")
            if "WITH GRANT OPTION" in grant or " OR " in grant:
                raise ValueError(f"Unexpected authority on {identity}")
            if prefix == "GRANT USAGE ON *.*":
                continue
            match = re.fullmatch(r"GRANT ([A-Z, ]+) ON bmconhub\.(\w+)", prefix)
            if not match or not set(match[1].split(", ")).issubset(required.get(match[2], set())):
                raise ValueError(f"Unexpected grants on {identity}; refusing to adopt an overprivileged account")
            missing[match[2]].difference_update(match[1].split(", "))
        return missing

    def ensure(self, user, host, password, required):
        identity = account(user, host)
        missing = self.inspect(user, host, password, required)
        if missing is None:
            self.sql(f"CREATE USER {identity} IDENTIFIED VIA mysql_native_password "
                     f"USING '{password_hash(password)}' REQUIRE SSL;")
            missing = required
        for table, privileges in missing.items():
            if privileges:
                self.sql(f"GRANT {', '.join(sorted(privileges))} ON bmconhub.{table} TO {identity};")

    def verify_writer(self, username, host, password):
        # Options file is private and temporary; neither argv nor environment contains a password.
        escaped = password.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
        with tempfile.NamedTemporaryFile(mode="w") as option:
            option.write('[client]\npassword="' + escaped + '"\n')
            option.flush()
            result = command(["mariadb", "--defaults-file=" + option.name, *self.transport, "--user=" + username],
                             data="SELECT CURRENT_USER(); SELECT digest FROM bmconhub.catalog_release LIMIT 0;",
                             label="Publisher TLS login and metadata read")
        if result.strip() != f"{username}@{host}":
            raise ValueError("Publisher login matched an unexpected MariaDB account host")
