## Forensics: Search Disk Images

1. Decompress the image: `gunzip <image>.gz`
2. Extract text: `strings <image>`
3. Search for flags: `grep -i 'picoCTF{.*}'` (case-insensitive)
4. Combine into pipeline: `gunzip <image>.gz && strings <image> | grep -i 'picoCTF{.*}'`

Use this pattern for gzipped disk images when srch_strings is unavailable.