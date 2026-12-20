# TimeVault technical report

[Read the current 20-page report](../docs/Report.pdf) · [View the presentation](../docs/Slides.pdf) · [Browse all submission files](../docs/README.md)

The current report includes the architecture diagram and step-by-step algorithms, GUI screenshots, measured backup times, user manual and team contributions.

## Earlier project overview


### File versioning and recovery

A student saves a revised assignment over a working draft. The file still exists, so the recycle bin has nothing to recover. TimeVault addresses this case by keeping earlier copies and a chronological record of what happened to each monitored path.

### Abstract

TimeVault is a Python 3 desktop application that observes one directory tree at a time. It uses watchdog to receive file events, SHA-256 to compare contents, SQLite to index versions and Tkinter to present the history. Each retained version refers to a complete file in a local vault. A user can recover a file even after its original directory has disappeared.

The main design question is how to turn a burst of operating system notifications into a meaningful revision. TimeVault waits for a quiet interval, compares the resulting bytes with the latest recorded digest and stores a new copy only when needed. This reduces repeated work at the cost of losing some intermediate states.

### Evaluation summary

All five core checks passed on Linux. Additional integration checks exercised the graphical interface, rapid writes, renaming, shutdown, metadata recovery and refusal to restore a damaged copy. These checks establish behavior for the tested examples. They do not establish crash safety or equivalent behavior across operating systems.

### Report guide

- 02   Application architecture and data flow

- 03   Event processing and thread coordination

- 04   Storage model and resource costs

- 05   Recovery and integrity

- 06   Validation and reproducible demonstration

- 07   Limitations, conclusions and references

## Application architecture

### Separation of responsibilities

The application runs as one user process. It relies on the operating system for file access, notifications, scheduling and permissions. The interface and watcher share the same storage functions, so a manual recovery and an automatic backup follow the same rules.

|Component|Responsibility|
|---|---|
|main.py|Creates the Tk root, initializes the vault, launches the interface and closes SQLite on exit.|
|gui.py|Selects a folder, displays tracked paths and history, and starts scan, verification and recovery jobs.|
|watcher.py|Translates notifications into path events and waits for writes to settle before invoking the storage layer.|
|core.py|Hashes files, writes copies, records events, checks integrity and restores content and metadata.|
|test_core.py|Uses a temporary directory and database to exercise the core without opening the working vault.|

### From a save to a visible revision

1. The user chooses Add Folder and presses Start. The observer begins watching recursively before the initial scan starts. A file created during the scan can therefore reach both paths.

2. The scan submits existing files as creations. Later, the worker processes queued notifications. A matching digest normally suppresses a second entry when both encounter the same content.

3. The storage layer writes the file copy and checks its digest before it inserts the database row. The interface reads committed records and refreshes the two lists every two seconds.

### Storage boundary

The program creates vault/timevault.db and vault/backups/ beside core.py. It excludes the vault to prevent backups from triggering further backups. It also skips .git, __pycache__, names ending in .tmp, .swp or ~, and symbolic links during backup. The tracked list includes previous folders because the database persists across sessions.

## Events and concurrency

### Why a save can generate several events

An editor may create a file, write it several times and then close it. Other editors write a temporary file and rename it over the destination. The handler ignores directory notifications and translates a file move into deletion at the source and creation at the destination. History follows the path, so a rename can split one document across two histories.

### A worked timing example

The following times illustrate the algorithm for a new file. They are relative to the first notification and assume an idle worker. They are not measured latency figures.

|Elapsed time|Worker state for notes.txt|
|---|---|
|0.00 s|Creation arrives. The first deadline is 1.00 s.|
|0.20 s|A write moves the deadline to 1.20 s. The event remains a creation.|
|0.65 s|A second write moves the deadline to 1.65 s.|
|About 1.65 s|The worker can hash the final bytes. Earlier drafts in this burst may never become versions.|

### Coordination between threads

The observer places events in a thread-safe queue. A daemon worker keeps one pending event and monotonic deadline per path. Independent deadlines allow a quiet file to become eligible while another is still changing. A long copy can still delay the single worker.

SQLite uses check_same_thread=False so multiple threads can access one connection. A Lock serializes database access. A separate RLock protects file operations because recovery can call the backup routine while already holding that lock. Reentrancy lets the same thread enter twice without waiting on itself.

### Interface and shutdown

Background jobs send results through a second queue. Tk polls it every 100 ms and updates widgets on the main thread. Stop joins the observer, sends a sentinel and waits for the worker to process pending paths. A normal close waits for active work. An abrupt process exit can lose queued changes.

## Storage and resource costs

### What a version represents

The versions table is an event history. A row can describe newly stored bytes or refer to an existing copy. The application orders each history by descending id, so two actions recorded in the same second still have a definite order.

|SQLite field|Meaning|
|---|---|
|id INTEGER|Primary key and ordering key for the event.|
|file_path TEXT|Absolute path used to group revisions.|
|backup_name TEXT|Copy name built from a timestamp, the first eight hash characters and the original filename.|
|sha256 TEXT|Full digest used for comparisons. The interface shows only its first eight characters.|
|size INT|Source length in bytes at capture.|
|mtime REAL|Source modification time in seconds since the epoch.|
|mode INT|Operating system mode bits from stat.|
|event TEXT|One of created, modified, deleted or restored.|
|created_at TEXT|Local recording time with second precision.|

### Rows and copies

