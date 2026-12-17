## Report the result of an unsuccessful build with --no-raise
<!--
type: bugfix
scope: all
affected: all
-->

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
