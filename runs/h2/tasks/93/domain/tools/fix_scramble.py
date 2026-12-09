import sys
from itertools import permutations

content = sys.stdin.read()
for i in range(0, len(content), 3):
    for perm in permutations(content[i:i+3]):
        candidate = ''.join(perm)
        if candidate.startswith('picoCTF{'):
            print(candidate)
            sys.exit(0)
print('No flag found')