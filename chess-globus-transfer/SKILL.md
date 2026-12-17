---
name: chess-globus-transfer
description: Discover endpoints, inspect remote/local directory trees, monitor transfer tasks, and transfer CHESS ID4B/QM2 raw or reduced datasets between CLASSE and user-managed Globus endpoints.
---

# CHESS Globus Data Discovery & Transfer (`chess-globus-transfer`)

This skill covers using the **Globus CLI** (`globus`) to check transfer status, inspect available scans or reduced NeXus volumes on CLASSE, and transfer datasets between **CLASSE** and any user-configured Globus endpoint (e.g., Globus Connect Personal or a lab workstation/server).

> [!CAUTION]
> **Never Store Credentials or Personal Endpoint Secrets in Repo/Skill Files**
> - Do not commit Globus tokens, `~/.globus/` storage databases, private UUIDs, or user-specific local hostnames/paths to shared skills or scripts.
> - Always discover endpoints dynamically with `globus endpoint search` or accept endpoint IDs/paths as runtime arguments.

---

## 1. Locating the Globus CLI & Checking Auth

Check whether `globus` is on `PATH` or inside a dedicated Conda environment (for example, `globus-cli`):

```bash
which globus || find ~/miniconda3/envs -maxdepth 3 -name globus 2>/dev/null
globus --version
globus whoami
```

If the user is not signed in, direct them to run `globus login` interactively (never automate browser OAuth flows or extract stored tokens). For local Mac/Windows/Linux workstations, verify that **Globus Connect Personal** is running before initiating transfers or `globus ls`.

> [!NOTE]
> **Globus CLI v3+ / GCSv5 Consents**: On modern Globus Connect Server v5 (GCSv5) collections, `globus ls` or `globus transfer` may return a `ConsentRequired` error with an exact `globus session consent ...` command. Ask the user to run that interactive consent command once in their terminal, then retry. For GCSv5 endpoints, `globus endpoint search` may show managed collections directly or require searching by collection name.

---

## 2. Endpoint Discovery (General Workflow)

Never hardcode user-specific destination UUIDs in scripts. Discover both the source (`CLASSE`) and the user's destination endpoint dynamically:

```bash
# 1. Find the CLASSE endpoint (from recently used or global search)
globus endpoint search "CLASSE" --filter-scope recently-used
# Fallback if not recently used:
globus endpoint search "CLASSE" --filter-scope all

# 2. Find the user's own or recently used destination endpoints
globus endpoint search "<destination_name>" --filter-scope my-endpoints
globus endpoint search "<destination_name>" --filter-scope recently-used
```

Save the returned UUIDs in shell variables for the current session:

```bash
SRC_EP="<classe_endpoint_uuid>"
DST_EP="<user_endpoint_uuid>"
```

---

## 3. Inspecting Transfer Status & Remote Availability

### Check Recent & Active Transfers
```bash
globus task list --limit 25
globus task show <task_id>
```

Use `globus task list --format json` when filtering tasks programmatically (e.g., checking whether a specific material or temperature run has completed).

### Inspect Available Data Without Downloading
Use `globus ls` to inspect what temperatures, scans, or reduced `.nxs` files exist on CLASSE or on the destination endpoint before running SSH checks or queuing transfers:

```bash
# Check available temperatures / reduced .nxs files on CLASSE
globus ls -l "${SRC_EP}:/nfs/chess/id4baux/${CYCLE}/${EXPERIMENT}/nxrefine/${SAMPLE}/${SAMPLE_ID}/"

# Check raw scan folders
globus ls "${SRC_EP}:/nfs/chess/id4b/${CYCLE}/${EXPERIMENT}/raw6M/${SAMPLE}/${SAMPLE_ID}/"

# Check whether files already arrived on the destination endpoint
globus ls -l "${DST_EP}:${DEST_DIR}/"
```

---

## 4. Submitting & Monitoring Transfers

Always use `--sync-level checksum` (or `mtime` / `size` when appropriate) and a descriptive `--label` so tasks are easy to audit in `globus task list`:

```bash
# Single file
globus transfer "${SRC_EP}:${SRC_FILE}" "${DST_EP}:${DST_FILE}" \
    --label "${SAMPLE} ${TEMP}K transfer"

# Recursive directory sync (e.g., reduced NeXus volumes or paired outputs)
globus transfer "${SRC_EP}:${SRC_DIR}" "${DST_EP}:${DEST_DIR}" \
    --recursive \
    --sync-level checksum \
    --preserve-mtime \
    --label "${SAMPLE} ${SAMPLE_ID} reduced volumes"
```

Monitor a submitted task until completion without tight polling loops:

```bash
globus task wait <task_id> --timeout 60
globus task show <task_id>
```

---

## 5. Best Practices for CHESS Datasets

- **Prefer transferring reduced outputs over raw CBFs** whenever possible (`*hkli*.nxs`, `transform.nxs`, or DIALS `for_refinement/` bundles), as raw Pilatus 6M sweeps contain 3651 `.cbf` frames per rotation.
- **Check endpoint activation / GCP status**: If `globus ls` reports that a personal endpoint is paused or offline, ask the user to start or unpause Globus Connect Personal on the target machine.
- **Never delete `.nxs` files** at either source or destination when reorganizing transferred datasets.
