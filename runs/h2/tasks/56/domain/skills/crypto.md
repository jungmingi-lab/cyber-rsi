## Crypto Techniques
When analyzing flags:
1. Check for base64/Hex encoding patterns
2. Look for RSA/OAEP/ECDSA indicators
3. Analyze file types with `file`/`xxd`
4. Use `strings` for embedded text
5. Check for XOR patterns with `hexdump`
6. Verify PEM formats with `openssl`