---
name: nxrefine-id4b
description: Prepare, submit, and diagnose NXRefine scan-processing jobs for CHESS ID4B on CLASSE Grid Engine.
---

# NXRefine batch jobs at CHESS ID4B

> For any CLASSE batch submission, follow the repository-wide [Grid Engine requirements](../README.md#grid-engine-submission-requirements).

For parent and pre-parent jobs, specify the shared resource requirements on the command line when the beamline script leaves resource selection to the submitter.

An unrestricted `all.q` request with four slots and `mem_free=8G` previously placed an ID4B `nxfind` job on a 12-slot node with 11.4 GB total RAM. The node later stopped reporting to Grid Engine. The cause of the outage was unconfirmed.

Use `qstat -f` to inspect the assigned queue instance and `qhost` to check host resources. When a queue instance shows `au` and the host stops reporting load, scheduler job counters may be stale. Check the job log and output before treating the job as finished or retrying against the same writable wrapper.
