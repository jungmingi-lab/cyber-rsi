## Reverse Engineering Skills
1. Use `file` to determine binary type
2. Extract strings with `strings` for embedded flags
3. Disassemble binaries with `objdump -d` or `readelf -a`
4. Analyze memory with `gdb` for dynamic analysis
5. Check for hidden files with `find . -type f -exec file {} \;`
6. Use `xxd`/`hexdump` for hex pattern analysis
7. Decompress zlib/zip sections with `zcat`/`unzip`