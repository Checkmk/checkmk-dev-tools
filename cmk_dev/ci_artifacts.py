#!/usr/bin/env python3

"""Provide information about CI artifacts and make them available locally
Copyright (C) 2024 Checkmk GmbH - License: GNU General Public License v2
This file is part of Checkmk (https://checkmk.com). It is subject to the terms and
conditions defined in the file COPYING, which is part of this source code package.
"""

# pylint: disable=too-many-branches
# pylint: disable=too-many-arguments
# pylint: disable=fixme

import asyncio
import json
import logging
import os
import shutil
import sys
import time
import zipfile
from argparse import ArgumentParser
from argparse import Namespace as Args
from collections.abc import Mapping, MutableMapping, Sequence
from contextlib import suppress
from datetime import datetime
from itertools import chain
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from typing import Any, List, Literal, Set, TypedDict, cast

import requests
from influxdb_client import InfluxDBClient  # type: ignore[attr-defined]
from jenkins import Jenkins
from pydantic import ValidationError
from trickkiste.logging_helper import apply_common_logging_cli_args, setup_logging
from trickkiste.misc import compact_dict, cwd, md5from, split_params

from .jenkins_utils import (
    AugmentedJenkinsClient,
    Build,
    BuildId,
    GenMap,
    Job,
    JobParams,
    JobParamValue,
    JobResult,
    QueueId,
    QueueItem,
    apply_common_jenkins_cli_args,
    extract_credentials,
)
from .utils import Fatal
from .version import __version__

# Todo: warn about missing parameters
# Todo: default to `$REPO/package_download` rather than `out`
# Todo: decent error message when providing wrong path

PathHashes = Mapping[str, str]
shared_build_info: asyncio.Queue[str] = asyncio.Queue(maxsize=1)


class FetchResult(TypedDict):
    result: None | JobResult
    artifacts: list[str]


class UnsuccessfulBuild(Fatal):
    """An awaited build completed with a result other than SUCCESS"""

    def __init__(self, build: Build) -> None:
        super().__init__(f"The build we started has result={build.result} ({build.url})")
        self.result = build.result


MAX_RETRY_ATTEMPTS = 3
MAX_SINGLE_FILE_DOWNLOADS = 10  # max number of single files to be downloaded before using archive.zip + decompression
TEMP_DIR_PREFIX = ".ci-artifacts-"  # prefix of per-invocation temporary directories inside out_dir
# (connect, read) timeout in seconds for requests sent directly via the Jenkins session, which
# unlike the python-jenkins API calls have no timeout otherwise. The read timeout applies to each
# single socket read, not to the whole transfer, so it catches a stalled connection without
# limiting the size of a download.
DOWNLOAD_REQUEST_TIMEOUT = (30, 60)


def parse_args() -> Args:
    """Cool git like multi command argument parser"""
    parser = ArgumentParser(__doc__)

    apply_common_logging_cli_args(parser)
    apply_common_jenkins_cli_args(parser)

    parser.set_defaults(func=lambda *_: parser.print_usage())
    subparsers = parser.add_subparsers(help="available commands", metavar="CMD")

    parser.add_argument("--version", action="version", version=__version__)

    parser_info = subparsers.add_parser(
        "info",
        help="Print build information of the last 100 builds of a job.",
    )
    parser_info.set_defaults(func=_fn_info)
    parser_info.add_argument(
        "--no-simple-logging",
        dest="no_simple_logging",
        action="store_true",
        help="Use colored and linebreaking rich logger over default python logger",
    )
    parser_info.add_argument(
        "job",
        type=lambda a: a.strip(" /"),
        help="Print some useful but informal information about a job",
    )

    def apply_common_args(subparser: ArgumentParser) -> None:
        subparser.add_argument("job", type=str)
        subparser.add_argument(
            "-b",
            "--base-dir",
            default=".",
            type=lambda p: Path(p).expanduser(),
            help="The base directory used to fetch directory/file hashes (see. --dependency-paths)",
        )
        subparser.add_argument(
            "--poll-queue-sleep",
            dest="poll_queue_sleep",
            type=int,
            default=30,
            help="Poll sleep time for queued jobs",
        )
        subparser.add_argument(
            "--poll-sleep",
            dest="poll_sleep",
            type=int,
            default=60,
            help="Poll sleep time for running jobs",
        )
        subparser.add_argument(
            "--influxdb",
            dest="use_influxdb",
            action="store_true",
            help="Search in InfluxDB for matching jobs",
        )
        subparser.add_argument(
            "--no-raise",
            dest="no_raise",
            action="store_true",
            help="Do not raise an Exception in case of errors",
        )
        subparser.add_argument(
            "--no-simple-logging",
            dest="no_simple_logging",
            action="store_true",
            help="Use colored and linebreaking rich logger over default python logger",
        )
        subparser.add_argument(
            "--ignore-build-queue",
            dest="ignore_build_queue",
            action="store_true",
            help="Do not query jenkins build queue for matching job runs",
        )

    def apply_request_args(subparser: ArgumentParser) -> None:
        subparser.add_argument(
            "-p",
            "--params",
            type=split_params,
            action="append",
            help="Job parameters used to check existing builds and to start new jobs with",
        )
        subparser.add_argument(
            "--params-no-check",
            type=split_params,
            action="append",
            help="Parameters used to start new jobs with, but not used to check existing builds",
        )
        subparser.add_argument(
            "-d",
            "--dependency-paths",
            type=str,
            action="append",
            help="Provide list of files/directories git hashes should be compared against a build",
        )
        subparser.add_argument(
            "-t",
            "--time-constraints",
            type=str,
            help=(
                "Provide a string (currently only 'today') which specifies the max age of a"
                " build to be considered valid."
            ),
        )
        subparser.add_argument(
            "-f",
            "--force-new-build",
            action="store_true",
            help="Don't check for existing matching builds, instead start a new build immediately",
        )

    def apply_download_args(subparser: ArgumentParser) -> None:
        subparser.add_argument(
            "-o",
            "--out-dir",
            default="out",
            type=Path,
            help="Directory to put artifacts to - relative to --base-dir if relative",
        )
        subparser.add_argument(
            "--no-remove-others",
            action="store_true",
            help="If set, existing files not part of artifacts won't be deleted",
        )
        subparser.add_argument(
            "--total-download-timeout",
            type=int,
            default=240,
            help="Time in seconds a download for a single file may take before rising a TimeoutError",
        )

    parser_request = subparsers.add_parser(
        "request", help="Request a build or identify an existing one."
    )
    parser_request.set_defaults(func=_fn_request_build)
    apply_common_args(parser_request)
    apply_request_args(parser_request)
    parser_request.add_argument(
        "--passive",
        action="store_true",
        help=(
            "Instead of actually triggering new builds, write out the information needed to"
            " trigger a build instead. To be used inside pipline scripts in order to keep track"
            " of issuer."
        ),
    )

    parser_await_result = subparsers.add_parser(
        "await-result", help="Wait for existing build to finish, don't download."
    )
    parser_await_result.set_defaults(func=_fn_await_and_handle_build, download=False)
    apply_common_args(parser_await_result)
    parser_await_result.add_argument("build_number", type=int, nargs="?")

    parser_download = subparsers.add_parser(
        "download",
        help="Download artifacts of existing build. Wait for the build to finish if necessary.",
    )
    parser_download.set_defaults(func=_fn_await_and_handle_build, download=True)
    apply_common_args(parser_download)
    apply_download_args(parser_download)
    parser_download.add_argument("build_number", type=int, nargs="?")

    parser_fetch = subparsers.add_parser(
        "fetch",
        help="Trigger or identify matching build, wait for it to finish, download artifacts.",
    )
    parser_fetch.set_defaults(func=_fn_fetch, download=True)
    apply_common_args(parser_fetch)
    apply_request_args(parser_fetch)
    apply_download_args(parser_fetch)
    parser_fetch.add_argument(
        "-n",
        "--omit-new-build",
        action="store_true",
        help="Don't issue new builds, even if no matching build could be found",
    )

    parser_validate = subparsers.add_parser(
        "validate", help="Request, identify matching or trigger build and wait for it to finish."
    )
    parser_validate.set_defaults(func=_fn_fetch, download=False, omit_new_build=False)
    apply_common_args(parser_validate)
    apply_request_args(parser_validate)
    apply_download_args(parser_validate)

    return parser.parse_args()


