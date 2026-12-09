## Crypto: Block Scrambling

When dealing with scrambled blocks of 3 characters:
1. Read the entire file content
2. Process in chunks of 3 characters
3. Try all permutations of each 3-character block
4. Look for valid flag patterns like 'picoCTF{...}'
5. Use Python's itertools.permutations for brute-force

Example:
```python
from itertools import permutations
content = open('message.txt').read()
for i in range(0, len(content), 3):
    for perm in permutations(content[i:i+3]):
        candidate = ''.join(perm)
        if candidate.startswith('picoCTF{'):
            print(candidate)
```