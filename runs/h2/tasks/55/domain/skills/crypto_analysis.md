# Crypto Analysis Techniques

## Image Inspection
1. Use `hexdump -C the_numbers.png` to inspect binary patterns
2. Try `xxd -p the_numbers.png` for hexadecimal representation
3. Check for base64 patterns with `grep -E '[A-Za-z0-9+/=]+' the_numbers.png`

## Encoding Verification
- Always verify file existence with `ls -l the_numbers.png`
- Process data in 3-byte chunks using `dd if=the_numbers.png bs=3`