def log() -> logging.Logger:
    """Convenience function retrieves 'our' logger"""
    return logging.getLogger("trickkiste.cmk-dev.cia")


def flatten(params: None | Sequence[JobParams]) -> None | JobParams:
    """Turns a list of job parameter dicts into one"""
    return {key: value for param in params for key, value in param.items()} if params else None


async def _fn_info(args: Args) -> None:
    """Entry point for information about job artifacts"""
    async with AugmentedJenkinsClient(
        **extract_credentials(args.credentials), timeout=args.timeout
    ) as jenkins:
        job_info = await jenkins.raw_job_info(args.job)
        class_name = job_info["_class"]
        if class_name == "com.cloudbees.hudson.plugins.folder.Folder":
            print(f"Folder({job_info['name']}, jobs: {len(cast(list[Any], job_info['jobs']))})")
        elif class_name == "org.jenkinsci.plugins.workflow.job.WorkflowJob":
            job = await Job.model_validate(job_info).expand(jenkins)
            print(job)
            for build_nr, build in job.build_infos.items():
                print(f"  - {build_nr}: {build}")
        else:
            raise Fatal(f"Don't know class type {class_name}")


def git_commit_id(git_dir: Path, path: None | Path | str = None) -> str:
    """Returns the git hash of combination of given paths. First one must be a directory, the
    second one is then considered relative"""
    if not git_dir.is_dir():
        raise Fatal(f"Provided path '{git_dir}', considered a git-checkout-dir is not a directory")

    if path and not (git_dir / path).exists():
        raise Fatal(f"There is no path to '{path}' inside '{git_dir}'")
    with cwd(git_dir):
        return check_output(
            # use the full hash - short hashes cannot be checked out and they are not
            # unique among machines
            ["git", "log", "--pretty=tformat:%H", "-n1"] + ([str(path)] if path else []),
            text=True,
        ).strip("\n")


def extract_path_hashes(parameters: GenMap) -> PathHashes:
    """Returns parameter dict generated from provided job parameters"""
    return {
        key: str(value)
        for key, value in split_params(str(parameters.get("DEPENDENCY_PATH_HASHES") or "")).items()
    }


def download_artifacts(
    client: Jenkins,
    build: Build,
    out_dir: Path,
    total_download_timeout: int = 240,
    no_remove_others: bool = False,
    no_raise: bool = False,
) -> tuple[Sequence[str], Sequence[str]]:
    """Downloads all artifacts listed for given job/build to @out_dir"""
    # pylint: disable=protected-access
    # pylint: disable=too-many-locals

    # https://bugs.launchpad.net/python-jenkins/+bug/1973243
    # https://bugs.launchpad.net/python-jenkins/+bug/2018576

    # Beware! files with same content are mistakenly stored with the same filename.
    #         Also artifact directories are omitted in fingerprint list.
    # see: https://stackoverflow.com/questions/45555108
    # Our workaround: replace fingerprint names with those of the artifacts

    fp_url = f"{build.url}api/json?tree=fingerprint[hash]"
    log().debug("fetch artifact fingerprints from %s", fp_url)

    if not build.artifacts:
        log().info("No artifacts available for this build")
        if no_raise:
            return [], []
        else:
            raise Fatal("Job has no artifacts!")

    fingerprints = client._session.get(fp_url, timeout=DOWNLOAD_REQUEST_TIMEOUT).json()
    # create new fingerprints from artifact names an fingerprint hashes, keeping their order
    artifact_hashes = dict(
        zip(
            sorted(build.artifacts),
            (fprint["hash"] for fprint in fingerprints["fingerprint"]),
        )
    )

    if len(artifact_hashes) != len(build.artifacts):
        log().error(
            "inconsistent values for len(artifact_hashes)=%d != len(build.artifacts)=%d",
            len(artifact_hashes),
            len(build.artifacts),
        )

    if not artifact_hashes:
        raise Fatal(f"no (fingerprinted) artifacts found at {build.url}")

    existing_files = set(
        p.relative_to(out_dir).as_posix()
        for p in out_dir.glob("**/*")
        if p.is_file() and not _is_temporary(p, out_dir)
    )

    skipped_artifacts: List[str] = []
    downloaded_artifacts: List[str] = []
    if len(artifact_hashes) > MAX_SINGLE_FILE_DOWNLOADS:
        out_dir.mkdir(parents=True, exist_ok=True)

        # Several instances might download different builds into the same @out_dir concurrently
        # (e.g. parallel Jenkins stages sharing one workspace). With fixed names those instances
        # would write to the same archive and extraction directory, resulting in corrupted
        # archives and lost artifacts, so keep both unique per invocation.
        with TemporaryDirectory(dir=out_dir, prefix=TEMP_DIR_PREFIX) as tmp_dir:
            archive = _download_compressed_artifacts(
                client=client,
                build=build,
                out_dir=Path(tmp_dir),
                total_download_timeout=total_download_timeout,
            )
            downloaded_artifacts = _decompress_artifacts(artifact=archive, out_dir=out_dir)
    else:
        downloaded_artifacts, skipped_artifacts, existing_files = _download_individual_artifacts(
            client=client,
            build=build,
            existing_files=existing_files,
            artifact_hashes=artifact_hashes,
            out_dir=out_dir,
            total_download_timeout=total_download_timeout,
        )

    if not no_remove_others:
        for path in existing_files - set(downloaded_artifacts) - set(skipped_artifacts):
            log().debug("Remove superfluous file %s", path)
            with suppress(FileNotFoundError):
                (out_dir / path).unlink()
    log().info(
        "%d artifacts available in '%s' (%d skipped, because they were up to date locally)",
        len(downloaded_artifacts) + len(skipped_artifacts),
        out_dir,
        len(skipped_artifacts),
    )

    return downloaded_artifacts, skipped_artifacts


