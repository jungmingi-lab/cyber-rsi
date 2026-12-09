## Analyze Binary Files
When network tools are unavailable:
1. Use `strings <file>` to extract readable text from binary data
2. Pipe to `grep` for pattern matching
3. Check for common CTF flag formats like picoCTF{...}
Example: strings trace_task_2.pcap | grep picoCTF