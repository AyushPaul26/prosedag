"""Known-bug tests — ephemeral; see the current pass's tracker
(local_docs/code_review/repair_protocol.md names it).

Each test asserts the *correct* behaviour and is marked xfail(strict=True), so:
- while the bug exists, the test reports as xfailed (suite stays green);
- once the bug is fixed, the test XPASSes and strict mode fails the run.
When that happens, delete the test, then mark the item fixed in the tracker.
The file stays, even when empty, for the next pass's tests (user, 2026-10-19).

The spec-conformance work tracks its known bugs in
local_docs/conformance/triage.md.

Currently empty: the conformance test T-15 was removed when its bug was
fixed; its regression test is test_typed_miss_is_one_finding_in_a_workspace
in tests/test_cli_contract.py.
"""