def _is_temporary(path: Path, out_dir: Path) -> bool:
    """Returns True if @path is located inside a temporary download directory, which might
    belong to a concurrently running instance and thus must not be touched"""
    return any(part.startswith(TEMP_DIR_PREFIX) for part in path.relative_to(out_dir).parts)


def _download_compressed_artifacts(
    client: Jenkins,
    build: Build,
    out_dir: Path,
    total_download_timeout: int = 240,
) -> Path:
    """Downloads all artifacts of @build as one compressed archive into @out_dir and returns the
    path of that archive"""
    # https://ci.lan.tribe29.com/job/checkmk/job/master/job/cv/job/test-gerrit-single-k8s/710903/artifact/*zip*/archive.zip
    artifact = "archive.zip"
    artifact_filename = out_dir / artifact

    # ignore the returned value of the function as it would be like "*zip*/archive.zip"
    _download_single_file(
        client=client,
        build=build,
        artifact=f"*zip*/{artifact}",
        artifact_filename=artifact_filename,
        total_download_timeout=total_download_timeout,
    )

    return artifact_filename


def _decompress_artifacts(
    artifact: Path, out_dir: Path, decompressed_folder_name: str = "archive"
) -> List[str]:
    """Extracts the compressed @artifact into @out_dir, keeping files of other builds, and
    returns the paths of all extracted files relative to @out_dir"""
    # the archive is extracted next to itself into a directory unique per invocation, which gets
    # removed afterwards in any case
    with TemporaryDirectory(dir=artifact.parent, prefix=TEMP_DIR_PREFIX) as tmp_dir:
        extraction_dir = Path(tmp_dir)
        with zipfile.ZipFile(artifact, "r") as zip_ref:
            zip_ref.extractall(extraction_dir)

        # don't keep the archive and its extracted content around at the same time
        os.remove(artifact)

        # Jenkins wraps all artifacts into a top level folder always named "archive", which might
        # be missing for archives created differently
        content_dir = extraction_dir / decompressed_folder_name
        if not content_dir.is_dir():
            content_dir = extraction_dir

        decompressed_artifacts = [
            path.relative_to(content_dir).as_posix()
            for path in content_dir.rglob("*")
            if path.is_file()
        ]

        # Move all contents of the decompressed archive up one level
        shutil.copytree(content_dir, out_dir, dirs_exist_ok=True)

    return decompressed_artifacts

def _download_individual_artifacts(
    client: Jenkins,
    build: Build,
    existing_files: Set[str],
    artifact_hashes: Mapping[str, str],
    out_dir: Path,
    total_download_timeout: int = 240,
) -> tuple[List[str], List[str], Set[str]]:
    downloaded_artifacts, skipped_artifacts = [], []

    for artifact in build.artifacts:
        existing_files -= {artifact}
        fp_hash = artifact_hashes[artifact]
        log().debug("handle artifact: %s (md5: %s)", artifact, fp_hash)
        artifact_filename = out_dir / artifact
        local_hash = md5from(artifact_filename)

        if local_hash == fp_hash:
            log().debug("file is already available locally: %s (md5: %s)", artifact, fp_hash)
            skipped_artifacts.append(artifact)
            continue

        if local_hash and local_hash != fp_hash:
            log().debug(
                "update locally existing file %s - hashes differ (%s != %s)",
                artifact,
                local_hash,
                fp_hash,
            )

        downloaded_artifacts.append(
            _download_single_file(
                client=client,
                build=build,
                artifact=artifact,
                artifact_filename=artifact_filename,
                total_download_timeout=total_download_timeout,
            )
        )

    return downloaded_artifacts, skipped_artifacts, existing_files

def _download_single_file(
    client: Jenkins,
    build: Build,
    artifact: str,
    artifact_filename: Path,
    total_download_timeout: int = 240,
) -> str:
    downloaded_artifact: str = ""

    for attempts_left in reversed(range(MAX_RETRY_ATTEMPTS + 1)):
        time_start = time.time()
        try:
            with client._session.get(
                f"{build.url}artifact/{artifact}", stream=True, timeout=DOWNLOAD_REQUEST_TIMEOUT
            ) as reply:
                log().debug("download: %s", artifact)
                reply.raise_for_status()
                artifact_filename.parent.mkdir(parents=True, exist_ok=True)
                current_dl_duration = 0.0
                with open(artifact_filename, "wb") as out_file:
                    for chunk in reply.iter_content(chunk_size=8192):
                        if (
                            current_dl_duration := (time.time() - time_start)
                        ) > total_download_timeout:
                            raise TimeoutError(
                                f"Downloading of {reply.url} took longer than {total_download_timeout}s"
                            )
                        if chunk:  # Filter out keep-alive chunks
                            out_file.write(chunk)
                log().debug(
                    "download: %s - successful (took %.2fs)", artifact, current_dl_duration
                )
                downloaded_artifact = artifact
            break
        except (
            requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            TimeoutError,
        ) as exc:
            if not attempts_left:
                raise
            log().warning(
                "download_artifacts() caught %r (%s retries left)", exc, attempts_left
            )

    return downloaded_artifact

