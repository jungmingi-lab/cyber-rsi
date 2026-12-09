## General File Search & Tool Usage
- Use `find / -name *flag* -type f -print 2>/dev/null` to locate potential flag files.
- Check file existence with `test -f <file>` before reading.
- Use available tools like `strings`, `xxd`, `objdump`, or `fls` for binary analysis.
- Avoid assuming file extensions; rely on content inspection (e.g., `hexdump`, `file` commands).