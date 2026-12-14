"""Local integration check with real Caddy, rsync and a Distribution 3 executable."""
from contextlib import ExitStack
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = os.environ.get('BMCONHUB_TEST_REGISTRY')


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def launch(stack, directory, command, port):
    log = stack.enter_context((directory / (str(port) + '.log')).open('w+'))
    env = dict(os.environ, XDG_CONFIG_HOME=str(directory), XDG_DATA_HOME=str(directory),
               OTEL_TRACES_EXPORTER='none')
    proc = subprocess.Popen(command, stdout=log, stderr=log, cwd=directory, env=env)

    def stop():
        proc.terminate()
        proc.wait(timeout=10)

    stack.callback(stop)
    for _ in range(150):
        if proc.poll() is not None:
            break
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                return proc
        except OSError:
            time.sleep(.05)
    log.seek(0)
    raise AssertionError(log.read())


def issue_certs(directory):
    def openssl(*args):
        subprocess.run(['openssl', *args], cwd=directory, check=True, capture_output=True)
    openssl('req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256',
            '-nodes', '-keyout', 'ca.key', '-out', 'ca.crt', '-days', '1', '-subj', '/CN=Test CA',
            '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign')
    for name in ('server', 'sally', 'wintermute', 'neuromancer', 'unlisted'):
        openssl('req', '-new', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256',
                '-nodes', '-keyout', name+'.key', '-out', name+'.csr', '-subj', '/CN='+name)
        (directory / 'ext').write_text('subjectAltName=DNS:localhost\nextendedKeyUsage=serverAuth'
                                      if name == 'server' else 'extendedKeyUsage=clientAuth')
        openssl('x509', '-req', '-in', name+'.csr', '-CA', 'ca.crt', '-CAkey', 'ca.key',
                '-CAcreateserial', '-out', name+'.crt', '-days', '1', '-extfile', 'ext')


