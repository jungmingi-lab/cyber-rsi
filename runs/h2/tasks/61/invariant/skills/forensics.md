# Forensics Text Extraction
When analyzing binary files or large datasets:
1. Use `strings <file>` to extract human-readable text
2. Pipe to `grep -i 'picoCTF\{.*\}'` for case-insensitive flag matching
3. Combine into single pipeline: `strings <file> | grep -i 'picoCTF\{.*\}'`
This handles both text files and binary data containing hidden flags.