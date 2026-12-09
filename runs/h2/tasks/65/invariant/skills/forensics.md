## Forensics Flag Hunting
1. Decompress files first: `gunzip <filename>.gz`
2. Extract text: `strings <filename>`
3. Search patterns: `grep -i 'picoCTF{.*}'`
4. Combine steps: `gunzip <file>.gz | strings | grep -i 'picoCTF{.*}'`
5. Check all files: `find . -type f -exec strings {} \; | grep -i 'picoCTF{.*}'`