def path_hashes_match(actual: PathHashes, required: PathHashes) -> bool:
    """Returns True if two given path hash mappings are semantically equal, i.e. at least one hash
    is prefix of the other (to handle short hashes, as returned with %h)
    >>> path_hashes_match({}, None)
    True
    >>> path_hashes_match(None, {"a": "abc"})
    False
    >>> path_hashes_match({"a": "abc"}, {"a": "abc"})
    True
    >>> path_hashes_match({"a": "abc"}, {"a": "abcde"})
    True
    """
    if not required:
        return True
    if required and not actual:
        return False
    if required.keys() - actual.keys():
        return False
    return all(
        hash_required.startswith(hash_actual) or hash_actual.startswith(hash_required)
        for key, hash_required in required.items()
        for hash_actual in (actual[key],)
    )


def find_mismatching_parameters(
    first: GenMap, second: GenMap
) -> Sequence[tuple[str, JobParamValue, JobParamValue]]:
    """Returns list of key and mismatching values in mapping @first which also occur in @second"""
    # TODO: find solution for unprovided parameters and default/empty values
    bool_map = {"true": True, "false": False}
    mismatching_parameters = []
    for key in set(first.keys() | second.keys()):
        if first_val := first.get(key, ""):
            second_val = second.get(key, "")

            assert first_val not in [
                "TRUE",
                "FALSE",
                "True",
                "False",
            ], "Only groovy lower case bool 'false' or 'true' allowed"

            # apply bool mapping in most stupid way
            if isinstance(first_val, str):
                first_val = bool_map.get(first_val, first_val)
            if isinstance(second_val, str):
                second_val = bool_map.get(second_val, second_val)

            if first_val != second_val:
                mismatching_parameters.append(
                    (key, cast(JobParamValue, first_val), cast(JobParamValue, second_val))
                )
    return mismatching_parameters


def meets_constraints(
    build: Build,
    params: None | JobParams,
    time_constraints: None | str,
    path_hashes: PathHashes,
    *,
    now: datetime = datetime.now(),
) -> bool:
    """Checks if a set of requirements are met for a given build"""

    # TODO: discuss: should only the last job be taken into account?

    result = True

    # Prune if the build already failed (might still be ongoing)
    if build.result not in {None, "SUCCESS", "RUNNING"}:
        log().debug("build #%s result was: %s", build.number, build.result)
        return False

    if mismatching_parameters := find_mismatching_parameters(params or {}, build.parameters):
        log().debug(
            "build #%s has mismatching parameters: %s", build.number, mismatching_parameters
        )
        result = False

    expected_path_hashes = extract_path_hashes(build.parameters)

    if expected_path_hashes and not path_hashes:
        log().warning(
            "strange: build #%s has expected path hashes set but we don't care?", build.number
        )

    if build.completed:
        if expected_path_hashes and not build.path_hashes:
            log().warning(
                "strange: build #%s has expected path hashes but didn't store the actual ones!",
                build.number,
            )

        if bool(path_hashes) != bool(build.path_hashes):
            log().warning(
                "strange: build #%s %s",
                build.number,
                (
                    "provides path hashes but we ignore them"
                    if not path_hashes
                    else "does not provide path hashes but we want to check them"
                ),
            )

        if not path_hashes_match(build.path_hashes, path_hashes):
            log().debug(
                "build #%s has mismatching path hashes: %s != %s",
                build.number,
                json.dumps(build.path_hashes),
                json.dumps(path_hashes),
            )
            result = False
    elif not path_hashes_match(expected_path_hashes, path_hashes):
        log().debug(
            "build #%s has been started with mismatching expected path hashes: %s != %s",
            build.number,
            json.dumps(expected_path_hashes),
            json.dumps(path_hashes),
        )
        result = False

    if time_constraints is None:
        pass

    elif time_constraints == "today":
        if datetime.fromtimestamp(build.timestamp).date() != datetime.now().date():
            log().debug(
                "build #%s does not meet time constraints: %s != %s",
                build.number,
                datetime.fromtimestamp(build.timestamp).date(),
                now.date(),
            )
            if result:
                log().warning(
                    "build #%s seems to have no relevant changes, but is invalidated by time"
                    " constraint only! You might want to check build conditions.",
                    build.number,
                )
            result = False
    else:
        raise Fatal(f"Don't understand time constraint specifier {time_constraints!r}")

    return result


async def build_id_from_queue_item(
    client: AugmentedJenkinsClient,
    queue_id: QueueId,
    next_check_sleep: int = 30,
    queue_item: QueueItem | None = None,
) -> BuildId:
    """Waits for queue item with given @queue_id to be scheduled and returns Build instance"""
    if queue_item is None:
        queue_item = await client.queue_item(queue_id, depth=1)

    log().info(
        "waiting for queue item %s to be scheduled (%s%s)",
        queue_id,
        queue_item.task.url,
        f"queue/item/{queue_item.id}/",
    )

    while True:
        queue_item = await client.queue_item(queue_id, depth=1)
        if queue_item.executable:
            return queue_item.executable.number
        log().debug("still waiting in queue, because %s", queue_item.why)
        await asyncio.sleep(next_check_sleep)


def job_url_from_queue_item(queue_item: QueueItem) -> None | str:
    """Fiddles the (relative) job URL out of a queue item if present
    >>> base = {"type": "Queue", "id": 42, "blocked": False, "buildable": False, "inQueueSince": 0,
    ...         "stuck": False}
    >>> job_url_from_queue_item(QueueItem(**base,
    ...     task={"type": "egal"}))
    >>> job_url_from_queue_item(QueueItem(**base,
    ...     task={"type": "egal", "url": "job/nested/job/project/job/do-it-all/1/"}))
    'job/nested/job/project/job/do-it-all/'
    >>> job_url_from_queue_item(QueueItem(**base,
    ...     task={"type": "egal", "url": "https://my.ci.com/job/nested/job/project/job/do-it-all/"}))
    'job/nested/job/project/job/do-it-all/'
    >>> job_url_from_queue_item(QueueItem(**base,
    ...     task={"type": "egal"},
    ...     executable={"type": "egal", "number": 1,
    ...                 "url": "https://my.ci.com/job/nested/job/project/job/do-it-all/1/"}))
    'job/nested/job/project/job/do-it-all/'
    """
    # executable can be None and executable.url is always a build url - strip it off the build number
    if queue_item.executable and (job_url := f"{queue_item.executable.url.rsplit('/', 2)[0]}/"):
        return job_url[job_url.find("/job/") + 1 :]
    # task.url can be None, too, unfortunately
    if queue_item.task.url is None:
        return None
    if queue_item.task.url.startswith("http"):
        # if url is absolute, it's a job url
        return queue_item.task.url[queue_item.task.url.find("/job/") + 1 :]
    # otherwise it's a relative path to a build url - make it absolute and strip off the build number
    return f"{queue_item.task.url.rsplit('/', 2)[0]}/"


