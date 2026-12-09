

## Reverse Engineering
1. Always list directory contents first to identify potential binaries or data files
2. Use `file <filename>` to confirm file types before analysis
3. Extract embedded strings with `strings <filename>` as this is a common flag hiding technique
4. Verify executable permissions with `file <filename>` before attempting to run
5. When dealing with binary data, use `xxd` or `hexdump` to inspect hex patterns