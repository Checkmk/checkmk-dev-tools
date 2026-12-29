# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!--
## [x.y.z] - yyyy-mm-dd
### Added
### Changed
### Removed
### Fixed
-->
<!--
RegEx for release version from file
r"^\#\# \[\d{1,}[.]\d{1,}[.]\d{1,}\] \- \d{4}\-\d{2}-\d{2}$"
-->

## Released
## [3.2.2] - 2026-12-21T18:01:53+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

`ci-artifacts await-result` (and `fetch`/`validate` without download) fails for an awaited build
whose result is not `SUCCESS`. With `--no-raise` it only printed

```
{"err": "Fatal exception: The build we started has result=UNSTABLE (https://ci.lan.tribe29.com/job/.../42/)"}
```

so a caller could not tell `FAILURE`, `UNSTABLE` and `ABORTED` apart without parsing the message.
The JSON now also contains the build result:

```
{"err": "Fatal exception: The build we started has result=UNSTABLE (...)", "result": "UNSTABLE"}
```

The exit code is unchanged: non-zero without `--no-raise`, zero with it.

[3.2.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//3.2.2

## [3.2.1] - 2026-12-16T11:23:00+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

`ci-artifacts download` and `fetch` requested artifacts and their fingerprints from Jenkins without
a request timeout. A connection which stalled before or while sending data blocked the download
forever, because `--total-download-timeout` is only checked after each received chunk. This hung
`sign-cmk-distro-package` for 3 hours until the Jenkins job timeout killed it.

These requests now use a connect timeout of 30s and a read timeout of 60s. The read timeout applies
to each single read from the connection, not to the whole transfer, so large artifacts are not
affected. A timed out artifact download is retried like a dropped connection.

[3.2.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//3.2.1

## [3.2.0] - 2026-12-10T07:32:36+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

The pulp username and password can now be set using the env variables `PULP_USERNAME` and `PULP_PASSWORD` or by using `ra --username admin --password password ...`. Prefer the env variables, a password given as CLI arg is visible to other users in the process list (`ps`) and ends up in the shell history. A CLI arg takes precedence over the env variable if both are given.

Additionally the base-url and SSL verify flag can be specified as CLI arg with `ra --base-url http://localhost:8080 --no-verify-ssl ...`

Using these args or env variables does overrule the config values of a may existing Pulp config file at `$HOME/.config/pulp/cli.toml`.

The username and password are passed to the `pulp-cli` subprocess only via its environment, never as command line arguments. For this `ra` runs `pulp-cli` with its `PULP_` env variable prefix enabled, which the plain `pulp` command does not do. Any other inherited `PULP_*` env variable (e.g. `PULP_DRY_RUN` or `PULP_BASE_URL`) is removed before `pulp-cli` is called, so it cannot silently change what `ra` does. Only `PULP_CLI_PROFILE` is passed through. Use the `ra` CLI args or the config file for these settings instead.

The password is masked in the debug log of the parsed `ra` arguments.

[3.2.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//3.2.0

## [3.1.0] - 2026-12-01T16:27:04+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

A new tool with the entry point `ra` is added to make the interaction with a pulp remote artifact storage easier.

[3.1.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//3.1.0

## [3.0.0] - 2026-11-02T12:47:38+01:00
<!-- meta = {'type': 'breaking', 'scope': ['all'], 'affected': ['all']} -->

The DevOps multi-command CLI is now called `cmk-devops`. The `cmk-dev` command
is removed; replace `cmk-dev <cmd>` with `cmk-devops <cmd>`.

This frees the `cmk-dev` name for the developer tools in `cmk-dev-site`
(`cmk-dev install`, `cmk-dev site`), which installs `checkmk-dev-tools` as a
dependency and would otherwise clash with it.

Known callers in the checkmk repo (all pin an older `checkmk-dev-tools`, so
they only break once the pin is raised):

| Call site | Branches | Replace with |
|---|---|---|
| `buildscripts/scripts/Dockerfile`: `RUN cmk-dev info` | master, 2.5.0, 2.4.0, 2.3.0 | `RUN cmk-devops info` |
| `omd/run-binreplace`: `cmk-dev binreplace "$@"` | 2.5.0, 2.4.0 | `binreplace "$@"` |
| `omd/packages/openssl/openssl.make`: `run-pipenv run cmk-dev binreplace` | 2.3.0 | `run-pipenv run binreplace` |

The standalone `binreplace` command is available in all versions, so the
`binreplace` callers can switch before the pin is raised.

[3.0.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//3.0.0

## [2.4.4] - 2026-10-29T12:49:58+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

A pipeline build which has just left the Jenkins queue but did not start executing yet (e.g. still
loading its Jenkinsfile) reports `inProgress=false` while its result is still `null`. Such a build
was treated as completed, so `ci-artifacts await-result` (and `request`/`fetch` reusing a matching
queued build) returned immediately and failed with

```
Fatal exception: The build we started has result=None (https://ci.lan.tribe29.com/job/.../2639/)
```

although the awaited build succeeded a few minutes later. A build without a result is now never
considered completed and is awaited.

[2.4.4]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.4.4

## [2.4.3] - 2026-08-13T08:46:34+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Since version `2.4.0` artifacts of builds with more than 10 artifacts are downloaded as one
compressed archive instead of file by file. That archive was always stored as `archive.zip`
directly inside the output directory and extracted into `<out-dir>/archive`, both of which were
removed afterwards.

Several `ci-artifacts` instances may download different builds into the same output directory at
the same time, e.g. parallel Jenkins stages sharing one workspace. Those instances wrote to the
very same `archive.zip` and extraction directory, so they overwrote and deleted each others files,
resulting in errors like

```
zipfile.BadZipFile: File name in directory 'archive/test-results/almalinux-10/.../jobstatus.mk'
and header b'archive/test-results/sles-15sp7/.../jobstatus.mk' differ.
```

or in silently lost artifacts. Both the archive and the extraction directory are now unique per
invocation and are cleaned up reliably. Additionally only the files actually contained in the
archive are reported as downloaded artifacts - previously all files below the extracted top level
directories were listed, including those of other builds.

[2.4.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.4.3

## [2.4.2] - 2026-07-28T13:17:57+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

With version `2.4.0` artifacts are downloaded as compressed archive instead of file by file. This approach failed as soon as the compressed archive only contained files instead of nested folders.
With this fix the compressed archive can now consist of nested folders or individual files. Further more is the downloaded archive ZIP file deleted after decompression.

[2.4.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.4.2

## [2.4.1] - 2026-07-28T08:46:31+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

The `cmk_dev/py.typed` marker exists in the repository but was not included in
built wheels because packaging only picked up `cmk_dev/**/*.py`. Type checkers
therefore treated the installed package as untyped. The marker is now packaged
explicitly.

[2.4.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.4.1

## [2.4.0] - 2026-07-27T09:38:48+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

If a job contains more than 10 archived artifacts they will be downloaded as compressed archive and decompressed locally. This reduces the amount of `GET` requests towards the Jenkins instance from N artifact files down to one.

[2.4.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.4.0

## [2.3.0] - 2026-06-01T20:27:53+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

`ci_artifacts` now exposes a `fetch_artifacts()` async coroutine that can be imported and called
directly without going through the CLI. `_fn_fetch` delegates to it, so CLI behaviour is unchanged.

[2.3.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.3.0

## [2.2.0] - 2026-03-25T07:46:56+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

The logging output on `INFO` level is extended while identifying a matching build. Log messages are now printed if:
- with InfluxDB enabled:
    - no matching InfluxDB entry was found
    - a Jenkins API query for queued items is started
    - no matching Jenkins queue item was found
    - no match at all was found, causing a new build
- without InfluxDB enabled:
    - matching existing builds via Jenkins API are queried
    - no matching existing build was found via Jenkins API
    - matching non-finished builds via Jenkins API are queried
    - no matching non-finished build was found via Jenkins API
    - a Jenkins API query for queued items is started
    - no matching Jenkins queue item was found
    - no match at all was found, causing a new build

[2.2.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.2.0

## [2.1.4] - 2026-03-20T11:43:32+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

With this change only a minimal amount of data of Jenkins queue data is queried.

The queue request depth is reduced from `2` to `1` resulting in 36kB instead of 7.5MB data provided by Jenkins. This amount of data is requested for every job checking or awaiting a job to start building.

Furthermore no queue items are requested anymore as the queue_info already contains all queue items with all their required data. This reduces the number of calls towards jenkins.tld/queue from N+1 with N as the number of elements in the queue to 1.

[2.1.4]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.1.4

## [2.1.3] - 2026-03-19T18:05:14+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Allow overwriting the default user-agent value like `User-Agent: ci-artifacts ...` with a custom value by setting the env variable `JENKINS_API_EXTRA_HEADERS`

[2.1.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.1.3

## [2.1.2] - 2026-03-10T14:50:21+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Executing `_fn_fetch` directly without supplying `args` could lead to
an error like this:

```
AttributeError: 'Namespace' object has no attribute 'ignore_build_queue'
```

This is now fixed.


[2.1.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.1.2

## [2.1.1] - 2026-03-02T10:18:17+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

When awaiting `build_id_from_queue_item` the `queue_item.id` is handed over and the `queue_item` based on that id is then requested.
With this change, the `queue_item` is handed over if known to prevent a second API request to get the `queue_item` for further processing

[2.1.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.1.1

## [2.1.0] - 2026-02-18T17:08:11+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

Provide User-Agent HTTP header for ci-artifacts

This change allows to see what version of ci-artifacts and requests
are used when accessing Jenkins.
This allows for easier version tracking.


[2.1.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.1.0

## [2.0.3] - 2026-02-05T15:04:55+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

While iterating over all builds queried from an InfluxDB a Pydantic `ValidationError` can occur due corrupted database data or due to incomplete data being not published properly by Jenkins.
Without this change the processing would throw an Pydantic `ValidationError` and exit with a non-zero exit code.
This change wraps this step into a try-catch and logs the occurance of such an error as warning. If this build would be the matching build it will be unnecessarily retriggered, but the calling job does not fail.

[2.0.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.0.3

## [2.0.2] - 2026-01-20T15:22:05+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

When downloading an artifact from a failed build, an exception like `{"err": "Fatal exception: The build we started has result=FAILURE (URL)"}` would rise.
While the exception thrown by the function `await_build` is still usefull and is evaluated by other tools to decide on a new build or not, it prevents the download of the artifact at the same time.
To mitigate this issue the function `await_build` is extended by another parameter named `download` with the default value `False`.
The new output, when using the `download` and `--no-raise` option, is `{"result": "FAILURE", "artifacts": ["results/lint.txt"]}`

This fix follows `v0.13.1`

[2.0.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.0.2

## [2.0.1] - 2025-12-03T08:31:41+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

During high load situations on Jenkins the job parameter of a build can not be extracted properly by the Groovy code. The iterator will fall back to default values like `null` or `false` and post these to the InfluxDB.

When iterating over the entries of an InfluxDB query the latest entry is processed first, see CMK-26742 and release `1.0.1`. The `Build` object is populated with the correct Jenkins job parameters of the `SUCCESS` entry and overwritten to `null` or `false` on the second iteration while processing the `RUNNING` entry.

This change fixes this specific Jenkins load issue by not overwriting the parameters of `Build` when processing the `RUNNING` InfluxDB entry.

[2.0.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.0.1

## [2.0.0] - 2025-11-24T14:57:52+01:00
<!-- meta = {'type': 'breaking', 'scope': ['all'], 'affected': ['all']} -->

This fixes throwing `Fatal exception: The build we started has result=FAILURE <URL>` even if the flag `--no-raise` is set.
Furthermore the script terminates with exit code zero if the flag `--no-raise` is set.

[2.0.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//2.0.0

## [1.2.1] - 2025-11-13T13:45:45+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

We see a lot of failures of `ci-artifacts` during the instantiation of `AugmentedJenkinsClient`:
```build
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/ci_artifacts.py", line 708, in _fn_request_build
    async with AugmentedJenkinsClient(
               ^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 667, in __aenter__
    return self._check_connection()
           ^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 673, in _check_connection
    whoami = (self.sync_whoami())["id"]
              ^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 694, in sync_whoami
    whoami = self.client.get_whoami()
             ^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 891, in get_whoami
    response = self.jenkins_open(requests.Request(
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 570, in jenkins_open
    return self.jenkins_request(req, add_crumb, resolve_auth).text
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 597, in jenkins_request
    self._request(req, stream))
    ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 563, in _request
    return self._session.send(r, **_settings)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/requests/sessions.py", line 703, in send
    r = adapter.send(request, **kwargs)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/requests/adapters.py", line 659, in send
    raise ConnectionError(err, request=request)
requests.exceptions.ConnectionError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))
```

As the underlying problem - our jenkins instance can be overloaded - is not easily resolveable, we remove the connection check at this call site.
Till now, it never gave us any hints.

[1.2.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.2.1

## [1.2.0] - 2025-11-11T07:41:52+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

The processing of queue items is logged with a message as soon as it is started, if a matching item is found and at the end if no item was found. By this the total queue processing time can be tracked.

[1.2.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.2.0

## [1.1.0] - 2025-10-31T11:22:23+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

TBD

[1.1.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.1.0

## [1.0.4] - 2025-10-29T16:19:15+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

the previously used retry decorator was not async compatible.


[1.0.4]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.0.4

## [1.0.3] - 2025-10-24T09:47:39+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['internal'], 'affected': ['all']} -->

Needed for larger files, encountered the issue when downloading a 350MiB RPM file on several jobs.

[1.0.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.0.3

## [1.0.2] - 2025-10-21T12:35:25+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

While iterating over all builds for a result of an InfluxDB query, the build result might have been overwritten by an older (in time) result. This causes the response to become `{"existing": {"result": "RUNNING", ...}}`. The consumer task would consider this job as actively running and continue with a await call. As the job already finished the awaited task would return `FAILURE` as this is the final, already known, result. Finally this `FAILURE` result would not cause a new build, but failing instantly, being caught in a somehow endless loop, without the possibility to escape other than with a new commit.

[1.0.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.0.2

## [1.0.1] - 2025-10-14T09:52:05+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Iterate over the results reported by the InfluxDB in a latest to oldest order to return the latest build instead of the first match to take rebuilds and reruns into account.

[1.0.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.0.1

## [1.0.0] - 2025-10-08T16:33:53+02:00
<!-- meta = {'type': 'breaking', 'scope': ['all'], 'affected': ['all']} -->

With this change `ci-artifacts` uses all available information provided by `QueueItem`
instances to identify potentially identical builds.

[1.0.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//1.0.0

## [0.14.0] - 2025-09-24T08:27:25+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

With this change the CLI option `--no-simple-logging` is added. By default the standard python logging module is used.

[0.14.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.14.0

## [0.13.1] - 2025-09-23T10:48:32+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Before this change an error like the following was always raised

```json
{"err": "Fatal exception: The build we started has result=FAILURE (https://JENKINS/path/to/job/316/)"}
```

This did not allow to download may existing artifacts of a failed build with a command call like

```sh
ci-artifacts --log-level debug download path/to/job:316 --no-remove-others --base-dir=. --out-dir=tmp_artifacts
```

But these artifacts might be of interest for analysis.

With this change the hard error is skipable with the `--no-raise` option and the response JSON is changed to the following example in case the awaited build or the job to download artifacts has the job status as anything but success. This is now in sync with the result returned when requesting a successfully passed job.

```json
{"result": "FAILURE", "artifacts": ["results/shellcheck.txt"]}
```

[0.13.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.13.1

## [0.13.0] - 2025-09-23T10:41:15+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

Previously an error `Job has no artifacts!` was raised if the download did not return any artifacts in case the job had no artifacts.

With this change an empty list is returned. The decision to raise an error if nothing is provided by the job should be up to the consumer, but not to the tool. To make this change as soft as possible the `--no-raise` flag is introduced to opt-out of raising an error and return an emtpy list instead.

[0.13.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.13.0

## [0.12.5] - 2025-09-23T10:29:22+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

The env variables `FORCE_COLOR` and `COLUMNS` still get the same default value, as before but can now be overwritten by setting the env variable to a different value.

[0.12.5]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.12.5

## [0.12.4] - 2025-09-17T17:11:06+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

With this fix a valid JSON value is always returned on a error.
Previously the returned value was the printed exception thrown by `raise Fatal()`. The output looked like `The build we started has result=FAILURE` as an example.
The output of `ci-artifacts` calls can be captured by other tools which try to process the data and expect a JSON on success.
Errors are now printed with the logger on error level and an empty JSON is returned as value which is always processable by other tools.

[0.12.4]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.12.4

## [0.12.3] - 2025-09-17T15:00:44+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Document all available subcommands of `ci-artifacts`. This adds documentation for the `info` subcommand.

[0.12.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.12.3

## [0.12.2] - 2025-09-16T23:01:37+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Fix logging as `params` can not be printed as string when checking for queued items

[0.12.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.12.2

## [0.12.1] - 2025-09-15T14:10:35+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

With this change a `RUNNING` job found in the InfluxDB result is not directly rejected and used for further checks to meet the configured constraints.
Moreover logs are provided if the pending queue is checked after no InfluxDB match was found.

[0.12.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.12.1

## [0.12.0] - 2025-08-28T14:53:41+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

This reduces the REST API request load at Jenkins tremendously.

To use this feature the [InfluxDB Jenkins plugin](https://plugins.jenkins.io/influxdb) is required.

The change is fully backwards compatible and can be enabled with the
`--influxdb` argument.

[0.12.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.12.0

## [0.11.0] - 2025-08-22T15:13:39+02:00
<!-- meta = {'type': 'feature', 'scope': ['internal'], 'affected': ['all']} -->

Update python-jenkins to 1.8.3 or newer

[This change](https://opendev.org/jjb/python-jenkins/commit/f29d64f991b7d44140863e0f4efa17633793e949)
includes the feature we've been waiting for.
It is included in release 1.8.3.

This also bumps all dependencies.

[0.11.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.11.0

## [0.10.3] - 2025-07-24T15:04:54+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['internal'], 'affected': ['all']} -->

This change introduces a timeout for the download step.
This was motivated by serveral failures when `ci-artifacts` did not finish but was eventually killed by the overall jenkins job timeout:
```build
[2025-07-24T01:13:58.458Z] DD │ handle artifact: bazel_log_cache_hits_debian-12.csv (md5: 0b86fe87f430c79af663d92de0fabc4b)
[2025-07-24T01:13:58.658Z] DD │ download: bazel_log_cache_hits_debian-12.csv
[2025-07-24T01:13:58.658Z] DD │ handle artifact: check-mk-raw-2.4.0-2025.07.24_0.bookworm_amd64.deb (md5: ff80ee95ce72fead1c84a14651972c51)
[2025-07-24T01:13:58.759Z] DD │ download: check-mk-raw-2.4.0-20
```

[0.10.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.10.3

## [0.10.2] - 2025-07-08T13:16:29+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

This does no longer ignore the value of the job parameter `DISABLE_CACHE` when checking for existing builds. As a result a job started with `DISABLE_CACHE=true` will not be taken into account if `DISABLE_CACHE=false` is set on other jobs.

[0.10.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.10.2

## [0.10.1] - 2025-07-03T11:55:48+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

The `path_hashes` hve been extracted from the `CustomBuildPropertiesAction` of a job. This value was no longer updated and thereby causing mismatching builds for all builds since the last update of the build property.
With this fix the `path_hashes` are extraced the same way as all other build parameters. This now finds matching builds again

[0.10.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.10.1

## [0.10.0] - 2025-07-03T11:24:33+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

Printing the mismatching path hashes was not using `json.dumps` causing dicts being printed in raw to the console.
With this change it is now being printed in a machine readable JSON format

[0.10.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.10.0

## [0.9.1] - 2025-05-29T10:43:52+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

This fixes the new command line arguments `--poll-queue-sleep` and `--poll-sleep` of `v0.9.0` to be a common CLI argument and not specific to requests only.

[0.9.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.9.1

## [0.9.0] - 2025-05-27T17:22:28+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

With `0.6.0` the poll interval for queued and already running jobs have been increased to 30 and 60 seconds.
This change introduces the new, optional, command line arguments `--poll-queue-sleep`, keeping the 30 seconds as default value, and `--poll-sleep`, keeping the 60 seconds as default value.

[0.9.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.9.0

## [0.8.0] - 2025-04-28T14:01:16+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

- update `python-jenkins` package to custom package `python-jenkins-checkmk-retry-parameter` containing commit [`f29d64f991b7d44140863e0f4efa1`](https://opendev.org/jjb/python-jenkins/commit/f29d64f991b7d44140863e0f4efa17633793e949) due to PEP440 and PEP508, see also [PyPI issue 71736](https://github.com/pypi/warehouse/issues/7136) and [PyPI issue 9404](https://github.com/pypi/warehouse/issues/9404)
- the optional parameter `retries` specified the number of retries in case of a
failure
- set `retries` to 5 instead of default 0

[0.8.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.8.0

## [0.7.1] - 2025-04-16T15:34:34+02:00
<!-- meta = {'type': 'bugfix', 'scope': ['internal'], 'affected': ['all']} -->

In some job runs `ci-artifacts` tries to query non-existant build infos.
This should be now avoided.

Backtrace:
```
File "/usr/local/lib/python3.12/asyncio/base_events.py", line 691, in run_until_complete
  return future.result()
         ^^^^^^^^^^^^^^^
File "/usr/local/lib/python3.12/site-packages/cmk_dev/ci_artifacts.py", line 598, in _fn_request_build
  else await identify_matching_build(
       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
File "/usr/local/lib/python3.12/site-packages/cmk_dev/ci_artifacts.py", line 789, in identify_matching_build
  await job.expand(jenkins_client)
File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 199, in expand
  (build := await jenkins_client.build_info(self.path, b.number)).number: build
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 569, in build_info
  await self.raw_build_info(
File "/usr/local/lib/python3.12/site-packages/trickkiste/misc.py", line 254, in run
  return await (loop or asyncio.get_event_loop()).run_in_executor(
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
File "/usr/local/lib/python3.12/concurrent/futures/thread.py", line 59, in run
  result = self.fn(*self.args, **self.kwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 564, in raw_build_info
  return self.client.get_build_info(job_full_name, build_number)
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 670, in get_build_info
  raise JenkinsException('job[%s] number[%s] does not exist'
```

[0.7.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.7.1

## [0.7.0] - 2025-04-10T13:57:49+02:00
<!-- meta = {'type': 'feature', 'scope': ['internal'], 'affected': ['all']} -->


`ci-artifacts` may crash during job runs which look like the jenkins master is closing the connection.
The issue has more and more impact as we also try to parallize the CV validation by using `ci-artifacts`.
A possible traceback looks like:
```
Traceback (most recent call last):
  File "/usr/local/lib/python3.12/site-packages/urllib3/connectionpool.py", line 787, in urlopen
    response = self._make_request(
               ^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/connectionpool.py", line 534, in _make_request
    response = conn.getresponse()
               ^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/connection.py", line 516, in getresponse
    httplib_response = super().getresponse()
                       ^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/http/client.py", line 1430, in getresponse
    response.begin()
  File "/usr/local/lib/python3.12/http/client.py", line 331, in begin
    version, status, reason = self._read_status()
                              ^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/http/client.py", line 300, in _read_status
    raise RemoteDisconnected("Remote end closed connection without"
http.client.RemoteDisconnected: Remote end closed connection without response

D
uring handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/usr/local/lib/python3.12/site-packages/requests/adapters.py", line 667, in send
    resp = conn.urlopen(
           ^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/connectionpool.py", line 841, in urlopen
    retries = retries.increment(
              ^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/util/retry.py", line 474, in increment
    raise reraise(type(error), error, _stacktrace)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/util/util.py", line 38, in reraise
    raise value.with_traceback(tb)
  File "/usr/local/lib/python3.12/site-packages/urllib3/connectionpool.py", line 787, in urlopen
    response = self._make_request(
               ^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/connectionpool.py", line 534, in _make_request
    response = conn.getresponse()
               ^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/urllib3/connection.py", line 516, in getresponse
    httplib_response = super().getresponse()
                       ^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/http/client.py", line 1430, in getresponse
    response.begin()
  File "/usr/local/lib/python3.12/http/client.py", line 331, in begin
    version, status, reason = self._read_status()
                              ^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/http/client.py", line 300, in _read_status
    raise RemoteDisconnected("Remote end closed connection without"
urllib3.exceptions.ProtocolError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/usr/local/bin/ci-artifacts", line 8, in <module>
    sys.exit(main())
             ^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/ci_artifacts.py", line 961, in main
    asyncio.run(args.func(args))
  File "/usr/local/lib/python3.12/asyncio/runners.py", line 195, in run
    return runner.run(main)
           ^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/asyncio/runners.py", line 118, in run
    return self._loop.run_until_complete(task)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/asyncio/base_events.py", line 691, in run_until_complete
    return future.result()
           ^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/ci_artifacts.py", line 598, in _fn_request_build
    else await identify_matching_build(
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/ci_artifacts.py", line 789, in identify_matching_build
    await job.expand(jenkins_client)
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 199, in expand
    (build := await jenkins_client.build_info(self.path, b.number)).number: build
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 569, in build_info
    await self.raw_build_info(
  File "/usr/local/lib/python3.12/site-packages/trickkiste/misc.py", line 254, in run
    return await (loop or asyncio.get_event_loop()).run_in_executor(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/concurrent/futures/thread.py", line 59, in run
    result = self.fn(*self.args, **self.kwargs)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/cmk_dev/jenkins_utils/__init__.py", line 564, in raw_build_info
    return self.client.get_build_info(job_full_name, build_number)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 661, in get_build_info
    response = self.jenkins_open(requests.Request(
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 562, in jenkins_open
    return self.jenkins_request(req, add_crumb, resolve_auth).text
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 589, in jenkins_request
    self._request(req, stream))
    ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/jenkins/__init__.py", line 555, in _request
    return self._session.send(r, **_settings)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/requests/sessions.py", line 703, in send
    r = adapter.send(request, **kwargs)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/site-packages/requests/adapters.py", line 682, in send
    raise ConnectionError(err, request=request)
requests.exceptions.ConnectionError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))
The JSON input text should neither be null nor empty.[2025-03-16T13:44:28.282Z] WARNING: Executing
```

[0.7.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.7.0

## [0.6.0] - 2025-04-01T16:43:36+02:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

A huge amount of requests towards the Jenkins API might lead to an overload of the Jenkins main controller and result in error messages like `Remote end closed connection without response`

This changes does
- Increase queue poll time from 1 to 30 seconds
- Increase job poll sleep time from 10 to 60 seconds

[0.6.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.6.0

## [0.5.1] - 2025-03-04T14:04:29+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['internal'], 'affected': ['all']} -->

Render, commit and push a changelog during a release build. The branch will be named `release/<VERSION>`. The link to the rendered changelog on GitHub is visible on PyPI.

[0.5.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.5.1

## [0.5.0] - 2025-03-03T08:56:29+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

With `lockable-resources` the lockable resources of Jenkins can be listed, locked and unlocked via CLI.
See `README.md` for further details and options

[0.5.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.5.0

## [0.4.4] - 2025-02-20T11:03:49+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

We saw some additional failures due to broken network connection due to high
load on Jenkins. Similar to `Remote end closed connection without response`.
Let's do also three attempts and fail afterwards

[0.4.4]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.4.4

## [0.4.3] - 2025-02-13T10:20:25+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['internal'], 'affected': ['all']} -->

We saw some failures due to broken network connection.
Let's do three attempts and fail afterwards.

[0.4.3]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.4.3

## [0.4.2] - 2025-02-12T15:01:33+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

CLI parameters are given and interpreted as string with `--params` and `--params-no-check`.
Handing over these to the Jenkins API endpoint works for string input forms. In case of boolean inputs Jenkins reports `parameter 'XYZ' did not have the type expected by <JOB_NAME>. Converting to Boolean Parameter.`
With this change the data of `params` and `params-no-check` is processed and converted to real bool values if it is a string like `'false'` or `'true'`.

[0.4.2]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.4.2

## [0.4.1] - 2025-02-05T14:01:07+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

Previously boolean job parameters can not be properly checked and compared.
This leads to unused existing builds due to `('FAKE_WINDOWS_ARTIFACTS', 'false', False)`.
There is already a hardcoded ignore or skip for `DISABLE_CACHE` which was up
to now the only actually checked boolean job parameter. Other boolean job
parameters were used in the `build_params_no_check` section and thereby
actually never checked.
This change introduces a simple bool mapping to handle the values properly
and no longer retrigger new builds due to `'false'` vs `False` mismatches

[0.4.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.4.1

## [0.4.0] - 2025-01-07T14:18:13+01:00
<!-- meta = {'type': 'feature', 'scope': ['external'], 'affected': ['all']} -->

Add script for container resource usage analysis

It uses files containing container metadata produced by docker-shaper to
find job which are causing high CPU or memory resource usage.

[0.4.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.4.0

## [0.3.1] - 2024-12-18T15:18:42+01:00
<!-- meta = {'type': 'bugfix', 'scope': ['all'], 'affected': ['all']} -->

The function `_fn_fetch` is missing the arg parse argument `download` to
actually download the files from remote

[0.3.1]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.3.1

## [0.3.0] - 2024-12-10T18:14:18+01:00
<!-- meta = {'type': 'feature', 'scope': ['all'], 'affected': ['all']} -->

- add `snippets2changelog` to `pyproject.toml` dev dependencies section and lock again
- add `changelog.md` with last non-changelog based release tag

[0.3.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags//0.3.0

## [0.2.0] - 2024-11-14
### Changed
- Outsourced `docker_shaper` to https://review.lan.tribe29.com/plugins/gitiles/docker_shaper

[0.2.0]: https://review.lan.tribe29.com/gitweb?p=checkmk_dev_tools.git;a=tag;h=refs/tags/0.2.0