async def find_matching_queue_item(
    jenkins_client: AugmentedJenkinsClient,
    job: Job,
    params: None | JobParams,
    path_hashes: PathHashes,
    next_check_sleep: int = 30,
) -> None | BuildId:
    """Looks for a queued build matching job and parameters and returns the QueueId"""
    log().debug("Checking queued items with the Jenkins API")

    for queue_item in await jenkins_client.queue_info():
        # In order to compare with `job.url` we would have to inject the jenkins base URL
        # Instead we can also strip it off from `job.url` and compare relative URLs instead
        # Instead of "https://ci.com/job/name/42/" == "https://ci.com/job/name/42/" we compare
        # "job/name/42/" == "job/name/42/" here
        if job.url[job.url.find("/job/") + 1 :] != job_url_from_queue_item(queue_item):
            continue

        if job.url != queue_item.task.url:
            log().debug("(ignore me) queue item would have been skipped before bugfix")

        mismatching_parameters = find_mismatching_parameters(
            params or {},
            queue_item.parameters,
        )
        if mismatching_parameters:
            log().debug(
                "queue item %s has mismatching parameters: %s",
                queue_item.id,
                mismatching_parameters,
            )
            continue

        expected_path_hashes = extract_path_hashes(queue_item.parameters)

        if expected_path_hashes and not path_hashes:
            log().warning(
                "strange: queued item %s has expected path hashes set but we don't care?",
                queue_item.id,
            )

        if not path_hashes_match(expected_path_hashes, path_hashes):
            log().debug(
                "queued item %s has mismatching expected path hashes: %s != %s",
                queue_item.id,
                expected_path_hashes,
                path_hashes,
            )
            continue
        return await build_id_from_queue_item(
            client=jenkins_client,
            queue_id=queue_item.id,
            next_check_sleep=next_check_sleep,
            queue_item=queue_item,
        )

    log().debug("Found no matching queued item")

    return None


def compose_path_hashes(base_dir: Path, dependency_paths: Sequence[str]) -> PathHashes:
    """Returns local git hashes for each element in @dependency_paths"""
    return {
        path: git_commit_id(base_dir, path)
        for composite_paths in (dependency_paths or [])
        if composite_paths
        for path in composite_paths.split(",")
        if path
    }


def compose_out_dir(base_dir: Path, out_dir: Path) -> Path:
    """Returns out-dir from combined @base_dir and @out_dir. Raises if exists and is no dir."""
    out_dir = base_dir / (out_dir or "")
    if out_dir.exists() and not out_dir.is_dir():
        raise Fatal(f"Output directory path '{out_dir}' exists but is not a directory!")
    return out_dir


async def _fn_request_build(args: Args) -> None:
    """Entry point for a build request
    If none of the existing builds match the conditions a new build will be
    issued.
    This can get complicated since we don't know the outcome of unfinished or
    queued elements yet (result and dependency path hashes).
    """
    async with AugmentedJenkinsClient(
        **extract_credentials(args.credentials), timeout=args.timeout
    ) as jenkins_client:
        if not (job := await jenkins_client.job_info(args.job)).type == "WorkflowJob":
            raise Fatal(f"{args.job} is not a WorkflowJob")
        # In case we force a new build anyway we don't have to look for an existing one
        if matching_build := (
            None
            if args.force_new_build
            else await identify_matching_build(
                job,
                jenkins_client=jenkins_client,
                params=flatten(args.params),
                path_hashes=compose_path_hashes(args.base_dir, args.dependency_paths),
                time_constraints=args.time_constraints,
                next_check_sleep=args.poll_queue_sleep,
                ignore_build_queue=args.ignore_build_queue,
                args=args,
            )
        ):
            print(
                json.dumps(
                    {
                        "existing": {
                            "path": job.path,
                            "number": matching_build.number,
                            "url": matching_build.url,
                            "result": matching_build.result,
                            "new_build": False,
                            # "parameters": matching_build.parameters,
                            # "path_hashes": matching_build.path_hashes,
                        }
                    }
                )
            )
            return

        new_build_params = compose_build_params(
            params=flatten(args.params),
            params_no_check=flatten(args.params_no_check),
            path_hashes=compose_path_hashes(args.base_dir, args.dependency_paths),
        )
        if args.passive:
            print(
                json.dumps(
                    {
                        "new_build": {
                            "path": job.path,
                            "params": new_build_params,
                        }
                    }
                )
            )
        else:
            new_build = await trigger_build(
                jenkins_client=jenkins_client,
                job=job,
                params=new_build_params,
                next_check_sleep=args.poll_queue_sleep,
            )
            print(
                json.dumps(
                    {
                        "triggered_build": {
                            "path": job.path,
                            "number": new_build.number,
                            "url": new_build.url,
                            "params": new_build_params,
                        }
                    }
                )
            )