@unittest.skipUnless(REGISTRY, 'set BMCONHUB_TEST_REGISTRY to a Distribution 3 executable')
class RegistryIntegration(unittest.TestCase):
    def test_publication_sync_and_replica_pull(self):
        with ExitStack() as stack:
            work = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            issue_certs(work)
            access = (ROOT / 'deploy/caddy/access.caddy.example').read_text()
            access = access.replace('/etc/caddy/bmconhub/', str(work)+'/').replace('/etc/ipa/ca.crt', str(work/'ca.crt'))
            access = access.replace('LAB_CIDR', '127.0.0.1/32')
            for name in ('sally', 'wintermute', 'neuromancer'):
                der = ssl.PEM_cert_to_DER_cert((work / (name+'.crt')).read_text())
                access = access.replace(name.upper()+'_FINGERPRINT', sha256(der).hexdigest())
            (work/'access.caddy').write_text(access)
            front = {}
            for role in ('primary', 'replica'):
                replica = role == 'replica'
                store = work/role
                store.mkdir()
                backend = free_port()
                cfg = (ROOT/'deploy/distribution/config.yml.in').read_text()
                cfg = cfg.replace('/var/lib/registry', str(store)).replace(':52000', f'127.0.0.1:{backend}')
                cfg = cfg.replace('@READ_ONLY@', str(replica).lower()).replace('@PURGE_UPLOADS@', str(not replica).lower())
                config = work/(role+'.yml')
                config.write_text(cfg)
                proc = launch(stack, work, [REGISTRY, 'serve', str(config)], backend)
                if not replica:
                    primary_process = proc
                    primary_backend = backend
                front[role] = free_port()
                site = (ROOT / f'deploy/caddy/{role}.caddy').read_text()
                site = site[site.index(' {'):].replace('/etc/caddy/bmconhub/access.caddy', str(work/'access.caddy'))
                site = site.replace('127.0.0.1:52000', f'127.0.0.1:{backend}')
                config = work/(role+'.caddy')
                config.write_text('{\n admin off\n auto_https disable_redirects\n}\n'
                                  + f'https://localhost:{front[role]}' + site.replace(' {', ' {\n bind 127.0.0.1', 1))
                proxy = launch(stack, work, ['caddy', 'run', '--config', str(config), '--adapter', 'caddyfile'], front[role])
                if not replica:
                    primary_proxy = proxy

            def request(role, client, method, path, body=None, content_type=None):
                ctx = ssl.create_default_context(cafile=work/'ca.crt')
                if client:
                    ctx.load_cert_chain(work/(client+'.crt'), work/(client+'.key'))
                conn = http.client.HTTPSConnection('localhost', front[role], context=ctx, timeout=5)
                try:
                    headers = {'Accept': 'application/vnd.oci.image.manifest.v1+json'}
                    if content_type:
                        headers['Content-Type'] = content_type
                    conn.request(method, path, body, headers)
                    response = conn.getresponse()
                    return response.status, response.getheader('Location'), response.read()
                finally:
                    conn.close()

            for role in front:
                for node in ('wintermute', 'neuromancer'):
                    self.assertEqual(request(role, node, 'GET', '/v2/')[0], 200)
                    self.assertEqual(request(role, node, 'POST', '/v2/demo/blobs/uploads/')[0], 403)
                self.assertEqual(request(role, 'unlisted', 'GET', '/v2/')[0], 403)
                with self.assertRaises((ssl.SSLError, ConnectionError)):
                    request(role, None, 'GET', '/v2/')
            self.assertEqual(request('replica', 'sally', 'POST', '/v2/demo/blobs/uploads/')[0], 403)
            content = b'{"architecture":"amd64","os":"linux","rootfs":{"type":"layers","diff_ids":[]}}'
            digest = 'sha256:' + sha256(content).hexdigest()
            status, location, _ = request('primary', 'sally', 'POST', '/v2/demo/blobs/uploads/')
            self.assertEqual(status, 202)
            status, _, _ = request('primary', 'sally', 'PUT', location+'&digest='+digest, content, 'application/octet-stream')
            self.assertEqual(status, 201)
            media = 'application/vnd.oci.image.manifest.v1+json'
            manifest = json.dumps({'schemaVersion': 2, 'mediaType': media, 'layers': [], 'config': {
                'mediaType': 'application/vnd.oci.image.config.v1+json', 'digest': digest, 'size': len(content)}}).encode()
            path = '/v2/demo/manifests/v1'
            self.assertEqual(request('primary', 'sally', 'PUT', path, manifest, media)[0], 201)
            # Exercise the pod's real read-only inventory path (no node key in the client).
            from bmconhub.interface.registry import Registry, SocketConnection
            reader = work / 'reader.sock'
            probe_port = free_port()
            config = work / 'catalog.caddy'
            policy = (ROOT / 'deploy/caddy/catalog-socket.caddy').read_text()
            config.write_text('{\n admin off\n auto_https off\n}\n'
                              + f'http://127.0.0.1:{probe_port} {{\n respond 200\n}}\n'
                              + policy.replace('/run/bmconhub-catalog/registry.sock', str(reader))
                              .replace('127.0.0.1:52000', f'127.0.0.1:{primary_backend}'))
            launch(stack, work, ['caddy', 'run', '--config', str(config), '--adapter', 'caddyfile'], probe_port)
            catalog = Registry(str(reader))
            self.assertEqual(catalog.repositories(), ['demo'])
            self.assertEqual(catalog.tags('demo'), ['v1'])
            self.assertEqual(catalog.manifest('demo', 'v1')[0], 'sha256:' + sha256(manifest).hexdigest())
            if os.environ.get("BMCONHUB_TEST_CATALOG_DB") == "1":
                from test_catalog_db import verify_incident_lookup
                verify_incident_lookup(self, work, catalog, front["primary"], sha256(manifest).hexdigest())
            for method, target in [('PUT', path), ('DELETE', path), ('GET', '/v2/demo/blobs/'+digest)]:
                conn = SocketConnection(str(reader))
                try:
                    conn.request(method, target)
                    self.assertEqual(conn.getresponse().status, 403)
                finally:
                    conn.close()
            subprocess.run(['rsync', '-a', '--delay-updates', str(work/'primary')+'/', str(work/'replica')+'/'], check=True)
            primary_proxy.terminate()
            primary_proxy.wait(timeout=10)
            primary_process.terminate()
            primary_process.wait(timeout=10)
            self.assertEqual(request('replica', 'neuromancer', 'GET', path)[2], manifest)
            self.assertEqual(request('replica', 'neuromancer', 'GET', '/v2/demo/blobs/'+digest)[2], content)