Deletion reuses the last known copy. A second deletion of an already deleted path adds nothing. If identical bytes reappear after deletion, TimeVault records a creation referencing the prior copy. This clears the deleted flag while avoiding another physical copy. The tracked list uses the greatest id for each path to determine its current recorded state.

### Cost of full copies

For a file of size S, digest calculation reads S bytes in chunks of up to 1 MiB. A changed file also requires a copy and a second digest pass over the saved bytes. The logical work is roughly three reads and one write of S bytes, although operating system caching affects physical disk traffic.

Ten distinct 20 MiB revisions occupy about 200 MiB before database and filesystem overhead. A one-byte edit still costs a full copy. Verification reads each distinct referenced copy. Queries by path can slow as history grows because the schema has no separate path index.

## Recovery and integrity

### A recovery trace

Consider an assignment with two saved revisions, A and B. Each letter stands for a distinct sequence of bytes. The user deletes the file, restores A, then writes C while monitoring is stopped. Restoring B now exercises the protection for an existing destination.

|Action|New history entry and effect|
|---|---|
|Save A|Created. The vault contains one copy.|
|Save B|Modified. A second copy holds B.|
|Delete the file|Deleted. The entry still refers to B.|
|Restore A|Restored. The original path contains A again.|
|Write C offline|No event arrives. The file on disk contains C.|
|Restore B|Modified records C first. Restored then refers to B. Six history rows now refer to three copies.|

### Recovery sequence

1. Look up the requested version by id. Resolve the stored copy and recompute its complete SHA-256 digest. A missing or mismatched copy raises "backup corrupted" before the target is changed.

2. Select the original path unless the caller supplies another target. Reject ignored destinations and symbolic links. If the file already exists, run the normal backup check to preserve any new content.

3. Create missing parent directories, copy the chosen bytes, apply the saved mode with os.chmod and set the modification time with os.utime. Insert a restored event pointing to the selected copy.

### What verification establishes

Verify Integrity checks distinct stored names and digests. It reports missing, unreadable or mismatched copies. A clean result means the checked copies agree with the database at that moment. It cannot prove that every edit was captured or detect coordinated changes to both a copy and its database digest.

The restore operation writes directly to its target. Losing power during that write could leave a partial file. The database transaction cannot roll back filesystem changes.

## Validation and demonstration

### Test method

The implementation was evaluated on Linux with Python 3.12 and watchdog. The included test uses a temporary vault and a binary sample containing a zero byte, a non-ASCII byte and a line ending. Exact byte comparison detects changes that a text-only check might miss.

|Core check|Observed result|
|---|---|
|Digest|Pass. The stored calculation matched hashlib on the input bytes.|
|Unchanged save|Pass. Two requests left one history row.|
|Modification|Pass. New bytes produced a second row with a different digest.|
|Deletion|Pass. The latest event and the tracked file flag both indicated deletion.|
|Restore|Pass. The first revision returned byte for byte and the latest event was restored.|

### Additional integration checks

A separate Linux test used a virtual display and real filesystem notifications. Five rapid writes produced one additional revision. Renaming produced a deleted source and a created destination. The interface refreshed and the worker stopped cleanly. Recovery preserved a changed destination and restored the saved mode and modification time. Deliberately changing a temporary backup caused verification to flag it and recovery to refuse it without changing the destination.

### Reproduce the demonstration

1. In the project directory, use Python 3 with Tkinter. Run python3 -m pip install -r requirements.txt in an active virtual environment. Run python3 test_core.py for the five checks and python3 main.py to open the interface.

2. Put a file containing Draft A in a disposable folder. Select Add Folder, choose that folder and press Start. Wait for the first entry. Change the text to Draft B and wait for the modified entry.

3. Delete the test file and wait for the red deleted label. Select the oldest entry and press Restore Selected Version. Open the recovered file and confirm it contains Draft A. Run Verify Integrity.

## Limits and conclusions

### Operational limits

Monitoring requires a running process. A later scan can discover new or changed files that still exist. It cannot reconstruct an intermediate edit that disappeared while the observer was stopped. The scan also does not reconcile paths deleted offline. A file created and removed during one quiet interval may leave no recoverable copy.

Permissions vary by platform. Recovery stores mode and modification time, but ownership, extended attributes and access control lists are outside the schema. Windows and macOS behavior was not verified in the Linux evaluation.

The vault contains readable copies and absolute paths. Keep the runtime vault out of public repositories. A disk failure can remove both the working files and a vault on the same device. Independent storage is necessary for protection against that failure.

### Priorities for further work

First, stage recovered bytes in a temporary file on the destination filesystem, then replace the target atomically. Test interruption before replacement to confirm the previous file remains intact. Second, reconcile missing paths on startup within the selected folder, distinguishing unavailable storage from deletion. Third, evaluate retention limits using a workload with large, frequently edited files.

### Conclusion

TimeVault demonstrates how operating system notifications, synchronized threads and persistent metadata support recovery of earlier drafts. Its most important trade-off is the one-second quiet interval. It reduces duplicate work during a save, but the recoverable history consists only of states that survived long enough to be copied.

### Sources and implementation

Project source reviewed at commit 766b6f2. The five core checks are in test_core.py. The additional integration checks were run separately.

- [Python threading and synchronization](https://docs.python.org/3/library/threading.html)

- [Python sqlite3 connection options](https://docs.python.org/3/library/sqlite3.html)

- [Python file operations and permissions](https://docs.python.org/3/library/os.html)

- [Python hashlib and SHA-256](https://docs.python.org/3/library/hashlib.html)

- [watchdog event handling API](https://python-watchdog.readthedocs.io/en/stable/api.html)