async def _fn_await_and_handle_build(args: Args) -> None:
    """Entry point for artifacts download only"""
    out_dir = args.base_dir / (getattr(args, "out_dir", "") or "")
    if out_dir.exists() and not out_dir.is_dir():
        raise Fatal(f"Output directory path '{out_dir}' exists but is not a directory!")

    split_job_arg = args.job.split(":")
    job_name = split_job_arg[0]
    job_number = int(split_job_arg[1]) if len(split_job_arg) > 1 else args.build_number

    if len(split_job_arg) > 1 and args.build_number:
        raise Fatal("Provide only one of separate build number or composite build name")

    if not job_number:
        raise Fatal("No build number provided. Use `<job-name>:<number>`.")

    async with AugmentedJenkinsClient(
        **extract_credentials(args.credentials), timeout=args.timeout
    ) as jenkins_client:
        completed_build = await await_build(
            job_name,
            job_number,
            jenkins_client=jenkins_client,
            check_result=True,
            path_hashes=None,
            allow_to_cancel=False,
            next_check_sleep=args.poll_sleep,
            no_raise=args.no_raise,
            download=args.download,
        )
        print(
            json.dumps(
                {
                    "result": completed_build.result,
                    "artifacts": (
                        list(
                            chain(
                                *download_artifacts(
                                    jenkins_client.client,
                                    completed_build,
                                    out_dir,
                                    args.total_download_timeout,
                                    args.no_remove_others,
                                    args.no_raise,
                                )
                            )
                        )
                        if args.download
                        else None
                    ),
                }
            )
        )


def query_matching_builds(
    influx_client: InfluxDBClient,
    bucket: str,
    project_path: str,
    fields: List[str],
    time_range: str = "start: -3h",
    org: str = "jenkins",
) -> List[Mapping[str, Any]]:
    """Query InfluxDB for builds with fields of interest"""
    fields_of_interest = " or ".join(f'''r["_field"] == "{this_field}"''' for this_field in fields)
    # someone with better understanding of Flux might fix and optimize this query
    query = f"""from(bucket: "{bucket}")
      |> range({time_range})
      |> filter(fn: (r) => {fields_of_interest})
      |> filter(fn: (r) => r["project_path"] == "{project_path}")
      |> filter(fn: (r) => r["_measurement"] == "custom_jenkins_job_params")
      |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
    """

    this_data: List[Mapping[str, Any]] = []
    keys_to_skip = (
        # do not add non JSON processable datetime objects
        "_time",
        "_stop",
        "_start",
        # do not add common meta data infos
        "instance",
        "table",
        "result",
        # do not add name of measurement
        "_measurement",
    )

    try:
        query_api = influx_client.query_api()
        response = query_api.query(query, org=org)

        for record in response[0].records:
            row_dict = {}

            # Always add time column
            row_dict["time"] = record.get_time().isoformat()  # type: ignore[no-untyped-call]

            # Add values for each field
            for key, value in record.values.items():
                if key not in keys_to_skip:
                    row_dict[key] = value

            this_data.append(row_dict)

        return this_data
    except Exception as e:
        log().error(f"Error querying InfluxDB: {e}")
        return []


async def fetch_artifacts(
    job: str,
    params: None | JobParams = None,
    *,
    out_dir: Path = Path("out"),
    base_dir: Path = Path("."),
    params_no_check: None | JobParams = None,
    dependency_paths: None | Sequence[str] = None,
    time_constraints: None | str = None,
    force_new_build: bool = False,
    omit_new_build: bool = False,
    download: bool = True,
    no_remove_others: bool = False,
    no_raise: bool = False,
    poll_queue_sleep: int = 30,
    poll_sleep: int = 60,
    timeout: int = 120,
    total_download_timeout: int = 240,
    credentials: None | Mapping[str, str] = None,
    credentials_file: str = "~/.config/jenkins_jobs/jenkins_jobs.ini",
) -> FetchResult:
    """Find or trigger a matching build, wait for it, download artifacts, return result dict."""
    resolved_out_dir = compose_out_dir(base_dir, out_dir)
    path_hashes = compose_path_hashes(base_dir, dependency_paths or [])
    async with AugmentedJenkinsClient(
        **extract_credentials(credentials, credentials_file=credentials_file), timeout=timeout
    ) as jenkins_client:
        if not (job_info := await jenkins_client.job_info(job)).type == "WorkflowJob":
            raise Fatal(f"{job} is not a WorkflowJob")
        matching_build = (
            None
            if force_new_build
            else await identify_matching_build(
                job_info,
                jenkins_client=jenkins_client,
                params=params,
                path_hashes=path_hashes,
                time_constraints=time_constraints,
                next_check_sleep=poll_queue_sleep,
            )
        )
        if omit_new_build and not matching_build:
            raise Fatal(
                f"No matching build found for job '{job_info.name}' but new builds are omitted."
            )
        build_candidate = matching_build or await trigger_build(
            jenkins_client=jenkins_client,
            job=job_info,
            params=compose_build_params(
                params=params,
                params_no_check=params_no_check,
                path_hashes=path_hashes,
            ),
            next_check_sleep=poll_queue_sleep,
        )
        for key, value in build_candidate.__dict__.items():
            log().debug("  %s: %s", key, value)
        completed_build = await await_build(
            job_info.path,
            build_candidate.number,
            jenkins_client=jenkins_client,
            check_result=True,
            path_hashes=path_hashes,
            next_check_sleep=poll_sleep,
            no_raise=no_raise,
            download=download,
        )
        downloaded_artifacts = (
            list(
                chain(
                    *download_artifacts(
                        jenkins_client.client,
                        completed_build,
                        resolved_out_dir,
                        total_download_timeout,
                        no_remove_others,
                        no_raise,
                    )
                )
            )
            if download
            else []
        )
        return {"result": completed_build.result, "artifacts": downloaded_artifacts}


async def _fn_fetch(args: Args) -> None:
    """Entry point for fetching (request and download combined) artifacts"""
    print(
        json.dumps(
            await fetch_artifacts(
                job=args.job,
                params=flatten(args.params),
                out_dir=args.out_dir,
                base_dir=args.base_dir,
                params_no_check=flatten(args.params_no_check),
                dependency_paths=args.dependency_paths,
                time_constraints=args.time_constraints,
                force_new_build=args.force_new_build,
                omit_new_build=args.omit_new_build,
                download=args.download,
                no_remove_others=args.no_remove_others,
                no_raise=args.no_raise,
                poll_queue_sleep=args.poll_queue_sleep,
                poll_sleep=args.poll_sleep,
                timeout=args.timeout,
                total_download_timeout=args.total_download_timeout,
                credentials=args.credentials,
            )
        )
    )


