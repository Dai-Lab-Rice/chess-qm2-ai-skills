---
name: nxrefine-id4b
description: Prepare, submit, and diagnose NXRefine scan-processing jobs for CHESS ID4B on CLASSE Grid Engine.
---

# NXRefine batch jobs at CHESS ID4B

Submit standard NXRefine parent and pre-parent processing to `all.q` from the CLASSE login node. Request at least 200 GB free host memory and 16 slots through `sge_pe`. Set these requests explicitly when submitting an existing script. Many beamline scripts leave resource selection to the submission command.

```bash
qsub -q all.q -l mem_free=200G -pe sge_pe 16 /path/to/qsub_parent.sh
```

On CLASSE, `mem_free` filters candidate hosts by reported free memory. It is non-consumable and does not reserve 200 GB or multiply the request by the slot count. The `sge_pe` allocation rule places all requested slots on one host. Set the application's worker count within its allocation.

For a scoped retry of one stage, use a smaller allocation only when the stage's requirements and the selected host's capacity have been checked. Constrain such a submission to a verified healthy host or host group. An unrestricted `all.q` request with four slots and `mem_free=8G` previously placed an ID4B `nxfind` job on a 12-slot node with 11.4 GB total RAM. The node later stopped reporting to Grid Engine. The cause of the outage was unconfirmed.

Use `qstat -f` to inspect the assigned queue instance and `qhost` to check host resources. When a queue instance shows `au` and the host stops reporting load, scheduler job counters may be stale. Check the job log and output before treating the job as finished or retrying against the same writable wrapper.
