#!/usr/bin/env python3

import json
import os
from collections.abc import Iterator
from pathlib import Path
from subprocess import check_output
from types import TracebackType
from typing import Any, Dict, Generator, List, cast
from unittest import mock

import pytest
import requests
from jenkins import Jenkins

from cmk_dev import ci_artifacts
from cmk_dev.ci_artifacts import _download_single_file
from cmk_dev.jenkins_utils import Build, extract_credentials, filter_by_prefix

CI_ARTIFACTS_COMMAND = "ci-artifacts"
LOG_COMMAND = ["--log-level", "debug"]
VALIDATION_JOB = "python-packages/checkmk_dev_tools/cv/test-job-checkmk-dev-tools"


def current_commit(path: Path = Path(".")) -> str:
    return check_output(["git", "rev-parse", "HEAD"], text=True).strip("\n")


def jenkins_config_file_exists(path: Path = Path(".config/jenkins_jobs/jenkins_jobs.ini")) -> bool:
    return (Path.home() / path).exists()


def build_base_command(subcommand: str, with_influxdb: bool = False) -> List[str]:
    command = [CI_ARTIFACTS_COMMAND] + LOG_COMMAND
    if not jenkins_config_file_exists():
        command.extend(
            [
                "--credentials",
                f"url_env=JENKINS_URL,username_env=JENKINS_USERNAME,password_env=JENKINS_PASSWORD{',influxdb_url_env=INFLUX_URL,influxdb_password_env=INFLUXDB_READ_TOKEN' if with_influxdb else ''}",
            ]
        )
    command.append(subcommand)
    command.append(VALIDATION_JOB)
    command.append(
        f"--params=CUSTOM_GIT_REF={current_commit()},CIPARAM_BISECT_COMMENT={subcommand}"
    )
    if with_influxdb:
        command.append("--influxdb")

    return command


def parse_response(command: List[str]) -> Dict[str, Any]:
    command_output = check_output(command, text=True)
    response = json.loads(command_output.strip("\n"))
    assert isinstance(response, dict)
    return response


def test_filter_by_prefix() -> None:
    single_entry_dict = {
        "username": "jenkinsUser",
        "password": "jenkinsPassword",
        "url": "jenkins.url",
    }
    assert (
        filter_by_prefix(
            dictionary=single_entry_dict, unallowed_prefixes=["asdf_", "qwertz_"], strip_prefix=""
        )
        == single_entry_dict
    )

    other_prefix = "influxdb"
    other_entry_dict = {
        "password": "anotherPassword",
        "url": "http://build-vm",
        "port": "8086",
    }
    multi_entry_dict = {
        **single_entry_dict,
        **({f"{other_prefix}_{key}": value for key, value in other_entry_dict.items()}),
    }
    assert (
        filter_by_prefix(
            dictionary=multi_entry_dict, unallowed_prefixes=[f"{other_prefix}_"], strip_prefix=""
        )
        == single_entry_dict
    )

    # special test
    # The config section of Jenkins has no prefix like "jenkins_" at their keys like "user", "password", ...
    # as these entries are known they are added as unallowed prefixes, in the end they match by 100%
    assert (
        filter_by_prefix(
            dictionary=multi_entry_dict,
            unallowed_prefixes=[f"{x}" for x in single_entry_dict.keys()],
            strip_prefix=f"{other_prefix}_",
        )
        == other_entry_dict
    )


def test_extract_credentials_from_file() -> None:
    jenkins_jobs_file = Path(__file__).parent.resolve() / "jenkins_jobs.ini"
    assert jenkins_jobs_file.exists()

    jenkins_creds = {
        "username": "lord.ci",
        "password": "magicPasswordHere",
        "url": "https://ci.lan.tribe29.com",
    }
    influxdb_testing_creds = {
        "password": "anotherPassword",
        "url": "http://build-vm",
        "port": "8086",
    }
    influxdb_creds = {
        "password": "yetAnotherSecret",
        "url": "https://ci-influx.lan.checkmk.net",
    }

    assert extract_credentials(credentials_file=str(jenkins_jobs_file)) == jenkins_creds
    assert (
        extract_credentials(
            credentials_file=str(jenkins_jobs_file), config_section="influxdb_testing"
        )
        == influxdb_testing_creds
    )
    assert (
        extract_credentials(credentials_file=str(jenkins_jobs_file), config_section="influxdb")
        == influxdb_creds
    )


