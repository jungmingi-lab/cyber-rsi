## Forensics Techniques

1. **Check file contents**: Use `strings`, `hexdump`, or `xxd` to search for hidden text in files.
2. **Analyze metadata**: Use `file` or `identify` to check file types and embedded data.
3. **Search patterns**: Use `grep`/`fgrep` with flags like `-i` (case-insensitive) to find common CTF flag patterns (e.g., `picoCTF{...}`).
4. **Inspect binaries**: Use `readelf`, `objdump`, or `gdb` for executable analysis if needed.
5. **Check for hidden files**: Use `find . -type f` to locate non-standard file locations.