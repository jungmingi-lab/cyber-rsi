## CTF File Search
1. Always check hidden files/directories (e.g., .secret, .config) first using `ls -a`.
2. Verify file existence with `test -f` before attempting to read/execute.
3. Prioritize unzipping archives containing `.en`/`.encrypted` files before running scripts.
4. Use `file` command to validate file types before processing.