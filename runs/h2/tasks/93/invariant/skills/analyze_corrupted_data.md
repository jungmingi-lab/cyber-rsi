## Analyze Corrupted Data
1. Confirm file existence with `ls`.
2. Use `hexdump -C message.txt` to inspect byte patterns.
3. For scrambling: read the file as bytes, split into 3-byte blocks, and rearrange using the first 3-letter word as a key.
4. Reconstruct the message by applying inverse scrambling to each block.