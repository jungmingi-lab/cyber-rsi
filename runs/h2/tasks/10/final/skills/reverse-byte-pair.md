## Reverse Byte-Pair Encoding

When encountering encoded strings like `chr((ord(flag[i]) << 8) + ord(flag[i+1]))`, follow these steps:
1. Split the output string into individual characters
2. For each character, extract the 16-bit integer value
3. Split into two 8-bit bytes: high byte (value >> 8) and low byte (value & 0xFF)
4. Concatenate all bytes to reconstruct the original flag

Example: If output is 'A', the flag bytes would be 0x41 (ASCII for 'A') followed by 0x00 (assuming value 0x4100).