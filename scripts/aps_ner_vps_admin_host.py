"""Fixed private SSH host transport: read-only preflight or retained backup.

Database credentials exist only in VPS process memory and child environments.
No registration, migration, shell-supplied SQL, HTTP, deletion or public route.
"""

from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile

ROOT = Path("/data/sclib/aps-ner-v1/administration")
LIMIT = 8 * 1024**2
FILES = {
    "aps_ner_vps_admin_worker.py",
    "materials_aps_catalogue_review.py",
    "materials_aps_ner_target.py",
}
STAGE = "request"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_vps_transport_" + reason)


def safe_reason(error):
    reason = str(error)
    return (
        reason
        if re.fullmatch(r"aps_vps_(?:transport|admin)_[a-z0-9_:]{1,160}", reason)
        else None
    )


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


def stream_sha(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            result.update(chunk)
    return result.hexdigest()


def private_directory(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(
        path.resolve(strict=True) == path and path.is_dir(), "private_directory_changed"
    )
    require(
        path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0,
        "private_directory_permissions",
    )
    return path


def prepare_private_root():
    # mkdir(parents=True) applies its mode only to the final component.
    # Create these parents explicitly before creating a per-job child.
    for path in (ROOT, ROOT / "jobs", ROOT / "backups"):
        private_directory(path)


def retain(path, raw):
    if path.exists():
        require(
            path.resolve(strict=True) == path and path.read_bytes() == raw,
            "immutable_file_changed",
        )
        return
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def checked_request(value):
    require(
        set(value)
        == {
            "schema",
            "job_id",
            "mode",
            "bundle",
            "bundle_sha256",
            "plan",
            "plan_sha256",
            "expected_api_container_id",
            "expected_database_container_id",
        },
        "request_shape",
    )
    require(
        value["schema"] == "aps-vps-admin-request/1"
        and value["mode"] in {"preflight", "backup"},
        "readonly_mode_required",
    )
    require(re.fullmatch(r"[0-9a-f]{32}", value["job_id"]), "job_id")
    for field in (
        "bundle_sha256",
        "plan_sha256",
        "expected_api_container_id",
        "expected_database_container_id",
    ):
        require(
            isinstance(value[field], str)
            and re.fullmatch(r"[0-9a-f]{64}", value[field]),
            "pin_required",
        )
    bundle = value["bundle"]
    require(
        set(bundle) == {"schema", "source_git_head", "files"}
        and bundle["schema"] == "aps-vps-admin-bundle/1",
        "bundle_shape",
    )
    require(
        re.fullmatch(r"[0-9a-f]{40}", bundle["source_git_head"])
        and set(bundle["files"]) == FILES,
        "bundle_allowlist",
    )
    require(
        all(
            isinstance(text, str) and len(text.encode()) <= 1024**2
            for text in bundle["files"].values()
        ),
        "bundle_size",
    )
    require(
        digest(bundle) == value["bundle_sha256"]
        and digest(value["plan"]) == value["plan_sha256"],
        "request_bytes_changed",
    )
    return value


def inspect(name, pin):
    item = json.loads(subprocess.check_output(["docker", "inspect", name], timeout=10))[
        0
    ]
    require(
        item["Id"] == pin and item["State"]["Running"] is True,
        "container_identity_changed",
    )
    return item


# Installed as UID 1001's immutable content-addressed private files; /app and
# its environment stay intact. Only the host ever sees the private context.
BOOTSTRAP = r"""
import hashlib,json,os,pathlib,runpy,sys
os.nice(19)
raw=sys.stdin.buffer.read(8*1024**2+1)
if len(raw)>8*1024**2:raise ValueError('bounded private envelope')
envelope=json.loads(raw);bundle=envelope['bundle']
canonical=lambda v:json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
pin=hashlib.sha256(canonical(bundle)).hexdigest()
if pin!=envelope['bundle_sha256']:raise ValueError('bundle changed')
base=pathlib.Path('/tmp')/('sclib-aps-administration-'+str(os.getuid()))
base.mkdir(mode=0o700,exist_ok=True)
if base.resolve()!=base or base.stat().st_uid!=os.getuid() or base.stat().st_mode&0o077:raise ValueError('private root changed')
folder=base/pin;folder.mkdir(mode=0o700,exist_ok=True)
if folder.resolve()!=folder:raise ValueError('private release changed')
for name,text in bundle['files'].items():
 if name not in {'aps_ner_vps_admin_worker.py','materials_aps_catalogue_review.py','materials_aps_ner_target.py'}:raise ValueError('source allowlist')
 path=folder/name;data=text.encode()
 if path.exists():
  if path.resolve()!=path or path.read_bytes()!=data:raise ValueError('immutable source changed')
 else:
  fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o400)
  with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
sys.path.insert(0,str(folder))
import asyncio,aps_ner_vps_admin_worker as worker
try:result=asyncio.run(worker.run(envelope['request']))
except Exception as error:
 import re
 reason=str(error)
 safe=reason if re.fullmatch(r'aps_vps_admin_[a-z0-9_:]{1,160}',reason) else type(error).__name__
 print(json.dumps(dict(public=dict(state='preflight_held',reason=safe),private_backup=None)))
 raise SystemExit(2)
for name,text in bundle['files'].items():
 if (folder/name).read_bytes()!=text.encode():raise ValueError('source changed during preflight')
print(json.dumps(result,ensure_ascii=False))
"""


def api_probe(value, mode):
    inspect("sclib-api", value["expected_api_container_id"])
    request = dict(
        mode=mode,
        plan=value["plan"],
        plan_sha256=value["plan_sha256"],
        target=value["plan"]["observed_target"],
    )
    envelope = dict(
        bundle=value["bundle"], bundle_sha256=value["bundle_sha256"], request=request
    )
    result = subprocess.run(
        ["docker", "exec", "-i", "sclib-api", "python", "-B", "-c", BOOTSTRAP],
        input=canonical(envelope),
        capture_output=True,
        timeout=75,
    )
    require(len(result.stdout) <= LIMIT, "api_preflight_result_size")
    answer = json.loads(result.stdout)
    if result.returncode:
        reason = answer.get("public", {}).get("reason")
        if isinstance(reason, str) and re.fullmatch(
            r"aps_vps_admin_[a-z0-9_:]{1,160}", reason
        ):
            raise ValueError(reason)
        require(False, "api_preflight_failed_private_output_withheld")
    require(set(answer) == {"public", "private_backup"}, "preflight_result_shape")
    inspect("sclib-api", value["expected_api_container_id"])
    return answer


def pg_environment(context, database, job_id):
    require(re.fullmatch(r"[0-9a-f]{32}", job_id), "backup_job_marker")
    ips = {
        net.get("IPAddress") for net in database["NetworkSettings"]["Networks"].values()
    }
    require(
        ips & set(context["resolved_ips"]), "database_endpoint_not_in_pinned_container"
    )
    configured = dict(
        entry.split("=", 1) for entry in database["Config"]["Env"] if "=" in entry
    )
    # A local database-owner backup is kept solely on the VPS. The original
    # API role still supplies the target/schema fingerprint before and after.
    user = configured.get("POSTGRES_USER", context["user"])
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", user), "database_owner_name")
    environment = {
        key: item
        for key, item in os.environ.items()
        if key in {"PATH", "LANG", "HOME", "LC_ALL"}
    }
    environment.update(
        PGUSER=user,
        PGPASSWORD=configured.get("POSTGRES_PASSWORD", ""),
        PGDATABASE=context["database_name"],
        PGHOST="/var/run/postgresql",
        PGPORT=str(context["port"]),
        PGAPPNAME="sclib-aps-admin-" + job_id,
    )
    return environment


def pg_argv(program, *args):
    # Docker inherits these values from its own process environment. A secret
    # is never put in argv, a returned object, a source file or an error log.
    return [
        "docker",
        "exec",
        "-i",
        "-e",
        "PGUSER",
        "-e",
        "PGPASSWORD",
        "-e",
        "PGDATABASE",
        "-e",
        "PGHOST",
        "-e",
        "PGPORT",
        "-e",
        "PGAPPNAME",
        "sclib-postgres",
        "nice",
        "-n",
        "19",
        program,
        *args,
    ]


def owned_client(program, environment, arguments, marker):
    return (
        program in {"pg_dump", "pg_restore"}
        and (b"PGAPPNAME=" + marker.encode()) in environment.split(b"\0")
        and arguments.split(b"\0")[0].rsplit(b"/", 1)[-1] == program.encode()
    )


def terminate_owned_clients(job_id, database_pin):
    inspect("sclib-postgres", database_pin)
    marker = "sclib-aps-admin-" + job_id
    rows = (
        subprocess.check_output(
            ["docker", "top", "sclib-postgres", "-eo", "pid,comm"], timeout=10
        )
        .decode()
        .splitlines()[1:]
    )
    terminated = []
    for row in rows:
        fields = row.split()
        if len(fields) != 2 or fields[1] not in {"pg_dump", "pg_restore"}:
            continue
        pid, program = int(fields[0]), fields[1]
        process = Path("/proc") / str(pid)
        try:
            fd = os.pidfd_open(pid)
            try:
                if owned_client(
                    program,
                    (process / "environ").read_bytes(),
                    (process / "cmdline").read_bytes(),
                    marker,
                ):
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
                    terminated.append(pid)
            finally:
                os.close(fd)
        except (ProcessLookupError, FileNotFoundError):
            continue
    return terminated


def existing_backup(target, now):
    pointer = ROOT / "backups" / ("current-" + digest(target) + ".json")
    if not pointer.exists():
        return None
    require(pointer.resolve(strict=True) == pointer, "backup_pointer_changed")
    value = json.loads(pointer.read_bytes())
    descriptor = value["descriptor"]
    require(
        digest(descriptor) == value["descriptor_sha256"]
        and descriptor["target"] == target,
        "backup_descriptor_changed",
    )
    created = datetime.fromisoformat(descriptor["created_at"])
    require(created.tzinfo is not None and now >= created, "backup_clock_changed")
    if (now - created).total_seconds() > 86400:
        return None
    for path_key, hash_key in (
        ("archive_path", "archive_sha256"),
        ("archive_list_path", "archive_list_sha256"),
    ):
        path = Path(descriptor[path_key])
        require(
            path.is_relative_to(ROOT / "backups")
            and path.resolve(strict=True) == path
            and path.is_file(),
            "retained_backup_path_changed",
        )
        require(
            stream_sha(path) == descriptor[hash_key], "retained_backup_bytes_changed"
        )
    require(descriptor["archive_readable"] is True, "retained_backup_unreadable")
    return descriptor


def remember_backup(descriptor):
    folder = private_directory(ROOT / "backups")
    pointer = folder / ("current-" + digest(descriptor["target"]) + ".json")
    raw = canonical(dict(descriptor=descriptor, descriptor_sha256=digest(descriptor)))
    fd, temporary = tempfile.mkstemp(prefix=".current-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, pointer)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def make_backup(value, before, context):
    database = inspect("sclib-postgres", value["expected_database_container_id"])
    environment = pg_environment(context, database, value["job_id"])
    sql = "SELECT json_build_object('cluster_identifier',system_identifier::text,'database_oid',(SELECT oid::text FROM pg_database WHERE datname=current_database()),'database_name',current_database(),'server_version',current_setting('server_version_num'),'server_port',current_setting('port')::integer) FROM pg_control_system()"
    identity = subprocess.run(
        pg_argv("psql", "--no-password", "-At", "-c", sql),
        env=environment,
        capture_output=True,
        timeout=20,
    )
    require(
        identity.returncode == 0 and len(identity.stdout) <= 16384,
        "backup_database_identity_probe",
    )
    require(
        digest(json.loads(identity.stdout)) == before["backup_binding_sha256"],
        "backup_database_cluster_mismatch",
    )
    cached = existing_backup(before["target"], datetime.now(timezone.utc))
    if cached is not None:
        return dict(
            descriptor=cached,
            descriptor_sha256=digest(cached),
            archive_bytes=Path(cached["archive_path"]).stat().st_size,
            reused_previous_backup=True,
            full_restore_rehearsal=False,
            fresh_preflight=before,
            credentials_exported=False,
        )
    require(
        shutil.disk_usage(ROOT).free
        >= 64 * 1024**3 + 2 * before["database_size_bytes"],
        "backup_free_floor",
    )
    folder = private_directory(ROOT / "backups" / value["job_id"])
    archive, listing = folder / "before.dump", folder / "before.list"
    created = datetime.now(timezone.utc).isoformat()
    for path, command, source in (
        (
            archive,
            pg_argv("pg_dump", "--format=custom", "--compress=0", "--no-password"),
            None,
        ),
        (listing, pg_argv("pg_restore", "--list"), archive),
    ):
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            input_stream = (
                source.open("rb") if source is not None else subprocess.DEVNULL
            )
            try:
                result = subprocess.run(
                    command,
                    env=environment,
                    stdin=input_stream,
                    stdout=stream,
                    stderr=subprocess.PIPE,
                    timeout=3600,
                )
            except BaseException as error:
                stopped = terminate_owned_clients(
                    value["job_id"], value["expected_database_container_id"]
                )
                retain(
                    folder / "interrupted-client.json",
                    canonical(
                        dict(
                            job_id=value["job_id"],
                            error_type=type(error).__name__,
                            terminated_owned_pids=stopped,
                            partial_archive_retained=True,
                        )
                    ),
                )
                raise
            finally:
                if source is not None:
                    input_stream.close()
            stream.flush()
            os.fsync(stream.fileno())
        if result.returncode != 0:
            stopped = terminate_owned_clients(
                value["job_id"], value["expected_database_container_id"]
            )
            retain(
                folder / "interrupted-client.json",
                canonical(
                    dict(
                        job_id=value["job_id"],
                        error_type="NonZeroClientExit",
                        terminated_owned_pids=stopped,
                        partial_archive_retained=True,
                    )
                ),
            )
            require(False, "backup_client_failed_partial_retained")
    require(archive.open("rb").read(5) == b"PGDMP", "backup_custom_format")
    require(0 < listing.stat().st_size <= 16 * 1024**2, "backup_listing_size")
    require(
        b"TABLE" in listing.read_bytes() and b"papers" in listing.read_bytes(),
        "backup_readable_listing",
    )
    inspect("sclib-postgres", value["expected_database_container_id"])
    after = api_probe(value, "preflight")["public"]
    require(
        all(
            before[field] == after[field]
            for field in (
                "target",
                "paper_anchor",
                "existing_rows",
                "backup_binding_sha256",
            )
        ),
        "target_changed_during_backup",
    )
    descriptor = dict(
        schema="aps-catalogue-pg-backup/1",
        target=before["target"],
        created_at=created,
        archive_path=str(archive),
        archive_sha256=stream_sha(archive),
        archive_list_path=str(listing),
        archive_list_sha256=stream_sha(listing),
        archive_readable=True,
    )
    retain(folder / "descriptor.json", canonical(descriptor))
    remember_backup(descriptor)
    return dict(
        descriptor=descriptor,
        descriptor_sha256=digest(descriptor),
        archive_bytes=archive.stat().st_size,
        full_restore_rehearsal=False,
        reused_previous_backup=False,
        post_backup_preflight=after,
        credentials_exported=False,
    )


def main(raw):
    global STAGE
    require(
        os.getuid() == 0 and socket.gethostname().split(".")[0] == "srv1554116",
        "wrong_vps",
    )
    os.nice(19)
    require(len(raw) <= LIMIT, "request_size")
    value = checked_request(json.loads(raw))
    prepare_private_root()
    # Retain a VPS-side lease even if the Mac loses its SSH connection.
    host_lock = (ROOT / "controller.lock").open("a")
    os.chmod(ROOT / "controller.lock", 0o600)
    fcntl.flock(host_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    require(shutil.disk_usage(ROOT).free >= 64 * 1024**3, "vps_free_floor")
    job = private_directory(ROOT / "jobs" / value["job_id"])
    retain(job / "request.json", canonical(value))
    STAGE = "read_only_preflight"
    answer = api_probe(
        value, "backup_context" if value["mode"] == "backup" else "preflight"
    )
    public = dict(
        schema="aps-vps-administration-receipt/1",
        job_id=value["job_id"],
        mode=value["mode"],
        bundle_sha256=value["bundle_sha256"],
        source_git_head=value["bundle"]["source_git_head"],
        preflight=answer["public"],
        database_writes=0,
        credentials_exported=False,
        registration_executed=False,
        migration_executed=False,
        published=False,
    )
    if value["mode"] == "backup":
        STAGE = "retained_database_backup"
        public["backup"] = make_backup(
            value, answer["public"], answer["private_backup"]
        )
    public["receipt_vps_path"] = str(job / "receipt.json")
    retain(job / "receipt.json", canonical(public))
    return public


if __name__ == "__main__":

    def interrupted(signum, frame):
        raise ValueError("aps_vps_transport_backup_interrupted")

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, interrupted)
    try:
        print(json.dumps(main(sys.stdin.buffer.read(LIMIT + 1)), ensure_ascii=False))
    except Exception as error:
        print(
            json.dumps(
                dict(
                    state="vps_administration_held",
                    stage=STAGE,
                    error_type=type(error).__name__,
                    reason=safe_reason(error),
                    database_writes=0,
                    credentials_exported=False,
                )
            )
        )
        raise SystemExit(2)
