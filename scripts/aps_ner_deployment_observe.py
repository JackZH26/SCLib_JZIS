"""Read-only public-route and deployed-image observation; no import designation.

Only known public health/version URLs and fixed service source hashes leave the
VPS. Credentials, complete environment/configuration and source bytes stay there.
"""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import urllib.request

SITE = Path(__file__).resolve().parents[1]
PROJECT = SITE.parent
ROOT = PROJECT / "runtime/materials-aps-ner-v1"


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def nginx_routes(config):
    """Observe only explicit target-server routes, never expand include guesses."""
    tokens = re.findall(
        r"""\#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[{};]|[^\s{};]+""", config
    )
    root = dict(header=[], statements=[], children=[])
    stack = [root]
    statement = []
    for token in tokens:
        if token.startswith("#"):
            continue
        if token == "{":
            child = dict(header=statement, statements=[], children=[])
            stack[-1]["children"].append(child)
            stack.append(child)
            statement = []
        elif token == "}":
            if len(stack) < 2 or statement:
                raise ValueError("nginx_unbalanced_configuration")
            stack.pop()
        elif token == ";":
            stack[-1]["statements"].append(statement)
            statement = []
        else:
            statement.append(token)
    if len(stack) != 1 or statement:
        raise ValueError("nginx_unbalanced_configuration")
    routes = []

    def visit(node):
        if node["header"] == ["server"]:
            names = [
                x
                for s in node["statements"]
                if s and s[0] == "server_name"
                for x in s[1:]
            ]
            names = sorted(set(names) & {"api.jzis.org", "jzis.org", "www.jzis.org"})
            if names:
                listens = [s[1:] for s in node["statements"] if s and s[0] == "listen"]
                for child in node["children"]:
                    if child["header"] not in [
                        ["location", "/sclib/"],
                        ["location", "/"],
                    ]:
                        continue
                    proxies = [
                        s[1]
                        for s in child["statements"]
                        if len(s) == 2 and s[0] == "proxy_pass"
                    ]
                    for proxy in proxies:
                        if re.fullmatch(
                            r"http://127\.0\.0\.1:[1-9]\d{0,4}(?:/[A-Za-z0-9_./-]*)?",
                            proxy,
                        ):
                            routes.append(
                                dict(
                                    server_names=names,
                                    listens=listens,
                                    location=child["header"][1],
                                    proxy_pass=proxy,
                                )
                            )
        for child in node["children"]:
            visit(child)

    visit(root)
    return routes


REMOTE = r'''
import hashlib,json,os,re,shutil,socket,subprocess,urllib.parse,urllib.request
from pathlib import Path
if os.getuid()!=0 or socket.gethostname().split('.')[0]!='srv1554116':raise ValueError('wrong VPS')
os.nice(19)
free=shutil.disk_usage('/data/sclib/aps-ner-v1').free
if free<64*1024**3:raise ValueError('vps_free_floor')
services=[]
for service in ['sclib-api','sclib-frontend']:
 raw=json.loads(subprocess.run(['docker','inspect',service],capture_output=True,text=True,check=True,timeout=10).stdout)[0]
 env={}
 for entry in raw['Config']['Env']:
  key,_,value=entry.partition('=')
  if key=='GIT_SHA' and re.fullmatch(r'[a-fA-F0-9]{7,40}|dev',value):env[key]=value
  if key in {'API_BASE_SERVER','NEXT_PUBLIC_API_BASE','NEXT_PUBLIC_BASE_PATH'}:
   parsed=urllib.parse.urlsplit(value)
   if key=='NEXT_PUBLIC_BASE_PATH' and re.fullmatch(r'/[A-Za-z0-9_/-]*|',value):env[key]=value
   elif parsed.hostname in {'api','127.0.0.1','localhost','api.jzis.org'} and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment:env[key]=value
 labels={k:v for k,v in (raw['Config'].get('Labels') or {}).items() if k=='org.opencontainers.image.revision' and re.fullmatch('[a-fA-F0-9]{7,40}',v)}
 services.append(dict(service=service,container_id=raw['Id'],image_id=raw['Image'],ports=raw['NetworkSettings']['Ports'],public_configuration=env,revision_labels=labels))
probe="""import hashlib,json,os,urllib.request
from pathlib import Path
os.nice(19)
files=['models/db.py','services/materials_vnext_read.py','routers/version.py']
source={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in files}
with urllib.request.urlopen('http://127.0.0.1:8000/v1/version',timeout=15) as response:
 data=response.read(16385)
 if len(data)>16384:raise ValueError('bounded version')
 value=json.loads(data)
 if set(value)-{'site_version','dataset_version','api_version'}:raise ValueError('unexpected version fields')
print(json.dumps(dict(source_files_sha256=source,internal_version=value)))
"""
result=subprocess.run(['docker','exec','-i','sclib-api','python','-B','-'],input=probe,capture_output=True,text=True,timeout=30)
if result.returncode:raise ValueError('container observation failed')
inside=json.loads(result.stdout)
nginx=subprocess.run(['nginx','-T'],capture_output=True,text=True,timeout=15)
if nginx.returncode:raise ValueError('nginx observation failed')
config=nginx.stdout
# Only the pure allowlisted parser is supplied, never writer/DDL/DSNs.
exec(json.load(__import__('sys').stdin)['parser'])
routes=nginx_routes(config)
print(json.dumps(dict(services=services,api=inside,nginx_routes=routes,nginx_configuration_sha256=hashlib.sha256(config.encode()).hexdigest(),vps_free_bytes=free,database_writes=0,credentials_exported=False)))
'''


