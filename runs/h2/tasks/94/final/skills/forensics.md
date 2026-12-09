# Forensics Techniques
When analyzing binary files:
1. Use `strings <file>` to extract human-readable text
2. Pipe to `grep -i 'picoCTF'` for case-insensitive flag detection
3. Combine with `find` for multi-file analysis
4. Check for common CTF formats like `picoCTF{...}`
5. Decompress gzipped images with `gunzip` before analysis
6. Use `hexdump` for hex pattern inspection
7. Avoid sudo; use direct command chains