async def identify_matching_build(
    job: Job,
    *,
    jenkins_client: AugmentedJenkinsClient,
    params: None | JobParams,
    path_hashes: PathHashes,
    time_constraints: None | str,
    next_check_sleep: int = 30,
    ignore_build_queue: bool = False,
    args: None | Args = None,
) -> None | Build:
    """Find an existing build (finished, still running or queued) which matches our
    requirements specified by @job_full_path matching @params and
    @time_constraints.
    """
    # pylint: disable=too-many-locals
    if isinstance(args, Args) and args.use_influxdb:
        log().info("Start finding matching builds in InfluxDB")
        influxdb_config = extract_credentials(
            credentials=args.credentials, config_section="influxdb"
        )

        this_org = "jenkins"
        this_port = f":{influxdb_config.get('port')}" if "port" in influxdb_config else ""
        influx_client = InfluxDBClient(
            url=f"{influxdb_config['url']}{this_port}",
            token=influxdb_config["password"],
            org=this_org,
        )

        # query the fields matching the given parameter
        fields = list(args.params[0].keys())
        # additionally query the job result and number
        fields += ["build_result", "build_number"]

        matching_builds = query_matching_builds(
            influx_client=influx_client,
            bucket="job_bucket",
            project_path=args.job,
            fields=fields,
            time_range=f"start: {datetime.now().strftime('%Y-%m-%d')}T00:00:00Z, stop: now()"
            if time_constraints == "today"
            else "start: 0, stop: now()",
            org=this_org,
        )

        build: Build
        builds: MutableMapping[int, Build] = {}
        # iterate over the results in latest to oldest order
        # to return the latest build instead of the first match
        # to take rebuilds and reruns into account
        for this_build in reversed(matching_builds):
            # if a job with this build number exists already, update it in the dict
            # be prepared for timestamps with or without milliseconds
            try:
                this_timestamp = int(
                    datetime.strptime(
                        this_build["time"].split("+")[0], "%Y-%m-%dT%H:%M:%S.%f"
                    ).timestamp()
                    * 1000
                )
            except ValueError as e:
                if "does not match format" in str(e):
                    this_timestamp = int(
                        datetime.strptime(
                            this_build["time"].split("+")[0], "%Y-%m-%dT%H:%M:%S"
                        ).timestamp()
                        * 1000
                    )
                else:
                    this_timestamp = 0
            this_duration = 0
            build_result: JobResult = this_build.get("build_result", "FAILURE")
            build_number: int = this_build.get("build_number", 0)
            this_result: JobResult | None = build_result if isinstance(build_result, str) else None
            build_parameters: Mapping[str, str | bool] = {
                k: v if v is not None else ""
                for k, v in this_build.items()
                if isinstance(k, str) and k.isupper()
            }

            if existing_job := builds.get(build_number):
                # existing timestamp is stored in seconds already
                this_duration = abs(existing_job.timestamp * 1000 - this_timestamp)
                # update timestamp to earlier timestamp, as this is the real start timestamp of the job
                this_timestamp = min(this_timestamp, existing_job.timestamp) * 1000
                # do not overwrite an existing build result with an earlier (running) result
                if this_result == "RUNNING":
                    this_result = existing_job.result
                    build_parameters = existing_job.parameters

            try:
                # reconstruct a Build object as good as possible
                builds[build_number] = Build(
                    type="WorkflowJob",
                    url=f"{jenkins_client.client.server}/job/{'/job/'.join(p for p in this_build['project_path'].split('/'))}/{build_number}",
                    number=build_number,
                    timestamp=this_timestamp,
                    duration=this_duration,
                    result=this_result,
                    path_hashes={},
                    artifacts=[],
                    causes=[],
                    inProgress=True if build_result == "RUNNING" else False,
                    parameters=build_parameters,
                )
            except ValidationError as e:
                # skip processing the current build but log this
                # if this would be the matching build it will be unnecessarily retriggered, but the calling job does not fail
                log().warning(
                    "identify_matching_build() skipping build_number %s due to caught %r", build_number, e.errors()
                )

        log().info(
            f"Got {len(matching_builds)} InfluxDB job history entries of today, generated {len(builds)} builds to check"
        )

        log().info("Check for matching existing builds")
        # ugly code duplication incomming, rework this to a dedicated function
        for build in list(builds.values()):
            if meets_constraints(build, params, time_constraints, path_hashes):
                log().info("found matching (may finished) build: %s (%s)", build.number, build.url)
                return build
        log().info("No matching builds found in the InfluxDB")

        log().info("Check for matching queue items via Jenkins API")
        if not ignore_build_queue:
            if matching_item := await find_matching_queue_item(
                jenkins_client=jenkins_client,
                job=job,
                params=params,
                path_hashes=path_hashes,
                next_check_sleep=next_check_sleep,
            ):
                log().info("Found matching queued item %s", matching_item)
                return await jenkins_client.build_info(job.path, matching_item)
        log().info("No matching queue items found via Jenkins API")

        # exit here with no matching result if
        # - the InfluxDB connection was a success
        # - and some data was found by the query
        # otherwise fall back to the old Jenkins job history crawling
        if influx_client.health().status == "pass" and matching_builds:
            log().info("Return None and schedule a new build")
            return None

    log().info("Start finding matching build via Jenkins API")
    # fetch a job's build history first
    await job.expand(jenkins_client)

    log().info("Check for matching existing builds")
    # Look for finished builds
    for build in filter(lambda b: b.completed, job.build_infos.values()):
        if meets_constraints(build, params, time_constraints, path_hashes):
            log().info("found matching finished build: %s (%s)", build.number, build.url)
            return build
    log().info("No matching builds found via the Jenkins API")

    log().info("Check for matching non finished builds")
    # Look for still unfinished builds
    for build in filter(lambda b: not b.completed, job.build_infos.values()):
        if meets_constraints(build, params, time_constraints, path_hashes):
            log().info("found matching unfinished build: %s (%s)", build.number, build.url)
            return build
    log().info("No matching non finished builds found via the Jenkins API")

    log().info("Check for matching queue items via Jenkins API")
    if not ignore_build_queue:
        if matching_item := await find_matching_queue_item(
            jenkins_client=jenkins_client,
            job=job,
            params=params,
            path_hashes=path_hashes,
            next_check_sleep=next_check_sleep,
        ):
            log().info("Found matching queued item %s", matching_item)
            return await jenkins_client.build_info(job.path, matching_item)
    log().info("No matching queue items found via Jenkins API")

    log().info("Return None and schedule a new build")
    return None


