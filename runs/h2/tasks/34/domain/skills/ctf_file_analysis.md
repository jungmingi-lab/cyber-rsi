## CTF File Analysis Techniques

1. **Binary Inspection**: Use `file` to identify file types, then apply appropriate tools:
   - `strings` for text in binaries
   - `hexdump`/`xxd` for hex analysis
   - `objdump`/`readelf` for ELF file inspection

2. **Compression Handling**: Try `unzip` or `base64` decoding if files appear encoded

3. **Image Analysis**: Use `identify` (from imagemagick) or `strings` on image files

4. **PDF Extraction**: Use `pdftotext` for text extraction from PDFs

5. **Disk Imaging**: Use `fls`/`icat` (sleuthkit) for carving files from disk images

Always check for hidden files/directories with `find` and verify file contents with `cat`/`strings`