@pytest.fixture(scope="function")
def mock_settings_env_vars(scope: str = "function") -> Generator[Dict[str, Any], None, None]:
    env_dict = {
        "JENKINS_URL": "jenkins.url",
        "JENKINS_USERNAME": "jenkinsUser",
        "JENKINS_PASSWORD": "jenkinsPassword",
        "INFLUX_URL": "influx.url",
        "INFLUX_PASSWORD": "influxPassword",
    }
    with mock.patch.dict(os.environ, env_dict) as patched_env:
        yield patched_env


def test_extract_credentials_from_env(
    mock_settings_env_vars: Generator[Dict[str, Any], None, None],
) -> None:
    credential_args = {
        "url_env": "JENKINS_URL",
        "username_env": "JENKINS_USERNAME",
        "password_env": "JENKINS_PASSWORD",
        "influxdb_url_env": "INFLUX_URL",
        "influxdb_password_env": "INFLUX_PASSWORD",
    }

    jenkins_creds = {
        "username": "jenkinsUser",
        "password": "jenkinsPassword",
        "url": "jenkins.url",
    }
    influxdb_creds = {
        "password": "influxPassword",
        "url": "influx.url",
    }

    assert extract_credentials(credentials=credential_args) == jenkins_creds
    assert (
        extract_credentials(credentials=credential_args, config_section="influxdb")
        == influxdb_creds
    )


def test_validate() -> None:
    command = build_base_command(subcommand="validate")
    response = parse_response(command=command)

    expectation = {
        "result": "SUCCESS",
        "artifacts": [],
    }

    assert expectation == response


def test_request() -> None:
    subcommand = "request"
    # not known and not checked here
    expected_build_number = 6
    command = build_base_command(subcommand=subcommand)

    first_response = parse_response(command=command)
    # on the first run there should but might not be a build
    # conditionally check first response, build might already exist
    if "triggered_build" in first_response.keys():
        first_expectation = {
            "triggered_build": {
                "path": VALIDATION_JOB,
                "number": expected_build_number,
                "url": f"https://ci.lan.tribe29.com/job/python-packages/job/checkmk_dev_tools/job/cv/job/test-job-checkmk-dev-tools/{expected_build_number}/",
                "params": {
                    "CIPARAM_BISECT_COMMENT": subcommand,
                    "CUSTOM_GIT_REF": current_commit(),
                },
            }
        }
        assert isinstance(first_response, dict)
        assert first_response.get("triggered_build", False)
        assert (
            first_response.get("triggered_build", {}).keys()
            == first_expectation.get("triggered_build", {}).keys()
        )

    second_expectation = {
        "existing": {
            "path": VALIDATION_JOB,
            "number": expected_build_number,
            "url": f"https://ci.lan.tribe29.com/job/python-packages/job/checkmk_dev_tools/job/cv/job/test-job-checkmk-dev-tools/{expected_build_number}/",
            "result": "SUCCESS",
            "new_build": False,
        }
    }
    second_response = parse_response(command=command)

    assert isinstance(second_response, dict)
    assert second_response.get("existing", False)
    assert (
        second_response.get("existing", {}).keys() == second_expectation.get("existing", {}).keys()
    )

    command = build_base_command(subcommand=subcommand, with_influxdb=True)
    influxdb_response = parse_response(command=command)

    assert isinstance(influxdb_response, dict)
    assert influxdb_response.get("existing", False)
    assert (
        influxdb_response.get("existing", {}).keys()
        == second_expectation.get("existing", {}).keys()
    )


def test_fetch() -> None:
    command = build_base_command(subcommand="fetch")
    response = parse_response(command=command)
    expectation = {
        "result": "SUCCESS",
        "artifacts": ["test-file.txt"],
    }

    assert expectation == response


class FakeReply:
    url = "https://ci.example.com/job/some-job/1/artifact/package.deb"

    def __enter__(self) -> "FakeReply":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        pass

    def raise_for_status(self) -> None:
        pass

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        yield b"package content"


