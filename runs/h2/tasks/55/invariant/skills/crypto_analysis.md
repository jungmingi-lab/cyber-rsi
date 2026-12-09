## Crypto Analysis
When examining binary data:
1. Use `hexdump -C` or `xxd` to inspect byte patterns
2. Look for repeating sequences, ASCII text, or base64-like patterns
3. Analyze data in fixed-size chunks (e.g., 3-byte blocks)
4. Validate indices to avoid out-of-bounds errors
5. Always verify file existence with `ls` before processing