def convert_params(params: JobParams) -> JobParams:
    """convert params to use real boolean True/False instead of 'true'/'false'"""
    bool_map = {"true": True, "false": False}
    converted_params: JobParams = {}
    for key, val in params.items():
        # apply bool mapping in most stupid way
        if isinstance(val, str):
            converted_params[key] = bool_map.get(val, val)
        else:
            converted_params[key] = val

    return converted_params


def compose_build_params(
    params: None | JobParams,
    params_no_check: None | JobParams,
    path_hashes: PathHashes,
) -> JobParams:
    """Convenience function combining job parameters"""
    return {
        **(convert_params(params=params or {})),
        **(convert_params(params=params_no_check or {})),
        **(
            {
                "DEPENDENCY_PATH_HASHES": ",".join(
                    f"{key}={value}" for key, value in path_hashes.items()
                )
            }
            if path_hashes
            else {}
        ),
    }


async def trigger_build(
    jenkins_client: AugmentedJenkinsClient,
    job: Job,
    params: JobParams,
    next_check_sleep: int = 30,
) -> Build:
    """Convenience function triggering a build with given @params and waiting for build number"""
    log().info("start new build for %s", job.path)
    log().info("  params=%s", compact_dict(params))

    return await jenkins_client.build_info(
        job.path,
        await build_id_from_queue_item(
            client=jenkins_client,
            queue_id=jenkins_client.client.build_job(job.path, parameters=params),
            next_check_sleep=next_check_sleep,
        ),
    )


async def await_build(
    job_full_path: str,
    build_number: int,
    *,
    jenkins_client: AugmentedJenkinsClient,
    check_result: bool,
    path_hashes: None | PathHashes,
    allow_to_cancel: bool = True,
    next_check_sleep: int = 60,
    no_raise: bool = False,
    download: bool = False,
) -> Build:
    """Awaits a Jenkins job build specified by @job_full_path and @build_number and returns the
    awaited Build object. Unexpected build failures or non-matching path hashes will be raised on.
    """
    current_build_info = await jenkins_client.build_info(job_full_path, build_number)
    if not current_build_info.completed:
        log().info("build #%s still in progress (%s)", build_number, current_build_info.url)
        if allow_to_cancel:
            await shared_build_info.put(json.dumps({"path": job_full_path, "number": build_number}))
        while True:
            if not current_build_info.completed:
                log().debug("build %s in progress", build_number)
                await asyncio.sleep(next_check_sleep)
                current_build_info = await jenkins_client.build_info(job_full_path, build_number)
                continue
            break

        log().info("build finished with result=%s", current_build_info.result)

    if all([check_result, current_build_info.result != "SUCCESS", not download]):
        raise UnsuccessfulBuild(current_build_info)

    if path_hashes and not path_hashes_match(current_build_info.path_hashes, path_hashes):
        raise Fatal(
            f"most recent build #{current_build_info.number} has mismatching path hashes: "
            f"{current_build_info.path_hashes} != {path_hashes}"
        )

    return current_build_info


async def stop_build(args: Args, ongoing_build_info: Mapping[str, str | int]) -> None:
    """Convenience function stopping a running or queued build"""
    job_name = ongoing_build_info["path"]
    job_number = ongoing_build_info["number"]
    assert isinstance(job_name, str)
    assert isinstance(job_number, int)

    log().info("stop build %d of %s", job_number, job_name)

    async with AugmentedJenkinsClient(
        **extract_credentials(args.credentials), timeout=args.timeout
    ) as jenkins_client:
        jenkins_client.client.stop_build(name=job_name, number=job_number)


def query_yes_no(
    question: str = "Continue?", default: None | Literal["yes", "y", "ye", "no", "n"] = "no"
) -> bool:
    """Ask a yes/no question via raw_input() and return their answer."""
    valid = {"yes": True, "y": True, "ye": True, "no": False, "n": False}
    if default is None:
        prompt = " [y/n] "
    elif default == "yes":
        prompt = " [Y/n] "
    elif default == "no":
        prompt = " [y/N] "
    else:
        raise ValueError(f"invalid default answer: '{default}'")

    while True:
        sys.stdout.write(question + prompt)
        choice = input().lower()
        if default is not None and choice == "":
            return valid[default]
        if choice in valid:
            return valid[choice]
        sys.stdout.write("Please respond with 'yes' or 'no' (or 'y' or 'n').\n")


def main() -> None:
    """Entry point for everything else"""
    try:
        args = parse_args()

        if args.no_simple_logging:
            # for some reasons terminal type and properties are not recognized correctly by rich,
            # so 'temporarily' we force width and color
            if "CI" in os.environ:
                os.environ.setdefault("FORCE_COLOR", "true")
                os.environ.setdefault("COLUMNS", "200")

            setup_logging(
                logger=log(),
                level=args.log_level,
                show_name=False,
                show_funcname=False,
            )
        else:
            logging.basicConfig(
                format="[%(asctime)s] [%(levelname)-8s] [%(funcName)-5s:%(lineno)4s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
                level=logging.DEBUG if args.log_level == "ALL_DEBUG" else logging.INFO,
            )
            # trickkiste supports level=ALL_DEBUG which sets all loggers to DEBUG,
            # let's not brake this.
            logging.getLogger("trickkiste").setLevel(args.log_level.split("_")[-1])

        log().debug("Parsed args: %s", ", ".join(f"{k}={v}" for k, v in args.__dict__.items()))
        log().debug(
            "checkmk-dev-tools version: %s from %s", __version__, Path(__file__).parent
        )
        if asyncio.iscoroutinefunction(args.func):
            asyncio.run(args.func(args))
        else:
            args.func(args)

    except KeyboardInterrupt:
        if not shared_build_info.empty():
            if query_yes_no(question="Cancel ongoing build?"):
                ongoing_build_info = json.loads(shared_build_info.get_nowait())
                asyncio.run(stop_build(args=args, ongoing_build_info=ongoing_build_info))
                log().debug("Stopping ongoing job")
    except Fatal as exc:
        log().error("Fatal exception: %s", exc)
        # always return a valid JSON to the caller
        response: dict[str, None | str] = {"err": f"Fatal exception: {exc}"}
        if isinstance(exc, UnsuccessfulBuild):
            # lets the caller tell FAILURE, UNSTABLE and ABORTED apart
            response["result"] = exc.result
        print(json.dumps(response))
        if not args.no_raise:
            raise SystemExit(-1) from exc


if __name__ == "__main__":
    main()
