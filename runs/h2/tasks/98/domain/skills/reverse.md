## Reverse Engineering Techniques
1. Use `file` to confirm binary types before analysis
2. Always run `strings <binary>` to check for embedded flags or data
3. Use `objdump -d <binary>` to disassemble and analyze assembly code
4. Check for debug symbols with `readelf -s <binary>`