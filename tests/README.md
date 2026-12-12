# W2 index-creation regression checks

From the repository root, using Python 3.11 or later:

```sh
python -B -m unittest discover -s tests -p test_store_create.py -v
```

These checks use temporary, synthetic directories and real SQLite databases.
They cover initialization failures, retries, existing-index preservation and
concurrent publication. Thread synchronization forces both creators to reach
publication before either proceeds; the tests do not rely on arbitrary sleeps.

On Windows, the fixture supplies missing POSIX constants for module import and
maps only its synthetic root identities to signed SQLite integers. This allows
testing the database creation logic without changing the production scanner.
It is not a test of native Windows scanning. The real scan/query smoke check
runs only on POSIX.

## Publication behavior

The implementation initializes a private temporary database in the destination
directory, commits and closes SQLite, then publishes it with an atomic hard
link. If another creator has already published, the existing index is checked
against the requested scope and exclusions. Existing valid indexes are reused
without needing a new temporary file.

The destination filesystem must support hard links. Unsupported publication
raises an error; it never falls back to overwriting an existing index. Handled
initialization failures clean up the private temporary file. Abrupt process
termination can leave a private temporary file, but cannot publish an index
before initialization has committed and closed.

Existing empty or malformed index files are preserved and rejected. The fix
does not automatically delete, replace or repair files left by older versions.