def public_get(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": "SCLib-APS-readonly-observation/1"}
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.geturl() != url or response.status != 200:
            raise ValueError("public_observation_redirect_or_status")
        data = response.read(16385)
        if len(data) > 16384:
            raise ValueError("public_observation_size")
        value = json.loads(data)
    return dict(
        url=url, status=200, bytes_sha256=hashlib.sha256(data).hexdigest(), value=value
    )


def worker():
    import inspect

    previous = json.loads(
        (ROOT / "state/campaign/canonical-target-observation-current.json").read_text()
    )
    old = json.loads(Path(previous["report_path"]).read_text())
    if digest(old) != previous["report_sha256"]:
        raise ValueError("candidate_observation_changed")
    result = subprocess.run(
        [
            "ssh",
            "-4",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=10",
            "jzis-vps2",
            shlex.join(["python3", "-B", "-c", REMOTE]),
        ],
        input=canonical({"parser": inspect.getsource(nginx_routes)}),
        capture_output=True,
        timeout=100,
    )
    if result.returncode:
        raise ValueError("deployment_observation_failed_no_private_output")
    observed = json.loads(result.stdout)
    version = public_get("https://api.jzis.org/sclib/v1/version")
    health = public_get("https://api.jzis.org/sclib/v1/health")
    api = next(x for x in observed["services"] if x["service"] == "sclib-api")
    bindings = api["ports"].get("8000/tcp") or []
    matching = [
        route
        for route in observed["nginx_routes"]
        if "api.jzis.org" in route["server_names"]
        and route["location"] == "/sclib/"
        and any(
            route["proxy_pass"] == "http://127.0.0.1:" + x["HostPort"] + "/"
            and x["HostIp"] in {"127.0.0.1", "0.0.0.0"}
            for x in bindings
        )
    ]
    import datetime

    value = dict(
        schema="aps-deployment-readonly-observation/1",
        observed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        previous_database_observation=previous,
        **observed,
        public_version=version,
        public_health=health,
        same_candidate_container=old["container_identity"].split()[0]
        == api["container_id"],
        explicit_api_route_to_candidate_observed=bool(matching),
        version_identity_matches=all(
            version["value"].get(k) == observed["api"]["internal_version"].get(k)
            for k in ["site_version", "api_version"]
        ),
        target_designated_for_import=False,
        provider_calls=0,
        source_downloads=0,
        published=False,
    )
    path = (
        ROOT
        / "reports"
        / ("deployment-readonly-observation-" + digest(value) + ".json")
    )
    with path.open("xb") as stream:
        os.chmod(path, 0o600)
        stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode())
    reference = dict(report_path=str(path), report_sha256=digest(value))
    from ingestion.materials_ner.aps_resources import write_state

    write_state(
        ROOT / "state/campaign/deployment-readonly-observation-current.json", reference
    )
    print(
        json.dumps(
            {
                **reference,
                "same_candidate_container": value["same_candidate_container"],
                "explicit_api_route_to_candidate_observed": bool(matching),
                "version_identity_matches": value["version_identity_matches"],
            }
        )
    )


if __name__ == "__main__":
    sys.path.insert(
        0, str(PROJECT / "runtime/materials-aps-ner-software/current/site/ingestion")
    )
    if "--worker" in sys.argv:
        worker()
    else:
        from ingestion.materials_ner.aps_resources import guarded_process

        with (ROOT / "state/campaign/controller.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            log = ROOT / "reports/aps-deployment-readonly-observe-20261206.log"
            receipt = guarded_process(
                ROOT,
                [sys.executable, "-B", str(Path(__file__).resolve()), "--worker"],
                output=log,
            )
            log.with_suffix(".log.resources.json").write_text(
                json.dumps(receipt, indent=2)
            )
            print(json.dumps(receipt))
            raise SystemExit(receipt["exit_code"])