class FakeSession:
    """Stands in for the requests session of a Jenkins client: the first @failures calls of get()
    raise the given exceptions, the following ones succeed"""

    def __init__(self, failures: List[Exception]) -> None:
        self.failures = failures
        self.timeouts: List[object] = []

    def get(self, url: str, **kwargs: Any) -> FakeReply:
        self.timeouts.append(kwargs.get("timeout"))
        if self.failures:
            raise self.failures.pop(0)
        return FakeReply()


def fake_client(session: FakeSession) -> Jenkins:
    client = mock.Mock(spec=["_session"])
    client._session = session
    return cast(Jenkins, client)


def some_build() -> Build:
    return Build(
        type="WorkflowRun",
        url="https://ci.example.com/job/some-job/1/",
        number=1,
        timestamp=0,
        duration=0,
        path_hashes={},
        artifacts=[],
        parameters={},
        causes=[],
        inProgress=False,
        result="SUCCESS",
    )


def test_download_single_file_retries_after_read_timeout(tmp_path: Path) -> None:
    session = FakeSession(failures=[requests.exceptions.ReadTimeout("stalled")])

    downloaded = _download_single_file(
        client=fake_client(session),
        build=some_build(),
        artifact="package.deb",
        artifact_filename=tmp_path / "package.deb",
    )

    assert downloaded == "package.deb"
    assert (tmp_path / "package.deb").read_bytes() == b"package content"


def test_download_single_file_requests_with_timeout(tmp_path: Path) -> None:
    # without a timeout a stalled connection blocks forever instead of raising ReadTimeout
    session = FakeSession(failures=[])

    _download_single_file(
        client=fake_client(session),
        build=some_build(),
        artifact="package.deb",
        artifact_filename=tmp_path / "package.deb",
    )

    assert session.timeouts and None not in session.timeouts


AWAITED_JOB = "some/folder/some-job"
AWAITED_BUILD_NUMBER = 42


class FakeJenkinsClient:
    """Stands in for AugmentedJenkinsClient and knows a single completed build"""

    def __init__(self, result: str) -> None:
        self.result = result

    def __call__(self, **_kwargs: Any) -> "FakeJenkinsClient":
        return self

    async def __aenter__(self) -> "FakeJenkinsClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    async def build_info(self, job_full_name: str, build_number: int) -> Build:
        assert (job_full_name, build_number) == (AWAITED_JOB, AWAITED_BUILD_NUMBER)
        return Build.model_validate(
            {
                "_class": "org.jenkinsci.plugins.workflow.job.WorkflowRun",
                "number": build_number,
                "url": f"https://jenkins.url/job/{job_full_name}/{build_number}/",
                "timestamp": 1_700_000_000_000,
                "duration": 60_000,
                "result": self.result,
                "inProgress": False,
                "artifacts": [],
            }
        )


def run_await_result(result: str, *extra_args: str) -> None:
    argv = [
        CI_ARTIFACTS_COMMAND,
        "--credentials",
        "url_env=JENKINS_URL,username_env=JENKINS_USERNAME,password_env=JENKINS_PASSWORD",
        "await-result",
        f"{AWAITED_JOB}:{AWAITED_BUILD_NUMBER}",
        *extra_args,
    ]
    with (
        mock.patch("sys.argv", argv),
        mock.patch.object(ci_artifacts, "AugmentedJenkinsClient", FakeJenkinsClient(result)),
    ):
        ci_artifacts.main()


def test_await_result_reports_success(
    mock_settings_env_vars: Generator[Dict[str, Any], None, None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_await_result("SUCCESS")

    assert json.loads(capsys.readouterr().out) == {"result": "SUCCESS", "artifacts": None}


@pytest.mark.parametrize("result", ["FAILURE", "UNSTABLE", "ABORTED"])
def test_await_result_no_raise_reports_unsuccessful_result(
    mock_settings_env_vars: Generator[Dict[str, Any], None, None],
    capsys: pytest.CaptureFixture[str],
    result: str,
) -> None:
    run_await_result(result, "--no-raise")

    response = json.loads(capsys.readouterr().out)
    assert response["result"] == result
    assert f"result={result}" in response["err"]


def test_await_result_unsuccessful_exits_non_zero(
    mock_settings_env_vars: Generator[Dict[str, Any], None, None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        run_await_result("FAILURE")

    assert exc_info.value.code == -1
    assert json.loads(capsys.readouterr().out)["result"] == "FAILURE"
